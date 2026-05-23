# ============================================================
# Base: Microsoft's official Python 3.11 dev container image,
# which ships with common build tools pre-installed and is
# maintained/patched by Microsoft — appropriate for an
# Azure-deployed workload.
#
# The Microsoft ODBC Driver 18 for SQL Server must be installed
# at the OS level (not via pip). This is why Azure Functions
# Consumption plan is unsuitable and Container Apps is used
# instead — full OS-level package control.
# ============================================================

FROM mcr.microsoft.com/devcontainers/python:3.11

# ── Install Microsoft ODBC Driver 18 for SQL Server ──────────────────────────
# Required by pyodbc / sql_mcp.py for Azure SQL connectivity.
# Uses the official Microsoft package repository for Debian 12 (Bookworm).
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        curl \
        gnupg2 \
        apt-transport-https \
    && curl -fsSL https://packages.microsoft.com/keys/microsoft.asc \
        | gpg --dearmor -o /usr/share/keyrings/microsoft.gpg \
    && echo "deb [arch=amd64 signed-by=/usr/share/keyrings/microsoft.gpg] \
        https://packages.microsoft.com/debian/12/prod bookworm main" \
        > /etc/apt/sources.list.d/mssql-release.list \
    && apt-get update \
    && ACCEPT_EULA=Y apt-get install -y --no-install-recommends \
        msodbcsql18 \
        unixodbc-dev \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# ── Python dependencies ───────────────────────────────────────────────────────
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# ── Application source ────────────────────────────────────────────────────────
COPY config.py \
     log_collector.py \
     rag_pipeline.py \
     cosmos_store.py \
     sql_mcp.py \
     agent_harness.py \
     weekly_report.py \
     ./

# ── Default entry point ───────────────────────────────────────────────────────
# Overridden per Container Apps Job:
#   Daily job:  python agent_harness.py
#   Weekly job: python weekly_report.py
CMD ["python", "agent_harness.py"]