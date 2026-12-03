import argparse
import base64
import hashlib
import io
import os
import json
import zipfile
from pathlib import Path
import boto3

ENDPOINT_URL = "http://127.0.0.1:4566"
REGION = "us-east-1"
CREDS = {"aws_access_key_id": "test", "aws_secret_access_key": "test"}

s3 = boto3.client("s3", endpoint_url=ENDPOINT_URL, region_name=REGION, **CREDS)
dynamodb = boto3.client("dynamodb", endpoint_url=ENDPOINT_URL, region_name=REGION, **CREDS)
sns = boto3.client("sns", endpoint_url=ENDPOINT_URL, region_name=REGION, **CREDS)
sqs = boto3.client("sqs", endpoint_url=ENDPOINT_URL, region_name=REGION, **CREDS)
firehose = boto3.client("firehose", endpoint_url=ENDPOINT_URL, region_name=REGION, **CREDS)
iam = boto3.client("iam", endpoint_url=ENDPOINT_URL, region_name=REGION, **CREDS)
awslambda = boto3.client("lambda", endpoint_url=ENDPOINT_URL, region_name=REGION, **CREDS)

def ensure_bucket(name):
    existing = [b["Name"] for b in s3.list_buckets().get("Buckets", [])]
    if name not in existing:
        s3.create_bucket(Bucket=name)
    print(f"[S3] Bucket '{name}' pronto.")

def ensure_dynamo_table(name, ttl_attr):
    existing = dynamodb.list_tables().get("TableNames", [])
    if name not in existing:
        dynamodb.create_table(
            TableName=name,
            KeySchema=[
                {"AttributeName": "patient_id", "KeyType": "HASH"},
                {"AttributeName": "ts", "KeyType": "RANGE"},
            ],
            AttributeDefinitions=[
                {"AttributeName": "patient_id", "AttributeType": "S"},
                {"AttributeName": "ts", "AttributeType": "S"},
            ],
            BillingMode="PAY_PER_REQUEST",
        )
        dynamodb.get_waiter("table_exists").wait(TableName=name)
    keys = {key["AttributeName"] for key in dynamodb.describe_table(TableName=name)["Table"]["KeySchema"]}
    if keys != {"patient_id", "ts"}:
        raise SystemExit(f"{name}: schema legado. Exporte os dados necessários e reinicie o LocalStack antes da migração.")
    status = dynamodb.describe_time_to_live(TableName=name)["TimeToLiveDescription"]
    if status["TimeToLiveStatus"] == "DISABLED":
        dynamodb.update_time_to_live(
            TableName=name,
            TimeToLiveSpecification={"Enabled": True, "AttributeName": ttl_attr},
        )
    print(f"[DynamoDB] Tabela '{name}' pronta com TTL no atributo '{ttl_attr}'.")

def ensure_iam_role():
    role_name = "clinsense-pipeline-role"
    trust = {
        "Version": "2012-10-17",
        "Statement": [{"Effect": "Allow", "Principal": {"Service": ["firehose.amazonaws.com", "lambda.amazonaws.com"]}, "Action": "sts:AssumeRole"}],
    }
    try:
        resp = iam.create_role(RoleName=role_name, AssumeRolePolicyDocument=json.dumps(trust))
        return resp["Role"]["Arn"]
    except iam.exceptions.EntityAlreadyExistsException:
        return iam.get_role(RoleName=role_name)["Role"]["Arn"]

def setup_all(threshold):
    ensure_bucket("clinsense-raw-lake")
    ensure_dynamo_table("clinsense_quente", "ttl")
    ensure_dynamo_table("clinsense_alertas", "ttl")
    role_arn = ensure_iam_role()

    # 1. SNS clinsense-alertas + Fila SQS auditora para comprovar disparo
    topic_arn = sns.create_topic(Name="clinsense-alertas")["TopicArn"]
    queue_url = sqs.create_queue(QueueName="clinsense-alertas-audit-queue")["QueueUrl"]
    queue_arn = sqs.get_queue_attributes(QueueUrl=queue_url, AttributeNames=["QueueArn"])["Attributes"]["QueueArn"]
    sns.subscribe(TopicArn=topic_arn, Protocol="sqs", Endpoint=queue_arn)
    print(f"[SNS] Tópico '{topic_arn}' pronto com inscrição na fila de auditoria.")

    # 2. Firehose (Pipeline 1 Fria: JSON cru particionado por year/month/day/hour no S3)
    stream_name = "clinsense-cold-firehose"
    if stream_name not in firehose.list_delivery_streams()["DeliveryStreamNames"]:
        firehose.create_delivery_stream(
            DeliveryStreamName=stream_name,
            DeliveryStreamType="DirectPut",
            ExtendedS3DestinationConfiguration={
                "RoleARN": role_arn,
                "BucketARN": "arn:aws:s3:::clinsense-raw-lake",
                "Prefix": "telemetry/",
                "ErrorOutputPrefix": "errors/!{firehose:error-output-type}/",
                "BufferingHints": {"SizeInMBs": 1, "IntervalInSeconds": 5},
                "CompressionFormat": "UNCOMPRESSED",
            },
        )
    print(f"[Firehose] Stream '{stream_name}' configurado (JSON cru -> S3 year/month/day/hour).")

    deploy_detector(role_arn, topic_arn, threshold)


def deploy_detector(role_arn, topic_arn, threshold):
    func_name = "clinsense-detector"
    zip_buf = io.BytesIO()
    source = Path(__file__).with_name("lambda_detector.py").read_bytes()
    with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as archive:
        entry = zipfile.ZipInfo("lambda_detector.py")
        # O runtime da Lambda lê o pacote com um usuário sem privilégios.
        entry.create_system = 3  # Metadados Unix também quando o ZIP é gerado no Windows.
        entry.external_attr = 0o100644 << 16
        archive.writestr(entry, source, compress_type=zipfile.ZIP_DEFLATED)
    code = zip_buf.getvalue()
    code_sha = base64.b64encode(hashlib.sha256(code).digest()).decode()
    variables = {"SNS_TOPIC_ARN": topic_arn, "BPM_HIGH_THRESHOLD": str(threshold)}
    waiter_config = {"Delay": 1, "MaxAttempts": 120}

    try:
        config = awslambda.get_function_configuration(FunctionName=func_name)
    except awslambda.exceptions.ResourceNotFoundException:
        awslambda.create_function(
            FunctionName=func_name,
            Runtime="python3.11",
            Role=role_arn,
            Handler="lambda_detector.handler",
            Code={"ZipFile": code},
            Timeout=30,
            Environment={"Variables": variables},
        )
        awslambda.get_waiter("function_active_v2").wait(
            FunctionName=func_name, WaiterConfig=waiter_config
        )
    else:
        if config.get("CodeSha256") != code_sha:
            awslambda.update_function_code(FunctionName=func_name, ZipFile=code)
            awslambda.get_waiter("function_updated_v2").wait(
                FunctionName=func_name, WaiterConfig=waiter_config
            )
        if config.get("Environment", {}).get("Variables") != variables or config.get("Timeout") != 30:
            awslambda.update_function_configuration(
                FunctionName=func_name, Environment={"Variables": variables}, Timeout=30
            )
            awslambda.get_waiter("function_updated_v2").wait(
                FunctionName=func_name, WaiterConfig=waiter_config
            )
    print(f"[Lambda] {func_name} ativa | BPM_HIGH_THRESHOLD={threshold}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--detector-only", action="store_true")
    parser.add_argument("--bpm-high-threshold", type=int)
    args = parser.parse_args()
    threshold = args.bpm_high_threshold
    if threshold is None:
        config_value = os.getenv("BPM_HIGH_THRESHOLD")
        if config_value is not None:
            threshold = int(config_value)
        else:
            try:
                config = awslambda.get_function_configuration(FunctionName="clinsense-detector")
                threshold = int(config.get("Environment", {}).get("Variables", {}).get("BPM_HIGH_THRESHOLD", "120"))
            except awslambda.exceptions.ResourceNotFoundException:
                threshold = 120
    if args.detector_only:
        config = awslambda.get_function_configuration(FunctionName="clinsense-detector")
        deploy_detector(config["Role"], config["Environment"]["Variables"]["SNS_TOPIC_ARN"], threshold)
    else:
        setup_all(threshold)
