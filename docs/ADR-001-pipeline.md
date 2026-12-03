# ADR-001 sobre o Caminho B e o processamento paralelo

**Status** Aceito

**Data** 2026-11-19

## Contexto

Simulamos 10 pulseiras que enviam frequência cardíaca e SpO2. Precisamos gerar alertas em tempo real e guardar as leituras para auditoria e replay. Escolhemos rodar o Caminho B no Docker local, sem conta de nuvem ou cartão de crédito.

## Decisão

O Mosquitto recebe as leituras no tópico `clinsense/pacientes/{patient_id}/telemetria` pela porta 8883 com mTLS. A bridge se conecta pela porta 1883 com usuário e senha. As duas portas do broker e a porta 4566 do LocalStack ficam em `127.0.0.1`.

- **Camada fria.** O Firehose grava as leituras em NDJSON no bucket `clinsense-raw-lake`, em partições `year/month/day/hour`. A auditoria baixa os objetos pela API S3 e usa o DuckDB para consultar os dados.
- **Camada quente.** A Lambda verifica os limites de BPM e SpO2. As leituras ficam no DynamoDB por 24 horas e os alertas por 30 dias. O SNS envia as notificações para uma fila SQS de auditoria.

Usamos o S3 do LocalStack no lugar do MinIO porque o Firehose já entrega os arquivos no bucket do próprio emulador. A auditoria lê esses objetos pela API S3. Assim, o fluxo inteiro roda com um contêiner a menos para configurar.

## Consequências

O MQTT mantém as pulseiras independentes de um provedor de nuvem. Guardar as leituras em JSON permite reprocessar o histórico enquanto os objetos forem preservados. Na demonstração, o armazenamento do LocalStack é efêmero. O mTLS protege a comunicação com as pulseiras, e os TTLs limitam a retenção na camada quente.
