# worklog-rag

AI-powered developer worklog and knowledge intelligence system that automatically captures coding activity from terminal commands, VS Code edits, and Claude Code conversations throughout the workday. It transforms this activity into structured daily and weekly reports using GPT-4.1, while building a continuously searchable semantic memory of developer work.

Built with a hybrid RAG pipeline leveraging Azure Cognitive Search, LangGraph, Cosmos DB, and Azure SQL to convert raw engineering activity into contextualised insights, progress tracking, and institutional knowledge.

**Tech stack:** Azure OpenAI (GPT-4.1, GPT-4.1-mini, text-embedding-ada-002) · LangGraph · Cosmos DB · Azure Cognitive Search · Azure SQL · Azure Key Vault · Docker

**Key outcomes:**
- Eliminates manual journalling of softwaren engineering activities entirely
- Generates structured daily summaries automatically at end of each workday
- Builds a semantic memory of all developer activity, searchable by meaning
- Enables full-history retrieval across coding work and AI interactions via hybrid BM25 + vector search
- Synthesises cross-day activity into polished weekly reports with executive summaries, accomplishments, and blockers

---

## Table of Contents

1. [System overview](#system-overview)
2. [System architecture](#system-architecture)
   - [Daily pipeline](#daily-pipeline)
   - [Weekly report pipeline](#weekly-report-pipeline)
   - [Data flow diagram](#data-flow-diagram)
3. [LangGraph pipeline deep dive](#langgraph-pipeline-deep-dive)
4. [Hybrid RAG design](#hybrid-rag-design)
5. [Technology choices and rationale](#technology-choices-and-rationale)
6. [Repository structure](#repository-structure)
7. [Prerequisites](#prerequisites)
8. [Local setup](#local-setup)
9. [Azure infrastructure setup](#azure-infrastructure-setup)
10. [Running the pipelines](#running-the-pipelines)
11. [Docker deployment](#docker-deployment)
12. [Security model](#security-model)
13. [Configuration reference](#configuration-reference)
14. [Bash history setup](#bash-history-setup)

---

## System overview

During a software engineering internship, keeping track of what you actually accomplished each day is surprisingly difficult. You are constantly context-switching between debugging, researching, coding, reading documentation, and experimenting. Yet when it comes time to write a weekly update or reflect on your progress, most of that work is scattered across terminals, editors, and AI conversations.

**worklog-rag** solves this by transforming raw developer activity into a living, searchable knowledge base and automated internship journal.

The system continuously collects three sources of ground-truth activity data:

| Source | What it captures |
|---|---|
| `~/.bash_history` (timestamped) | Every terminal command, filtered to today's timestamps |
| `~/intern-rag/**` and `~/projects/**` | Every `.py`, `.js`, `.ts`, `.sql`, `.md`, and other code file edited or created today |
| `~/.claude/projects/**` (JSONL) | Full Claude Code conversations — user prompts and assistant responses |

Each evening, `agent_harness.py` processes and summarises the day's activity using GPT-4.1-mini, storing a structured output in Azure Cosmos DB and indexing it as a 1536-dimension vector in Azure Cognitive Search. At the end of each week, `weekly_report.py` uses GPT-4.1 to synthesise all daily summaries — pulled from Cosmos DB, semantically re-retrieved from Cognitive Search via hybrid BM25 + HNSW search, and supplemented with structured activity metrics from Azure SQL — into a polished report.

The result is an AI-powered developer worklog and hybrid RAG system that automatically documents your engineering journey with zero manual journalling, while making your entire internship history searchable, queryable, and easy to reflect on.

---

## System architecture

### Daily pipeline

```
~/.bash_history (timestamped)   ┐
~/intern-rag/** (file edits)    ├──► log_collector.py ──► raw activity dict
~/.claude/projects/** (JSONL)   ┘

raw activity dict
        │
        ▼
agent_harness.py  (LangGraph pipeline)
    │
    ├── [node] collect    – read terminal history, VS Code edits, Claude Code conversations
    ├── [node] summarize  – GPT-4.1-mini: generate ≤300-word daily summary (4 sections)
    ├── [node] store      – upsert to Cosmos DB + embed and index in Cognitive Search
    └── [node] retrieve   – hybrid search for semantically similar past summaries (context)
```

### Weekly report pipeline

```
Azure Cosmos DB          ──► daily summaries retrieved by week_id
Azure Cognitive Search   ──► hybrid BM25 + vector search across all past days
Azure SQL                ──► structured activity log (type, description, duration)
        │
        ▼
weekly_report.py
    │
    └── GPT-4.1 ──► structured weekly report printed to stdout
```

### Data flow diagram

```
┌──────────────────────────────────────────────────────────────┐
│                   Developer Machine                          │
│                                                              │
│  ~/.bash_history   ──┐                                       │
│  ~/intern-rag/**   ──┼──► log_collector.py                   │
│  ~/.claude/**      ──┘          │                            │
└─────────────────────────────────┼────────────────────────────┘
                                  │ raw activity dict
                                  ▼
                    ┌─────────────────────────┐
                    │     agent_harness.py    │
                    │    (LangGraph, 4 nodes) │
                    └──────┬──────────────────┘
                           │
              ┌────────────┼────────────┐
              ▼            ▼            ▼
        ┌──────────┐ ┌──────────┐ ┌──────────────┐
        │GPT-4.1   │ │Cosmos DB │ │  Azure       │
        │  -mini   │ │(document │ │  Cognitive   │
        │(summarise│ │  store)  │ │  Search      │
        │+ retrieve│ │          │ │(vector index)│
        └──────────┘ └──────────┘ └──────────────┘
                                       │
                    ┌──────────────────┘
                    │ weekly run (hybrid retrieval)
                    ▼
        ┌───────────────────────────────────────┐
        │           weekly_report.py            │
        │                                       │
        │  Cosmos DB (daily summaries)          │
        │  + Cognitive Search (hybrid search)   │
        │  + Azure SQL (activity metrics)       │
        │  + GPT-4.1 (narrative synthesis)      │
        └──────────────┬────────────────────────┘
                       │
                       ▼
              Structured weekly report (stdout)
```

---

## LangGraph pipeline deep dive

`agent_harness.py` implements a four-node LangGraph `StateGraph` operating on a shared `AgentState` TypedDict:

```python
class AgentState(TypedDict):
    date: str
    week_id: str
    raw_logs: dict
    summary: str
    context: list[dict]
```

| Node | Function | What it does |
|---|---|---|
| `collect` | `collect_node` | Calls `log_collector.collect_today()` — returns a dict with keys `claude`, `vscode`, `terminal` |
| `summarize` | `summarize_node` | Concatenates non-empty log sources (truncated to 12,000 chars), sends to GPT-4.1-mini with a fixed 4-section system prompt |
| `store` | `store_node` | Upserts summary doc to Cosmos DB via `cosmos_store.save_summary()`, then embeds and indexes via `rag_pipeline.index_summary()` |
| `retrieve` | `retrieve_node` | Runs a hybrid search for `"activities for week {week_id}"` to populate `state["context"]` with semantically similar past summaries |

Edges are linear: `collect → summarize → store → retrieve → END`.

**Why LangGraph over a plain for-loop?** Shared state flows through every node without manual parameter passing. When a bug occurs mid-pipeline (e.g. empty summary, Cosmos DB timeout), you can inspect the exact `AgentState` at the failing node without adding ad-hoc print statements. Adding retry edges, conditional branches, or a human-in-the-loop step in future requires changing only the graph definition, not the node functions.

---

## Hybrid RAG design

The weekly report uses three complementary retrieval strategies, each serving a different query pattern:

| Store | Retrieval type | Query pattern | Why it's here |
|---|---|---|---|
| Azure Cognitive Search | BM25 full-text + HNSW vector (hybrid) | Semantic: "key accomplishments challenges tools used this week" | Catches both exact keyword matches (`pyodbc`, `ARM template`) and semantic equivalences (`cloud deployment` ≈ `Container Apps`) |
| Azure Cosmos DB | Document lookup by `week_id` partition key | Point read: `get_week_summaries("2026-W19")` | O(1) retrieval of the full text of every daily summary in the week |
| Azure SQL | Aggregation query by date range | Structured: `SELECT * FROM InternActivities WHERE activity_date BETWEEN ? AND ?` | Provides timestamped activity records with type, description, and duration for data-driven report sections |

All three are concatenated into the GPT-4.1 context window for weekly report generation. Using any one source alone would miss coverage — SQL has no natural language, Cosmos DB has no vector search, and Cognitive Search alone has no structured activity durations.

**How hybrid search works in `rag_pipeline.retrieve()`:** a single call to `SearchClient.search()` passes both `search_text` (triggering BM25) and `vector_queries` (triggering HNSW over `text-embedding-ada-002` embeddings). Azure Cognitive Search fuses the two result sets using Reciprocal Rank Fusion (RRF) server-side. No additional infrastructure or reranking code is needed.

---

## Technology choices and rationale

### GPT-4.1-mini (daily) vs GPT-4.1 (weekly)

| | GPT-4.1-mini | GPT-4.1 |
|---|---|---|
| Used for | Daily summaries | Weekly reports |
| Input complexity | Structured log text (repetitive, formulaic) | Cross-day narrative synthesis |
| Cost | ~10× cheaper | Higher |
| Quality difference | Minimal for structured summarisation | Meaningful for narrative reasoning and executive summaries |

Running daily on mini and weekly on full GPT-4.1 gives the best cost-quality trade-off.

### text-embedding-ada-002 (1536 dims)

The HNSW index schema in Cognitive Search is defined with `vector_search_dimensions=1536` matching ada-002's output. The `_embed()` function in `rag_pipeline.py` is used in both `index_summary()` (at store time) and `retrieve()` (at query time), ensuring the embedding space is consistent.

### Why both Cosmos DB and Azure SQL?

The two stores are not redundant — they serve different query patterns:

**Cosmos DB** is optimised for fast point reads by partition key (`week_id`) — O(1) lookup of all summaries for a given week. The flexible NoSQL schema means daily summary documents can evolve (e.g. adding new fields) without migrations.

**Azure SQL** is used for aggregation queries: duration sums, activity counts by type, date-range filters. These are standard SQL operations that would require multiple round-trips or client-side computation in Cosmos DB. The weekly report's structured activities section is generated from a single SQL `SELECT` with a date range filter.

### Docker + Azure Container Apps

The pipeline requires the Microsoft ODBC Driver 18 for SQL Server installed at the OS level. Azure Functions (Consumption plan) doesn't support custom system packages. Docker provides a reproducible runtime environment with the driver baked in. Azure Container Apps Jobs support cron scheduling natively (KEDA-based) and scale to zero between runs, with Managed Identity working out of the box — no credentials inside the container.

### DefaultAzureCredential

The same codebase runs locally (resolves to `az login` session) and in production (resolves to Container Apps Managed Identity) without any code changes. All secrets are fetched from Key Vault at runtime via `config.py`; no credentials appear in environment variables, source code, or CI secrets.

---

## Repository structure

```
worklog-rag2/
├── config.py                # Azure Key Vault secret loader (DefaultAzureCredential)
├── log_collector.py         # Data collection: bash history, VS Code edits, Claude Code JSONL
├── agent_harness.py         # LangGraph daily pipeline (collect → summarize → store → retrieve)
├── rag_pipeline.py          # text-embedding-ada-002 embedding, Cognitive Search index management, hybrid retrieval
├── cosmos_store.py          # Cosmos DB read/write helpers
├── sql_mcp.py               # Azure SQL activity log helpers
├── weekly_report.py         # Weekly report generation (GPT-4.1, custom date range supported)
├── schema.sql               # Azure SQL DDL: InternActivities table
├── provision_container.sh   # One-time Azure infrastructure provisioning script
├── Dockerfile               # Container image for Azure Container Apps deployment
├── requirements.txt         # Python dependencies
└── .gitignore
```

---

## Prerequisites

- Python 3.11+
- Docker (for containerised deployment)
- Azure CLI (`az`) installed and authenticated
- An Azure subscription with the following resources provisioned:
  - Azure OpenAI Service with deployments: `gpt-4.1-mini`, `gpt-4.1`, `text-embedding-ada-002`
  - Azure Cognitive Search (standard tier for vector search)
  - Azure Cosmos DB (NoSQL API)
  - Azure SQL Database
  - Azure Key Vault
- Microsoft ODBC Driver 18 for SQL Server (required by `pyodbc`)

---

## Local setup

### 1. Clone and enter the repository

```bash
git clone https://github.com/tdfffffffff/worklog-rag2.git
cd worklog-rag2
```

### 2. Create and activate a virtual environment

```bash
python3 -m venv venv
source venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Authenticate with Azure

```bash
az login
# If your organisation requires device code auth (e.g. in WSL):
az login --use-device-code --tenant <your-tenant-id>
az account set --subscription <your-subscription-id>
```

The `--use-device-code` flag initiates an OAuth device flow so you can authenticate from your laptop browser while the CLI waits in the terminal. The `--tenant` flag scopes the login to your organisation's Azure AD tenant.

### 5. Set the Key Vault URL

```bash
export AZURE_KEYVAULT_URL="https://<your-keyvault-name>.vault.azure.net/"
```

### 6. One-time infrastructure setup

Create the Cognitive Search vector index:

```bash
python -c "import rag_pipeline; rag_pipeline.ensure_index()"
```

Create the Cosmos DB database and container:

```bash
python -c "
from azure.cosmos import CosmosClient, PartitionKey
import config
client = CosmosClient(config.AZURE_OAI_ENDPOINT, config.AZURE_OAI_KEY)
db = client.create_database_if_not_exists('InternLogs')
db.create_container_if_not_exists(
    id='DailySummaries',
    partition_key=PartitionKey(path='/week_id')
)
print('Done.')
"
```

Initialise the Azure SQL table (run against your Azure SQL Database):

```sql
-- schema.sql
IF NOT EXISTS (
    SELECT * FROM sysobjects WHERE name='InternActivities' AND xtype='U'
)
CREATE TABLE InternActivities (
    id             INT IDENTITY PRIMARY KEY,
    activity_date  DATE         NOT NULL,
    activity_type  NVARCHAR(64),
    description    NVARCHAR(1024),
    duration_min   INT          DEFAULT 0,
    created_at     DATETIME     DEFAULT GETUTCDATE()
)
```

### 7. Enable bash history timestamps

```bash
echo 'export HISTTIMEFORMAT="%s "' >> ~/.bashrc && source ~/.bashrc
```

This is required for `log_collector.py` to filter terminal commands to today only. Without timestamps, the last 100 lines of history are used as a fallback (noisier summaries). See [Bash history setup](#bash-history-setup) for details.

---

## Azure infrastructure setup

### Store secrets in Key Vault

```bash
KV="<your-keyvault-name>"

az keyvault secret set --vault-name $KV --name AZURE-OAI-ENDPOINT    --value "<value>"
az keyvault secret set --vault-name $KV --name AZURE-OAI-KEY          --value "<value>"
az keyvault secret set --vault-name $KV --name AZURE-SEARCH-ENDPOINT  --value "<value>"
az keyvault secret set --vault-name $KV --name AZURE-SEARCH-KEY        --value "<value>"
az keyvault secret set --vault-name $KV --name AZURE-COSMOS-ENDPOINT  --value "<value>"
az keyvault secret set --vault-name $KV --name AZURE-COSMOS-KEY        --value "<value>"
az keyvault secret set --vault-name $KV --name AZURE-SQL-CONN          --value "<value>"
```

All secrets are loaded at runtime by `config.py` using `DefaultAzureCredential`. No credentials are ever written to `.env`, source code, or CI configuration.

---

## Running the pipelines

### Daily summary (run at end of each workday)

```bash
python agent_harness.py
```

Example output:

```
[cosmos_store] Saved summary for 2026-05-22.

=== TODAY'S SUMMARY ===
Key tasks completed:
- Configured Azure CLI with tenant-specific login and set up Key Vault environment variables.
- Provisioned Azure Cognitive Search index, Cosmos DB container, and Azure SQL table.
- Ran first successful daily summary pipeline — logs collected, summarised, stored, and indexed.
- Fixed LangChain import paths and pyodbc authentication for Azure SQL connectivity.

Tools used:
- Bash terminal, Python (venv, pip), Azure CLI, LangChain, LangGraph

Problems encountered:
- LangChain 1.x breaking change required updating import paths to langchain_core.messages.
- Azure SQL connectivity issues resolved using token-based Azure AD authentication.

Blockers:
- None.
```

### Weekly report (run on Fridays, or any day for the current Mon–today range)

```bash
python weekly_report.py
```

For a custom date range:

```bash
python weekly_report.py 2026-05-18 2026-05-22
```

Example output:

```
=== REPORT: 2026-05-18 → 2026-05-22 ===

### 1. Executive Summary
During the reporting period, focus was on configuring secure development
environments, integrating Azure AI tooling, and deploying the hybrid
RAG pipeline on Azure infrastructure...

### 2. Daily Highlights
2026-05-19 — Development environment setup, Claude AI CLI configuration
2026-05-20 — VS Code, Node.js, npm setup and project scaffolding
2026-05-21 — Azure CLI, full pipeline deployment and infrastructure setup
2026-05-22 — Debugging LangChain imports, SQL auth, first end-to-end run

### 3. Key Accomplishments
- Successfully deployed end-to-end AI pipeline on Azure
- Resolved Azure SQL connectivity using token-based Azure AD authentication
...
```

### View stored summaries from Cosmos DB

```bash
python -c "
import cosmos_store
items = cosmos_store.get_week_summaries('2026-W21')
for item in sorted(items, key=lambda x: x['date']):
    print(f'=== {item[\"date\"]} ===')
    print(item['summary'])
    print()
"
```

### Log a manual activity to Azure SQL

```bash
python -c "
import sql_mcp
sql_mcp.log_activity('2026-05-22', 'development', 'Set up Azure infrastructure and ran first pipeline', 120)
"
```

---

## Docker deployment

The `Dockerfile` builds a container image suitable for deployment as an Azure Container Apps Job.

### Build and run locally

```bash
docker build -t worklog-rag2 .
docker run -e AZURE_KEYVAULT_URL="https://<your-keyvault-name>.vault.azure.net/" worklog-rag2
```

### Deploy to Azure Container Apps

Use `provision_container.sh` for one-time environment provisioning, then push to Azure Container Registry:

```bash
ACR="<your-acr-name>"
az acr login --name $ACR
docker build -t $ACR.azurecr.io/worklog-rag2:latest .
docker push $ACR.azurecr.io/worklog-rag2:latest
```

Create two scheduled jobs in Azure Container Apps:

**Daily job** — runs at 23:55 every weekday:
```
Schedule: 0 55 23 * * 1-5
Command:  python agent_harness.py
```

**Weekly job** — runs every Friday at 22:00:
```
Schedule: 0 0 22 * * 5
Command:  python weekly_report.py
```

Assign a Managed Identity to the Container Apps environment and grant it **Key Vault Secrets User** on your Key Vault. No credentials need to be injected into the container.

---

## Security model

| Concern | Approach |
|---|---|
| API keys and DB passwords | Stored exclusively in Azure Key Vault; fetched at runtime via `config.py`; never in source code or environment files |
| Local authentication | `DefaultAzureCredential` resolves to the active `az login` session |
| Container identity | Managed Identity assigned to the Container Apps environment; no credentials inside the image |
| Raw logs | Excluded from git via `.gitignore`; not persisted to disk in production |
| Principle of least privilege | Managed Identity granted only: Key Vault Secrets User · Cosmos DB Contributor (scoped to database) · Search Index Data Contributor · SQL db_datawriter |

---

## Configuration reference

All secrets are fetched from Key Vault by `config.py`. The `AZURE_KEYVAULT_URL` environment variable is the only value that must be set in the environment.

| Key Vault Secret Name | Description |
|---|---|
| `AZURE-OAI-ENDPOINT` | Azure OpenAI resource endpoint |
| `AZURE-OAI-KEY` | Azure OpenAI API key |
| `AZURE-SEARCH-ENDPOINT` | Azure Cognitive Search endpoint |
| `AZURE-SEARCH-KEY` | Azure Cognitive Search admin key |
| `AZURE-COSMOS-ENDPOINT` | Cosmos DB account endpoint |
| `AZURE-COSMOS-KEY` | Cosmos DB primary key |
| `AZURE-SQL-CONN` | Azure SQL ADO.NET connection string |

Model deployment names used in code:

| Deployment | Used in | Purpose |
|---|---|---|
| `gpt-4.1-mini` | `agent_harness.py` | Daily summary generation |
| `gpt-4.1` | `weekly_report.py` | Weekly report synthesis |
| `text-embedding-ada-002` | `rag_pipeline.py` | 1536-dim vector embeddings |

---

## Bash history setup

For `log_collector.py` to correctly filter terminal commands to today only, your shell must store Unix epoch timestamps alongside each history entry.

Add to `~/.bashrc`:

```bash
export HISTTIMEFORMAT='%s '      # store Unix epoch before each command
export HISTCONTROL=ignoredups    # deduplicate consecutive identical commands
export HISTSIZE=100000           # keep a large history in memory
export HISTFILESIZE=200000       # keep a large history on disk
shopt -s histappend              # append (don't overwrite) history file on shell exit
```

Then reload:

```bash
source ~/.bashrc
```

Verify timestamps are being recorded:

```bash
history | head -5
# Expected output:
#   1  1717200000  python agent_harness.py
#   2  1717200045  git commit -m "fix embedding dims"
#   3  1717200102  docker build -t worklog-rag2 .
```

**Why Unix epoch (`%s`)?** Epoch integers parse unambiguously across locales and time zones — no locale-dependent `strptime` format strings needed. `log_collector.py` compares each timestamp directly against `datetime.date.today()`'s midnight timestamp to decide whether a command falls within today's window.

If timestamps are missing from your history, the collector falls back to the last 100 history lines (all historical commands are included, producing noisier summaries). Fix is to add the `HISTTIMEFORMAT` export and restart the shell.

---

*worklog-rag2 · Built during a software engineering internship · Azure OpenAI · LangGraph · Cosmos DB · Azure Cognitive Search · Azure SQL*
