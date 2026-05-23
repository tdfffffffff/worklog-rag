# Intern Activity Tracking System

An end-to-end AI-powered pipeline that automatically tracks, summarises, and reports daily intern work activities using a **Hybrid RAG (Retrieval-Augmented Generation)** architecture on Azure.

---

## Project Summary

I designed and built this system to automatically collect daily work activity logs, generate intelligent summaries using GPT, and store them in Azure cloud infrastructure for retrieval and weekly reporting.

**Daily**: Collects terminal commands, edited files, and Claude Code conversations → GPT generates a structured daily summary (tasks completed, tools used, problems encountered, blockers).

**Weekly**: Aggregates all daily summaries → GPT generates a structured weekly report with executive summary, key accomplishments, challenges, and next steps.

---

## Architecture

```
┌──────────────────────────────────────────────────────────────┐
│                        Daily Run                             │
│                                                              │
│  ~/.bash_history                                             │
│  ~/project/**      ──► log_collector.py ──► raw logs         │
│  ~/.claude/**                                    │           │
│                                                  ▼           │
│                                         agent_harness.py     │
│                                         (LangGraph pipeline) │
│                                                  │           │
│                              ┌───────────────────┤           │
│                              ▼                   ▼           │
│                         GPT-4.1-mini      Cosmos DB          │
│                         (summarise)       (store summary)    │
│                              │                   │           │
│                              └───────────────────┤           │
│                                                  ▼           │
│                                        Cognitive Search      │
│                                        (index as vector)     │
└──────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────┐
│                       Weekly Run                            │
│                                                             │
│  Cosmos DB ───────────────────────────────────┐             │
│  Cognitive Search (semantic retrieval) ───────┼──► GPT-4.1  │
│  Azure SQL (structured activities) ───────────┘      │      │
│                                                      ▼      │
│                                              Weekly Report  │
└─────────────────────────────────────────────────────────────┘
```

### RAG Type: Hybrid RAG

| Component | Type | Purpose |
|-----------|------|---------|
| Azure Cognitive Search | Semantic (vector) retrieval | Finds relevant past summaries by meaning |
| Azure Cosmos DB | Document retrieval | Stores and retrieves full daily summaries by date |
| Azure SQL | Structured retrieval | Tracks activities with timestamps and durations |

### LangGraph Pipeline (agent_harness.py)

```
[collect] → [summarize] → [store] → [retrieve] → END
```

| Node | What it does |
|------|-------------|
| `collect` | Reads terminal history, edited files, Claude Code conversations |
| `summarize` | Sends raw logs to GPT-4.1-mini → structured daily summary |
| `store` | Saves summary to Cosmos DB + indexes as vector in Cognitive Search |
| `retrieve` | Fetches semantically similar past summaries for context |

---

## Technology Stack

| Category | Technologies |
|----------|-------------|
| AI/ML | Azure OpenAI (GPT-4.1-mini, GPT-4.1, text-embedding-ada-002), LangChain, LangGraph |
| Cloud | Azure Cosmos DB, Azure Cognitive Search, Azure SQL, Azure Key Vault, Azure Container Apps |
| Infrastructure | Docker, Python 3.11, pyodbc, Azure Container Apps |
| Security | Azure Key Vault (secrets), DefaultAzureCredential (zero hardcoded credentials), Managed Identity |

---

## Project Structure

```
intern-rag/
├── config.py           # Azure Key Vault secret loader
├── log_collector.py    # Collects terminal, VS Code, and Claude Code logs
├── agent_harness.py    # LangGraph daily pipeline
├── rag_pipeline.py     # Vector embedding and semantic search
├── cosmos_store.py     # Cosmos DB read/write
├── sql_mcp.py          # Azure SQL structured activity logging
├── weekly_report.py    # Weekly report generator
├── schema.sql          # Azure SQL table schema
└── requirements.txt    # Python dependencies
```

---

## Prerequisites

- Python 3.11+
- Azure subscription with the following resources:
  - Azure OpenAI Service (deployments: `gpt-4.1-mini`, `gpt-4.1`, `text-embedding-ada-002`)
  - Azure Cognitive Search
  - Azure Cosmos DB (NoSQL API)
  - Azure SQL Database
  - Azure Key Vault
- Azure CLI installed and logged in (`az login`)
- Microsoft ODBC Driver 18 for SQL Server

---

## Setup

### 1. Clone the repository

```bash
git clone https://github.com/<your-username>/intern-rag.git
cd intern-rag
```

### 2. Create and activate a Python virtual environment

```bash
python3 -m venv venv
source venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure Azure Key Vault

Set your Key Vault URL as an environment variable:

```bash
export AZURE_KEYVAULT_URL="https://<your-keyvault-name>.vault.azure.net/"
```

Add the following secrets to your Key Vault:

| Secret Name | Description |
|-------------|-------------|
| `AZURE-OAI-ENDPOINT` | Azure OpenAI endpoint URL |
| `AZURE-OAI-KEY` | Azure OpenAI API key |
| `AZURE-SEARCH-ENDPOINT` | Azure Cognitive Search endpoint URL |
| `AZURE-SEARCH-KEY` | Azure Cognitive Search admin key |
| `AZURE-COSMOS-ENDPOINT` | Cosmos DB account endpoint URL |
| `AZURE-COSMOS-KEY` | Cosmos DB primary key |
| `AZURE-SQL-CONN` | Azure SQL ADO.NET connection string |

### 5. Log in to Azure

```bash
az login
# For organisations requiring device code auth:
az login --use-device-code --tenant <your-tenant-id>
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
client = CosmosClient(config.COSMOS_ENDPOINT, config.COSMOS_KEY)
db = client.create_database_if_not_exists('InternLogs')
db.create_container_if_not_exists(
    id='DailySummaries',
    partition_key=PartitionKey(path='/week_id')
)
print('Done.')
"
```

Create the Azure SQL table (run in Azure Portal Query Editor or any SQL client):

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

### 7. Enable bash history timestamps (recommended)

```bash
echo 'export HISTTIMEFORMAT="%F %T "' >> ~/.bashrc && source ~/.bashrc
```

This ensures the log collector only captures today's terminal commands going forward.

---

## Usage

### Daily summary (run at end of each day)

```bash
python agent_harness.py
```

**Example output:**

```
[cosmos_store] Saved summary for 2026-05-14.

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

### Weekly report (run on Fridays)

```bash
python weekly_report.py
```

For a custom date range:

```bash
python weekly_report.py 2026-05-12 2026-05-14
```

**Example output:**

```
=== REPORT: 2026-05-12 → 2026-05-14 ===

### 1. Executive Summary
During the reporting period, the intern focused on configuring
secure development environments, integrating AI tooling, and
establishing Azure cloud infrastructure for a RAG project...

### 2. Daily Highlights
**2026-05-12** — Development environment setup, Claude AI CLI configuration
**2026-05-13** — VS Code, Node.js, npm setup
**2026-05-14** — Azure CLI, full pipeline deployment and infrastructure setup

### 3. Key Accomplishments
- Successfully deployed end-to-end AI pipeline on Azure
- Resolved Azure SQL connectivity using token-based Azure AD authentication
...
```

### View stored summaries

```bash
python -c "
import cosmos_store
items = cosmos_store.get_week_summaries('2026-W19')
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
sql_mcp.log_activity('2026-05-14', 'development', 'Set up Azure infrastructure and ran first pipeline', 120)
"
```

---

## Docker Deployment

This project was containerised using Docker and deployed as an Azure Container Apps Job. The Dockerfile is not included here as it contains environment-specific configuration. Below is the general pattern to containerise this project for your own environment.

### Base image

Use an official Python image:

```dockerfile
FROM python:3.11-slim
```

### Install dependencies and run

```dockerfile
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
CMD ["python", "agent_harness.py"]
```

### Run locally

```bash
docker build -t intern-rag .
docker run -e AZURE_KEYVAULT_URL="https://<your-keyvault-name>.vault.azure.net/" intern-rag
```

For production, deploy as an **Azure Container Apps Job** with a Managed Identity assigned and granted access to Key Vault — no credentials needed in the container.

---

## Key Design Decisions

**Why LangGraph over plain LangChain?**
LangGraph manages shared state across multiple pipeline steps. The summary generated in step 2 is automatically available to steps 3 and 4 without manual passing. It also supports conditional branching, loops, and human-in-the-loop steps for future extensibility.

**Why Hybrid RAG?**
A single retrieval method is insufficient:
- Keyword search misses semantically similar content
- Vector search alone can't filter precisely by date or duration
- Combining semantic (Cognitive Search) + structured (SQL) + document (Cosmos DB) retrieval produces more accurate and grounded weekly reports

**Why Azure Key Vault + DefaultAzureCredential?**
Zero credentials stored in code. The same codebase runs locally (using `az login`) and in production (using Managed Identity) without any changes.

---

## Skills Demonstrated

- **Agentic AI**: Multi-step LangGraph pipeline with shared state management
- **RAG architecture**: Hybrid semantic + structured retrieval
- **Azure cloud**: OpenAI, Cognitive Search, Cosmos DB, SQL, Key Vault, Container Apps
- **Security**: Managed Identity, Key Vault secrets, zero hardcoded credentials
- **Containerisation**: Dockerised the application for deployment as an Azure Container Apps Job
- **Python**: Type hints, modular design, error handling