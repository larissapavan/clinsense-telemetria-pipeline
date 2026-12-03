import argparse
import json
import tempfile
from pathlib import Path

import boto3
import duckdb
from boto3.dynamodb.conditions import Key

ENDPOINT_URL = "http://127.0.0.1:4566"
REGION = "us-east-1"
CREDS = {"aws_access_key_id": "test", "aws_secret_access_key": "test"}
BUCKET = "clinsense-raw-lake"

s3 = boto3.client("s3", endpoint_url=ENDPOINT_URL, region_name=REGION, **CREDS)
dynamodb = boto3.resource("dynamodb", endpoint_url=ENDPOINT_URL, region_name=REGION, **CREDS)
sqs = boto3.client("sqs", endpoint_url=ENDPOINT_URL, region_name=REGION, **CREDS)


def audit_s3():
    pages = s3.get_paginator("list_objects_v2").paginate(Bucket=BUCKET, Prefix="telemetry/")
    objects = [obj for page in pages for obj in page.get("Contents", []) if obj["Size"]]
    print(f"[S3] {len(objects)} objetos JSON crus")
    if not objects:
        raise SystemExit("Nenhum objeto de telemetria. Aguarde a entrega do Firehose e repita.")

    with tempfile.TemporaryDirectory() as tmpdir, duckdb.connect() as connection:
        paths = []
        for index, obj in enumerate(objects):
            key = obj["Key"]
            # O LocalStack acrescenta YYYY/MM/DD/HH ao prefixo do Firehose.
            parts = key.split("/")[-5:-1]
            partitions = [f"{name}={int(value)}" for name, value in zip(
                ("year", "month", "day", "hour"), parts, strict=True
            )]
            path = Path(tmpdir, *partitions, f"{index}.json")
            path.parent.mkdir(parents=True, exist_ok=True)
            s3.download_file(BUCKET, key, str(path))
            paths.append(path.as_posix())

        connection.sql(
            "FROM read_json_auto($files, format='newline_delimited', hive_partitioning=true)",
            params={"files": paths},
        ).create_view("clinsense")
        print("[DuckDB] SELECT patient_id, AVG(bpm) FROM clinsense GROUP BY patient_id")
        connection.sql("SELECT patient_id, AVG(bpm) FROM clinsense GROUP BY patient_id").show()
        total, patients, combined = connection.execute("""
            SELECT COUNT(*), COUNT(DISTINCT patient_id),
                   COUNT(*) FILTER (WHERE bpm > 120 AND spo2 < 92)
            FROM clinsense
        """).fetchone()
        print(f"[DuckDB] {total} leituras | {patients} pacientes | {combined} leituras com BPM > 120 e SpO2 < 92")


def read_items(table_name, patient_id=None):
    table = dynamodb.Table(table_name)
    if patient_id:
        operation = table.query
        options = {"KeyConditionExpression": Key("patient_id").eq(patient_id)}
    else:
        operation = table.scan
        options = {}
    while True:
        page = operation(**options)
        yield from page["Items"]
        if "LastEvaluatedKey" not in page:
            break
        options["ExclusiveStartKey"] = page["LastEvaluatedKey"]


def run_audit(patient_id):
    audit_s3()
    hot = list(read_items("clinsense_quente"))
    print(f"[DynamoDB] clinsense_quente (TTL 24h): {len(hot)} registros")
    if hot:
        sample = hot[0]
        print("Amostra:", *(f"{field}={sample[field]}" for field in ("patient_id", "ts", "bpm", "spo2", "ttl")))

    alerts = list(read_items("clinsense_alertas", patient_id))
    label = f" | paciente={patient_id}" if patient_id else ""
    print(f"[DynamoDB] clinsense_alertas (TTL 30 dias): {len(alerts)} alertas{label}")
    combined = [item for item in alerts if item["bpm"] > 120 and item["spo2"] < 92]
    for item in (combined or alerts)[:3]:
        print(f"Alerta -> patient_id={item['patient_id']} | ts={item['ts']} | motivos={item['reasons']} | ttl={item['ttl']}")

    queue_url = sqs.get_queue_url(QueueName="clinsense-alertas-audit-queue")["QueueUrl"]
    messages = sqs.receive_message(QueueUrl=queue_url, MaxNumberOfMessages=10, VisibilityTimeout=0)
    envelopes = [json.loads(item["Body"]) for item in messages.get("Messages", [])]
    preferred = [envelope for envelope in envelopes if envelope.get("Subject") == f"ClinSense Alerta - {patient_id}"]
    print(f"[SNS/SQS] clinsense-alertas: {len(envelopes)} notificações na amostra")
    for envelope in (preferred or envelopes)[:3]:
        print(f"{envelope['Subject']} | {envelope['Message']}")
    if patient_id and not combined:
        raise SystemExit(f"Nenhum alerta com BPM > 120 e SpO2 < 92 para {patient_id}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--patient-id", help="Confirma alerta simultâneo para este paciente")
    args = parser.parse_args()
    run_audit(args.patient_id)
