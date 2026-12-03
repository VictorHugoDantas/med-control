# MedControl

[![CI/CD Pipeline](https://github.com/VictorHugoDantas/med-control/actions/workflows/ci.yml/badge.svg)](https://github.com/VictorHugoDantas/med-control/actions)

## Por que o MedControl existe?

Cuidar da própria saúde ou de quem a gente ama já exige muita energia. O controle de horários e dosagens de medicamentos não deveria ser mais um motivo de estresse.

O esquecimento ou a confusão com remédios é um problema real que afeta a independência de idosos e sobrecarrega a rotina de cuidadores e familiares. O **MedControl** nasceu para ser uma ferramenta de alívio: um lugar simples, rápido e seguro para registrar o que precisa ser tomado e a que horas. Sem telas complexas, direto ao ponto.

## Objetivo

O MedControl pode ser usado de dois jeitos:

- **Menu no terminal** (`src/main.py`): cadastrar, listar e remover medicamentos e buscar a região pelo CEP.
- **API HTTP** (`src/api.py`): as mesmas funções expostas em rotas REST, com métricas para o Prometheus e logs em JSON.

| Método | Rota | O que faz |
|--------|------|-----------|
| GET | `/api/medicamentos` | lista os medicamentos |
| POST | `/api/medicamentos` | cadastra (`{"nome": "...", "dosagem": "...", "horario": "..."}`) |
| DELETE | `/api/medicamentos/<nome>` | remove pelo nome |
| GET | `/api/cep/<cep>` | consulta o CEP no ViaCEP |
| GET | `/health` | status, versão e commit em execução |
| GET | `/metrics` | métricas no formato do Prometheus |

---

## Arquitetura

```mermaid
flowchart LR
    U[Usuário / gerar_trafego.py] -->|HTTP :8000| API[API MedControl<br/>Flask + Gunicorn]
    API -->|consulta CEP| VIACEP[(ViaCEP)]
    API -->|lê/grava| JSON[(volume api_data<br/>medicamentos.json)]

    subgraph Observabilidade
        PROM[Prometheus :9090]
        ALLOY[Grafana Alloy]
        LOKI[Loki]
        GRAF[Grafana :3000]
    end

    PROM -->|scrape /metrics a cada 5s| API
    ALLOY -->|lê stdout dos containers<br/>via docker.sock| API
    ALLOY -->|envia logs| LOKI
    GRAF --> PROM
    GRAF --> LOKI
```

Tudo sobe pelo `docker-compose.yml`:

| Serviço | Imagem | Porta | Função |
|---------|--------|-------|--------|
| `api` | imagem do projeto | 8000 | API instrumentada |
| `prometheus` | prom/prometheus | 9090 | coleta e guarda as métricas, avalia os alertas |
| `loki` | grafana/loki | interna | guarda os logs |
| `alloy` | grafana/alloy | interna | coleta os logs dos containers e manda para o Loki |
| `grafana` | grafana/grafana | 3000 | dashboard (datasources e painel já vêm configurados) |
| `db` / `cache` | postgres / redis | interna | banco e cache das fases anteriores |
| `app` | imagem do projeto | - | menu do terminal (perfil `cli`) |

As portas só ficam abertas em `127.0.0.1`, ou seja, nada fica exposto para a rede.

### Telemetria

**Métricas** (`src/observabilidade.py`):

| Métrica | Tipo | Para que serve |
|---------|------|----------------|
| `medcontrol_http_requests_total{metodo,rota,status}` | counter | tráfego e taxa de erros |
| `medcontrol_http_request_duration_seconds{metodo,rota}` | histogram | latência (p50, p95, p99) |
| `medcontrol_http_requests_in_progress` | gauge | saturação |
| `medcontrol_medicamentos_cadastrados` | gauge | métrica de negócio |
| `medcontrol_cep_consultas_total{resultado}` | counter | saúde da integração com o ViaCEP |
| `medcontrol_app_info{version,commit}` | info | qual versão está no ar |
| `process_cpu_seconds_total`, `process_resident_memory_bytes` | padrão do client | consumo de CPU e memória |

O label `rota` usa o padrão da rota (`/api/cep/<cep>`) e não a URL real. Se usasse a URL, cada CEP consultado criaria uma série nova no Prometheus.

**Logs**: cada requisição gera uma linha JSON no stdout, por exemplo:

```json
{"ts": "2026-12-03T13:40:19.553045+00:00", "nivel": "WARNING", "logger": "medcontrol", "msg": "requisicao", "versao": "1.1.0", "metodo": "GET", "rota": "/api/cep/<cep>", "caminho": "/api/cep/123", "status": 400, "duracao_ms": 40.34}
```

Respostas 2xx/3xx saem como `INFO`, 4xx como `WARNING` e 5xx como `ERROR` (com o stacktrace). O Alloy pega o stdout do container e o Loki indexa pelos labels `container` e `servico`.

**Alertas** (`observabilidade/prometheus/alertas.yml`): `ApiFora`, `TaxaDeErroAlta` (> 5% de 5xx por 1 min) e `LatenciaAlta` (p95 > 500 ms por 2 min). Dá para ver em http://localhost:9090/alerts.

### Dashboard

O dashboard **MedControl - Visão geral** abre direto na página inicial do Grafana e segue os quatro sinais de ouro:

- **Topo:** versão em execução (versão + commit), tráfego (req/s), taxa de erros 5xx, latência p95, uptime e total de medicamentos.
- **Tráfego e erros:** requisições por rota e respostas por status (2xx verde, 4xx laranja, 5xx vermelho).
- **Latência:** p50/p95/p99 geral e p95 por rota.
- **Recursos:** CPU, memória RSS e requisições em andamento.
- **Logs:** volume de logs por nível e os logs da API (com filtro por nível).

![Dashboard](docs/img/dashboard.jpg)

---

## Pipeline CI/CD (DevSecOps)

Arquivo: `.github/workflows/ci.yml`

```mermaid
flowchart LR
    C([git push / PR]) --> T[Lint e testes<br/>ruff + pytest]
    C --> S[Segurança<br/>Bandit SAST<br/>Trivy deps, segredos e Dockerfile]
    T --> B[Build da imagem]
    S --> B
    B --> SI[Trivy na imagem]
    SI --> SM[Smoke test da API<br/>/health e /metrics]
    SM --> P[Push no GHCR]
    P --> H[Deploy homologação<br/>smoke tests]
    H --> L[Deploy local<br/>runner self-hosted]
    L --> G[(Grafana mostra<br/>a nova versão)]
    H -->|tag vX.Y.Z| PR[Deploy produção<br/>+ rollback automático]
    PR --> R[Release]
```

| Job | Quando roda | O que faz | Quebra o pipeline se... |
|-----|-------------|-----------|--------------------------|
| Lint e testes | sempre | `ruff check` e `pytest` | lint ou teste falhar |
| Segurança | sempre, em paralelo com os testes | **Bandit** (SAST no código Python) e **Trivy fs** (CVEs nas dependências do `requirements.txt` e `package-lock.json`, segredos no código e misconfiguração no Dockerfile). Os relatórios vão em SARIF para a aba **Security** do GitHub | Bandit achar algo de severidade média/alta, ou Trivy achar CVE HIGH/CRITICAL que já tenha correção |
| Build, scan da imagem e publicação | depois dos dois acima | build da imagem, **Trivy na imagem** (pacotes do sistema e do Python), smoke test da API e push no GHCR (só em push) | imagem com CVE HIGH/CRITICAL corrigível, ou `/metrics` sem as métricas |
| `deploy-homologacao` | push na main ou tag | smoke test do menu e da API, marca a imagem como `homologacao` | algum smoke test falhar |
| `deploy-local` | push na main, se `DEPLOY_LOCAL=true` | no runner self-hosted, baixa a imagem nova e recria o container `api` do compose | container não ficar `healthy` |
| `deploy-producao` / `release` | só em tag | igual à fase 2 (promoção, rollback automático, release) | smoke test de produção falhar |

O resultado do Trivy aparece no resumo de cada execução (aba Summary do Actions). Versionamento, segredos e rollback continuam documentados em [docs/DEPLOY.md](docs/DEPLOY.md).

A imagem do Trivy é fixada pelo digest (`sha256:...`). Assim, se alguém sobrescrever a tag no Docker Hub, o pipeline não passa a rodar uma ferramenta diferente sem a gente saber.

---

## Como rodar localmente

Pré-requisitos: Docker Desktop (ou Docker Engine + Compose) e, para rodar sem Docker, Python 3.11+.

**1. Baixar o projeto e configurar as variáveis**

```bash
git clone https://github.com/VictorHugoDantas/med-control.git
cd med-control
cp .env.example .env
```

No `.env`, preencher pelo menos `POSTGRES_PASSWORD`. As chaves do Supabase só são usadas pelas funções de banco.

**2. Subir a API e a stack de observabilidade**

```bash
docker compose up -d --build
```

| O quê | Endereço |
|-------|----------|
| API | http://localhost:8000/health |
| Grafana | http://localhost:3000 (usuário/senha do `.env`, padrão `admin`/`admin`; também abre sem login como visualizador) |
| Prometheus | http://localhost:9090 |

**3. Gerar tráfego para o dashboard**

```bash
pip install requests
python scripts/gerar_trafego.py --segundos 120 --rps 8
```

O script mistura chamadas normais com algumas inválidas (400 e 404) para os painéis de erro terem dados.

**4. Simular problemas (opcional)**

```bash
# 15% das requisições retornam 500 e cada uma demora +300ms
FALHA_SIMULADA_PCT=15 LATENCIA_EXTRA_MS=300 docker compose up -d api

# voltar ao normal
docker compose up -d api
```

No PowerShell:

```powershell
$env:FALHA_SIMULADA_PCT=15; $env:LATENCIA_EXTRA_MS=300; docker compose up -d api
Remove-Item Env:FALHA_SIMULADA_PCT, Env:LATENCIA_EXTRA_MS; docker compose up -d api
```

**Menu do terminal**

```bash
docker compose run --rm app
```

**Sem Docker**

```bash
pip install -r requirements-dev.txt
python src/main.py          # menu
python src/api.py           # API em http://127.0.0.1:8000
pytest                      # testes
ruff check .                # lint
bandit -r src               # SAST
```

**Derrubar tudo**

```bash
docker compose down        # mantém os dados
docker compose down -v     # apaga também os volumes
```

---

## Demonstração ao vivo

Para o deploy cair na mesma máquina onde o Grafana está rodando, usamos um runner self-hosted do GitHub Actions.

**Preparação (uma vez só):**

1. Na máquina da apresentação, subir a stack: `docker compose up -d --build`.
2. No GitHub: **Settings > Actions > Runners > New self-hosted runner**, escolher o sistema da máquina e seguir os comandos mostrados (baixar, `config` e `run`). Deixar o runner rodando durante a apresentação.
3. Em **Settings > Secrets and variables > Actions > Variables**, criar `DEPLOY_LOCAL` com valor `true`.
4. Deixar o Grafana aberto em http://localhost:3000 e o tráfego rodando: `python scripts/gerar_trafego.py --segundos 900`.

**Roteiro:**

1. Mostrar o dashboard com a versão atual no painel "Versão em execução".
2. Fazer uma alteração pequena (por exemplo subir o `VERSION` de `1.1.0` para `1.2.0` ou mudar uma mensagem da API), commitar e dar push na `main`.
3. Acompanhar na aba Actions: testes e segurança em paralelo, build, Trivy da imagem, push, homologação e deploy local.
4. Quando o `deploy-local` terminar, o painel "Versão em execução" muda para o novo commit e o "Uptime" zera. O tráfego continua aparecendo e os logs já saem com a versão nova.
5. Extra: mostrar a aba **Security** com os relatórios do Bandit e do Trivy, e um pipeline barrado (por exemplo, voltando o `requests` para `2.31.0` num PR, o Trivy aponta as CVEs).

---

## Análise de riscos

| # | Risco | Prob. | Impacto | O que fizemos |
|---|-------|-------|---------|---------------|
| 1 | Dependência com vulnerabilidade conhecida | Alta | Alto | Trivy no repositório e na imagem a cada push, bloqueando HIGH/CRITICAL com correção. Já pegou casos reais (ver abaixo) |
| 2 | Código com padrão inseguro (shell injection, `debug=True`, bind em 0.0.0.0 etc.) | Média | Alto | Bandit no pipeline. A API local sobe em `127.0.0.1`; no container quem expõe a porta é o Gunicorn |
| 3 | Segredo commitado (chave do Supabase, senha do banco) | Média | Alto | `.env` no `.gitignore`, só o `.env.example` no repositório, scanner de segredos do Trivy no pipeline, secrets do GitHub por ambiente |
| 4 | Ferramenta do pipeline comprometida (supply chain) | Baixa | Alto | Trivy fixado por digest; container rodando com usuário sem privilégio (`medcontrol`, uid 1000) |
| 5 | ViaCEP lento ou fora do ar | Média | Médio | timeout de 5 s, métrica `medcontrol_cep_consultas_total` e latência por rota no dashboard. Nos testes o p95 dessa rota ficou em segundos, enquanto as outras ficam em milissegundos |
| 6 | Deploy de versão quebrada | Média | Alto | smoke test do menu e da API antes do push e em homologação; rollback automático e manual em produção |
| 7 | Falha passar despercebida | Média | Médio | alertas de API fora, taxa de erro e latência no Prometheus; dashboard com os quatro sinais de ouro |
| 8 | Acesso indevido ao Grafana/Prometheus | Baixa | Médio | portas presas em `127.0.0.1`; senha do Grafana vem do `.env`. Num ambiente real, desligar o acesso anônimo |
| 9 | Gravação concorrente no `medicamentos.json` | Média | Médio | trava (`threading.Lock`) na API e Gunicorn com 1 worker. A solução definitiva é migrar para o Postgres |

### Problemas encontrados pelos scanners

- **`requests==2.31.0`**: o Trivy apontou CVE-2024-35195, CVE-2024-47081 e CVE-2026-25645. Atualizado para `2.33.0`.
- **Imagem base `python:3.11-slim`**: o Trivy na imagem achou CVE-2026-24049 (`wheel`) e CVE-2026-23949 (`jaraco.context`, que vem embutido no `setuptools`), as duas HIGH. A aplicação não usa nenhum dos dois em tempo de execução, então o Dockerfile remove `setuptools` e `wheel` da imagem final. Também foi incluído `apt-get upgrade` para pegar correções do sistema.

---

## Post-mortem (exercício)

**Incidente simulado:** aumento da taxa de erro e da latência da API depois de um deploy.

Para testar se a observabilidade realmente avisa quando algo dá errado, subimos a API com `FALHA_SIMULADA_PCT=10` e `LATENCIA_EXTRA_MS=40` enquanto o gerador de tráfego rodava a 8 req/s, simulando uma versão com defeito. Os tempos abaixo foram medidos consultando o Prometheus a cada 10 segundos.

**Linha do tempo**

| Momento | O que aconteceu |
|---------|-----------------|
| T+0 | "Deploy" da versão com defeito (container recriado com as variáveis de falha) |
| T+30s | Taxa de erros 5xx em 6%: o painel fica vermelho e aparece a série 500 em "Respostas por status" |
| T+50s | Alertas `TaxaDeErroAlta` e `LatenciaAlta` em *pending* |
| T+1min10 | A taxa oscilou para perto de 5% e o `TaxaDeErroAlta` voltou para inativo, reiniciando a contagem de 1 minuto |
| T+2min30 | `TaxaDeErroAlta` em *firing*, com a taxa de erro em 12% |
| T+3min | Rollback: container recriado sem as variáveis de falha |
| T+3min40 | Taxa de erro em 0% |
| T+4min | Alertas resolvidos |

No painel de logs as linhas `ERROR` mostram `falha simulada (FALHA_SIMULADA_PCT)` no stacktrace, então a causa aparece direto no Grafana, sem precisar entrar no container.

**Impacto:** 85 de 756 requisições (11%) retornaram 500 durante os 3 minutos do incidente.

**Causa raiz:** versão com defeito publicada (simulada por variável de ambiente).

**O que funcionou**
- O dashboard mostrou o problema em cerca de 30 segundos.
- Os logs estruturados deixaram a causa visível no Grafana.
- O rollback derrubou a taxa de erro para zero em menos de 1 minuto.

**O que deu errado / aprendemos**
- O alerta `LatenciaAlta` também disparou, mas por causa da rota de CEP, que depende do ViaCEP e tem p95 de alguns segundos mesmo com a API saudável. Era um alerta que ia disparar o tempo todo. **Corrigido:** a rota de CEP saiu da regra, e a latência dela continua visível no painel "Latência p95 por rota".
- Com a taxa de erro perto do limite de 5%, o alerta ficou indo e voltando entre *pending* e inativo, o que atrasou o disparo em cerca de 1 minuto.

**Próximos passos**
- Notificação dos alertas (Alertmanager com e-mail ou Discord).
- Rollback automático também no ambiente local, a partir do alerta.
- Smoke test com mais requisições, para pegar taxa de erro antes do deploy.
- Cache do ViaCEP no Redis para reduzir a latência e a dependência externa.

---

## Estrutura do projeto

```
.github/workflows/   ci.yml (pipeline) e rollback.yml (rollback manual)
docker/              init.sql do Postgres
docs/                DEPLOY.md e imagens
observabilidade/     configurações do Prometheus, Loki, Alloy e Grafana (+ dashboard)
scripts/             smoke tests e gerador de tráfego
src/                 main.py (menu), api.py (API), observabilidade.py (métricas e logs)
testes/              testes com pytest
```

## 👥 Integrantes do Projeto
* Victor Hugo Dantas
* Pedro da Silva Andrade
* Mateus Volkmer Amaral
