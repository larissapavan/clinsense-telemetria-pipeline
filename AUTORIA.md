# Declaração de Autoria e Uso de Inteligência Artificial

**Projeto:** Plataforma IoT & Big Data de Telemonitoramento — ClinSense Fisio Center (AF34)  
**Data:** Dezembro de 2026  

---

## 1. Ferramenta de IA Utilizada

Em conformidade com as boas práticas acadêmicas e de engenharia de software, declaramos o uso assistivo de ferramentas de Inteligência Artificial Generativa (**Google Gemini / Modelos de Linguagem**) como apoio técnico durante o desenvolvimento. Toda a concepção arquitetural, definição de requisitos clínicos, divisão de tarefas, execução dos testes locais, depuração e validação final da pipeline foram conduzidas pelos integrantes do grupo. **Nenhuma entrega foi incorporada sem leitura crítica, execução prática, testes locais e ajustes realizados pela equipe.**

### 1.1. Ferramentas Utilizadas
* **Google Gemini (LLM):** Utilizado como assistente de consulta técnica, revisão de sintaxe, geração de código inicial (*boilerplate*) e estruturação de documentação.

### 1.2. Finalidade do Uso
* Apoio na estruturação de *scripts* de infraestrutura e automação local.
* Esclarecimento de dúvidas sobre configurações específicas (como mTLS no Eclipse Mosquitto, particionamento Hive no Firehose/DuckDB e políticas TTL no DynamoDB).
* Geração de casos base para testes unitários com `unittest.mock` e revisão da redação técnica do `README.md` e relatórios.

O fluxo de trabalho seguiu uma abordagem iterativa e colaborativa:
1. **Definição Arquitetural e Prototipação:** Estruturação da pipeline orientada a eventos (**Caminho B**), escolhendo Eclipse Mosquitto (mTLS X.509), LocalStack 3.8 (Firehose, S3, DynamoDB com TTL, SNS, SQS e Lambda), Terraform e DuckDB.
2. **Testes e Depuração Contínua:** Os integrantes executaram cada etapa localmente, identificaram gargalos e comportamentos inesperados (como compatibilidade de certificados SAN, *flush* do Firehose no S3, tratamento de bucket S3 vazio e confirmação de entregas QoS 1) e aplicaram correções manuais e incrementais.
3. **Revisão por Pares (Pull Requests):** As melhorias e testes automatizados foram versionados em *branches* individuais e integrados à `main` via *merge commits*, preservando a rastreabilidade de autoria de cada integrante.
---

## 2. Escopo e Forma de Utilização
A ferramenta de Inteligência Artificial foi empregada como **copiloto técnico de apoio ao desenvolvimento, depuração e documentação**, sob supervisão ativa, execução local e validação crítica dos integrantes do grupo. O uso concentrou-se nas seguintes frentes:

1. **Estruturação Inicial (Boilerplate) de Infraestrutura como Código e Contêineres:**
   * Geração dos esqueletos base do `docker-compose.yml` (Eclipse Mosquitto 2.0 + LocalStack 3.8) e da declaração declarativa em `terraform/main.tf` (recursos S3, DynamoDB com TTL e SNS).
2. **Apoio na Implementação dos Scripts de Ingestão e Processamento Paralelo:**
   * Estruturação dos scripts em Python (`scripts/simulate_wristbands.py`, `scripts/setup_bc_pipeline.py`, `scripts/mqtt_parallel_bridge.py` e `scripts/audit_bc_analytics.py`) para comunicação via `paho-mqtt`, integração com serviços AWS emulados via `boto3` e consultas analíticas *in-place* com `DuckDB`.
3. **Depuração de Erros de Ambiente (Windows / Docker / LocalStack):**
   * Diagnóstico conjunto de falhas específicas do ambiente de execução local, como conflitos de resolução IPv6 (`localhost` vs. `127.0.0.1`), isolamento de autenticação entre *listeners* no Mosquitto 2.0 (`per_listener_settings true`) e incompatibilidade de caracteres reservados (`:`) em chaves de partição S3 no sistema de arquivos Windows (`WinError 267`).
4. **Sistematização de Documentação Arquitetural:**
   * Organização estrutural da documentação técnica (`docs/ADR-001-pipeline.md`), da nota técnica sobre *replay* histórico no `README.md` e dos scripts de encerramento limpo (`scripts/down.sh` e `scripts/down.ps1`).

---

## 3. Trechos Gerados com Apoio de IA e Revisados pelo Grupo
* `docker-compose.yml` e `mosquitto/mosquitto.conf`: configuração dos *healthchecks* e separação das portas `1883` (interna) e `8883` (MQTTS com mTLS).
* `scripts/mqtt_parallel_bridge.py` e `scripts/audit_bc_analytics.py`: lógica de despacho assíncrono em *threads* (`ThreadPoolExecutor`) para as camadas fria e quente, função de sanitização de caminhos S3 para Windows (`normalize_s3_key_for_windows`) e consulta SQL no DuckDB (`read_json_auto`).
* `terraform/main.tf`: definição dos recursos de nuvem emulada com *endpoints* locais.
* `docs/ADR-001-pipeline.md`: estruturação dos tópicos de decisão arquitetural (Contexto, Decisão e Consequências).

---

## 4. Validação, Testes e Correções Realizadas pelo Grupo
Todos os artefatos sugeridos pela IA foram **executados, testados ponta a ponta, validados e ajustados manualmente pelos integrantes do grupo** em ambiente real (Windows PowerShell + Docker Desktop), garantindo a conformidade com os requisitos do roteiro acadêmico:

* **Provisionamento e Segurança:** Os integrantes geraram os certificados X.509 locais (`ca.crt`, `broker.crt`, certificados da frota ESP32-S3), validaram a recusa de conexões não autorizadas no broker Mosquitto, ajustaram o endereço de *bind* para `127.0.0.1` e verificaram a integridade dos recursos criados via `terraform apply` e `docker compose ps` (`healthy`).
* **Testes de Carga e Detecção Clínica:** O grupo executou os ciclos de simulação das 40 pulseiras vestíveis, inspecionou o tráfego em tempo real via `mosquitto_sub`, validou a regra de disparo de alertas para o paciente anômalo (`P991`) e auditou a consistência matemática entre os 240 registros ingeridos no S3 (DuckDB), no DynamoDB (`clinsense_quente` e `clinsense_alertas` com TTL) e nas notificações do SNS.
* **Higiene de Repositório e Encerramento:** O grupo revisou o `.gitignore` para impedir o versionamento de chaves privadas e estados do Terraform, validou os commits sequenciais e executou o procedimento completo de *teardown* (`terraform destroy` e `down.ps1`), confirmando a ausência de contêineres e volumes residuais.