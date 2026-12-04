# ClinSense Fisio Center

Simulamos dez pulseiras de monitoramento e acompanhamos o caminho de cada leitura, do recebimento pelo Mosquitto até a consulta no DuckDB ou o disparo de um alerta.

## Por que escolhemos o Caminho B

LocalStack rodando em Docker local. Sem cartão, sem conta cloud. Assim conseguimos rodar a mesma demonstração em qualquer máquina com o ambiente preparado, sem pagar por serviços de nuvem.

## Como as leituras passam pelo sistema

```text
10 pulseiras → Mosquitto (8883, mTLS) → bridge (1883, usuário e senha)
                                          ├─ Firehose → S3 clinsense-raw-lake → DuckDB
                                          └─ Lambda → DynamoDB clinsense_quente (TTL 24h)
                                                  └─ alerta → DynamoDB clinsense_alertas (TTL 30 dias)
                                                            → SNS clinsense-alertas → SQS de auditoria
```

O Compose publica as portas 1883, 8883 e 4566 apenas em `127.0.0.1`. As pulseiras enviam uma leitura a cada cinco segundos pelo tópico `clinsense/pacientes/{patient_id}/telemetria`. O horário da leitura vem em UTC.

```json
{"patient_id":"P001","ts":"2026-12-03T12:00:00+00:00","bpm":75,"spo2":97.0}
```

A simulação completa dura seis minutos e gera 720 leituras, 72 por pulseira. O paciente do grupo recebe um identificador formado pela letra `P` e pelos três últimos dígitos do RA do líder. Aos 120 segundos, as leituras desse paciente passam a combinar BPM acima de 120 com SpO2 abaixo de 92. Aos 300 segundos, ele volta a seguir as mesmas distribuições das outras pulseiras.

Nas leituras de rotina, o BPM tem média 75 e desvio padrão 8. A SpO2 é sorteada com média 97 e desvio padrão 2 e limitada a 90–100%. Como os valores são sorteados, uma leitura de rotina também pode acionar um alerta isolado.

A Lambda gera um alerta se o BPM passar do limite configurado, cair abaixo de 50 ou se a SpO2 cair abaixo de 92. O limite superior padrão é 120. As duas tabelas do DynamoDB guardam cada registro pela combinação de `patient_id` e `ts`. As leituras expiram em 24 horas e os alertas, em 30 dias.

## Onde estão os arquivos

- `docker-compose.yml` sobe o Mosquitto e o LocalStack 3.8. Os listeners do broker ficam em `mosquitto/mosquitto.conf`.
- `scripts/` reúne os comandos de subida e encerramento, a geração dos certificados, o provisionamento, a bridge, o simulador, o detector e a auditoria.
- `.env.example` é o modelo para o `.env` local. Os certificados e as chaves são gerados em `certs/`.
- `terraform/main.tf` cria os recursos da demonstração de infraestrutura, com nomes próprios e as mesmas chaves e configurações de TTL das tabelas do pipeline.
- O [ADR-001](docs/ADR-001-pipeline.md) registra a decisão técnica, e o [AUTORIA.md](AUTORIA.md) reúne as contribuições do grupo e o registro de uso de IA.

## Execução em PowerShell

Na raiz do projeto, abra o PowerShell com o Docker Desktop em execução no modo de contêineres Linux. Você também precisa do Compose v2, Python 3.11 ou mais recente, OpenSSL no PATH e Terraform. Crie o ambiente virtual uma vez e ative-o nos terminais que usar.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install cryptography boto3 'paho-mqtt>=2' duckdb
openssl version
```

1. Suba os serviços e confira o status. O script espera o Mosquitto e o LocalStack responderem antes de preparar o pipeline. Ele gera os certificados se as chaves estiverem ausentes e cria o `.env` se o arquivo ainda não existir. A segunda chamada serve para conferir que você pode rodar o script de novo.

   ```powershell
   .\scripts\up.ps1
   .\scripts\up.ps1
   docker compose ps
   ```

2. Inicie a bridge em outro terminal com o ambiente virtual ativo e espere a mensagem de inscrição.

   ```powershell
   python -u scripts/mqtt_parallel_bridge.py
   ```

3. No primeiro terminal, digite apenas os três últimos dígitos do RA do líder. Rode a simulação completa.

   ```powershell
   $ra = Read-Host 'Três últimos dígitos do RA do líder'
   python -u scripts/simulate_wristbands.py --ra-lider $ra
   ```

   Use `--duration 130` para um ensaio que alcança os dois primeiros ciclos anômalos. Para comprovar a janela de três minutos inteira, use os 360 s padrão.

4. Quando a bridge terminar de processar as mensagens, rode a auditoria. Se ainda faltarem leituras no S3, espere a última entrega do Firehose e rode o comando de novo.

   ```powershell
   python scripts/audit_bc_analytics.py --patient-id ("P" + $ra)
   ```

   O script baixa os arquivos NDJSON do S3 para uma pasta temporária. O DuckDB lê as partições Hive, monta a view `clinsense` e roda `SELECT patient_id, AVG(bpm) FROM clinsense GROUP BY patient_id`. A opção `--patient-id` consulta os alertas desse paciente e exige pelo menos uma leitura com BPM > 120 e SpO2 < 92.

5. Com o LocalStack ainda ligado, crie os recursos de demonstração do Terraform.

   ```powershell
   terraform -chdir=terraform init
   terraform -chdir=terraform apply -auto-approve
   ```

6. Encerre a bridge com Ctrl+C e derrube o projeto. Se o Docker Desktop estiver dedicado à demonstração, as duas listagens finais terão só o cabeçalho.

   ```powershell
   .\scripts\down.ps1
   ```

No Bash, use `source .venv/bin/activate`, `./scripts/up.sh` e `./scripts/down.sh`. Os comandos Python e Terraform usam os mesmos argumentos.

Se você estiver migrando da versão anterior, confira o `.env.example` e acrescente as variáveis de MQTT ao seu `.env` com credenciais próprias. Se precisar guardar dados das tabelas antigas, exporte-os antes de reiniciar a instância local. O DynamoDB define a chave de ordenação quando a tabela é criada.

## Como mostrar a troca de limiar no vídeo

Deixe o ambiente rodando antes de gravar. No exemplo, enviamos uma leitura sintética com BPM 105 e SpO2 97 direto para a Lambda. Com o limite em 120, ela devolve `OK`. Depois de baixar o limite para 100, a mesma combinação de BPM e SpO2 devolve `ALERT_TRIGGERED`.

```powershell
$probe = @'
import json
from datetime import datetime, timezone
from scripts.setup_bc_pipeline import awslambda

event = {"patient_id": "P000", "ts": datetime.now(timezone.utc).isoformat(),
         "bpm": 105, "spo2": 97}
result = awslambda.invoke(FunctionName="clinsense-detector", Payload=json.dumps(event).encode())
print(result["Payload"].read().decode())
if "FunctionError" in result:
    raise SystemExit(1)
'@
python scripts/setup_bc_pipeline.py --detector-only --bpm-high-threshold 120
$probe | python -
python scripts/setup_bc_pipeline.py --detector-only --bpm-high-threshold 100
$probe | python -
```

Para restaurar o limite, rode novamente o comando com `--bpm-high-threshold 120`. Você também pode definir `$env:BPM_HIGH_THRESHOLD = '100'` antes de subir o ambiente. Sem um valor explícito, o script mantém o limite já configurado ou usa 120 na primeira subida.

## Desvios da especificação e justificativa

Usamos o S3 do LocalStack em vez do MinIO porque o Firehose já entrega os arquivos nesse serviço. O script de auditoria baixa os objetos pela API S3, e o DuckDB lê os arquivos localmente. Assim há um serviço a menos para instalar e configurar.

Na porta 8883, o Mosquitto usa mTLS com certificados X.509 emitidos pela CA local. O simulador verifica a identidade do broker e apresenta o certificado da frota. A bridge se conecta pela porta 1883, em loopback, com usuário e senha gerados na subida. O certificado é compartilhado pelas pulseiras simuladas, então autentica a frota como um todo. Para a demonstração, usamos dados sintéticos, limitamos os campos ao necessário e definimos prazos de expiração. Essas escolhas e a criptografia em trânsito ajudam a reduzir a exposição de dados, em linha com a LGPD.

## Log imutável para replay

O Firehose grava as leituras no bucket `clinsense-raw-lake` em arquivos NDJSON, separados por ano, mês, dia e hora. Cada entrega acrescenta novos objetos. Enquanto os arquivos forem preservados, dá para voltar a um período da simulação e processar as mesmas leituras com o DuckDB.

Esse histórico depende dos arquivos no S3. O DynamoDB Streams retém mudanças por até 24 horas, e os dados do ambiente local são descartados quando a pilha é derrubada.
