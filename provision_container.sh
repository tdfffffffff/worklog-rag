# =============================================================================
# #!/usr/bin/env bash
# Provisions all Azure infrastructure needed to run worklog-rag as two
# Container Apps Jobs (daily summary + weekly report).
#
# Run ONCE from WSL after:
#   1. az login --use-device-code --tenant <your-tenant-id>
#   2. az account set --subscription <your-subscription-id>
#
# Usage:
#   bash provision_container.sh
#
# What this script creates:
#   - Azure Container Registry (ACR)
#   - Container Apps Environment
#   - Daily summary job  (Mon–Fri 23:55 UTC)
#   - Weekly report job  (Sunday 22:00 UTC)
#   - Managed Identity with Key Vault + ACR permissions
# =============================================================================

set -euo pipefail

# ── Configuration — edit these before running ─────────────────────────────────
RG="worklog-rag-rg"                              # Resource group name
LOCATION="southeastasia"                          # Azure region (closest to SG)
ACR_NAME="worklogragacr"                          # Must be globally unique, alphanumeric only
CAE_NAME="worklog-rag-env"                        # Container Apps Environment name
KV_NAME="worklog-rag-kv"                          # Key Vault name (must already exist with secrets)
IMAGE_TAG="worklog-rag:latest"
# ─────────────────────────────────────────────────────────────────────────────

echo ""
echo "=== worklog-rag infrastructure provisioning ==="
echo "Resource group : $RG"
echo "Location       : $LOCATION"
echo "ACR            : $ACR_NAME"
echo "Environment    : $CAE_NAME"
echo "Key Vault      : $KV_NAME"
echo ""

# ── 0. Ensure resource group exists ──────────────────────────────────────────
echo "=== 0. Ensure resource group ==="
az group create \
    --name "$RG" \
    --location "$LOCATION" \
    --output none
echo "Resource group '$RG' ready."

# ── 1. Create Azure Container Registry ───────────────────────────────────────
echo ""
echo "=== 1. Create Azure Container Registry ==="
az acr create \
    --resource-group "$RG" \
    --name "$ACR_NAME" \
    --sku Basic \
    --admin-enabled false \
    --output none
echo "ACR '$ACR_NAME' created."

ACR_SERVER=$(az acr show \
    --name "$ACR_NAME" \
    --resource-group "$RG" \
    --query loginServer \
    --output tsv)
echo "ACR login server: $ACR_SERVER"

# ── 2. Build and push Docker image via ACR Tasks ─────────────────────────────
# Uses ACR Tasks so no local Docker daemon is needed in WSL.
echo ""
echo "=== 2. Build and push image via ACR Tasks ==="
az acr build \
    --registry "$ACR_NAME" \
    --image "$IMAGE_TAG" \
    --file Dockerfile \
    .
echo "Image '$IMAGE_TAG' pushed to $ACR_SERVER."

# ── 3. Create Container Apps Environment ─────────────────────────────────────
echo ""
echo "=== 3. Create Container Apps Environment ==="
az containerapp env create \
    --name "$CAE_NAME" \
    --resource-group "$RG" \
    --location "$LOCATION" \
    --output none
echo "Container Apps Environment '$CAE_NAME' ready."

# ── 4. Retrieve Key Vault URL ─────────────────────────────────────────────────
KV_URL=$(az keyvault show \
    --name "$KV_NAME" \
    --resource-group "$RG" \
    --query properties.vaultUri \
    --output tsv)
echo ""
echo "Key Vault URL: $KV_URL"

# ── 5. Create daily summary job (Mon–Fri 23:55 UTC) ──────────────────────────
echo ""
echo "=== 4. Create daily summary job ==="
az containerapp job create \
    --name "worklog-daily" \
    --resource-group "$RG" \
    --environment "$CAE_NAME" \
    --trigger-type "Schedule" \
    --cron-expression "55 23 * * 1-5" \
    --replica-timeout 1800 \
    --image "$ACR_SERVER/$IMAGE_TAG" \
    --cpu 0.5 \
    --memory 1.0Gi \
    --command "python" "agent_harness.py" \
    --env-vars "AZURE_KEYVAULT_URL=$KV_URL" \
    --registry-server "$ACR_SERVER" \
    --output none
echo "Daily job 'worklog-daily' created (Mon–Fri 23:55 UTC)."

# ── 6. Create weekly report job (Sundays 22:00 UTC) ──────────────────────────
echo ""
echo "=== 5. Create weekly report job ==="
az containerapp job create \
    --name "worklog-weekly" \
    --resource-group "$RG" \
    --environment "$CAE_NAME" \
    --trigger-type "Schedule" \
    --cron-expression "0 22 * * 0" \
    --replica-timeout 1800 \
    --image "$ACR_SERVER/$IMAGE_TAG" \
    --cpu 0.5 \
    --memory 1.0Gi \
    --command "python" "weekly_report.py" \
    --env-vars "AZURE_KEYVAULT_URL=$KV_URL" \
    --registry-server "$ACR_SERVER" \
    --output none
echo "Weekly job 'worklog-weekly' created (Sundays 22:00 UTC)."

# ── 7. Retrieve Managed Identity principal IDs ───────────────────────────────
echo ""
echo "=== 6. Grant Managed Identity access to Key Vault ==="

DAILY_PRINCIPAL=$(az containerapp job show \
    --name "worklog-daily" \
    --resource-group "$RG" \
    --query identity.principalId \
    --output tsv)

WEEKLY_PRINCIPAL=$(az containerapp job show \
    --name "worklog-weekly" \
    --resource-group "$RG" \
    --query identity.principalId \
    --output tsv)

KV_ID=$(az keyvault show \
    --name "$KV_NAME" \
    --resource-group "$RG" \
    --query id \
    --output tsv)

# Grant both jobs Key Vault Secrets User (read-only secrets)
az role assignment create \
    --assignee "$DAILY_PRINCIPAL" \
    --role "Key Vault Secrets User" \
    --scope "$KV_ID" \
    --output none

az role assignment create \
    --assignee "$WEEKLY_PRINCIPAL" \
    --role "Key Vault Secrets User" \
    --scope "$KV_ID" \
    --output none

echo "Key Vault Secrets User granted to both jobs."

# ── 8. Grant Managed Identities permission to pull from ACR ──────────────────
echo ""
echo "=== 7. Grant ACR pull permission to Managed Identities ==="

ACR_ID=$(az acr show \
    --name "$ACR_NAME" \
    --resource-group "$RG" \
    --query id \
    --output tsv)

az role assignment create \
    --assignee "$DAILY_PRINCIPAL" \
    --role "AcrPull" \
    --scope "$ACR_ID" \
    --output none

az role assignment create \
    --assignee "$WEEKLY_PRINCIPAL" \
    --role "AcrPull" \
    --scope "$ACR_ID" \
    --output none

echo "AcrPull granted to both jobs."

# ── Done ──────────────────────────────────────────────────────────────────────
echo ""
echo "=== Provisioning complete ==="
echo ""
echo "Daily job  : worklog-daily  (Mon–Fri 23:55 UTC) → python agent_harness.py"
echo "Weekly job : worklog-weekly (Sundays 22:00 UTC)  → python weekly_report.py"
echo ""
echo "Next steps:"
echo "  1. Verify Key Vault '$KV_NAME' contains all required secrets (see README § Azure infrastructure setup)"
echo "  2. Manually trigger a test run:"
echo "     az containerapp job start --name worklog-daily --resource-group $RG"
echo "  3. Check logs:"
echo "     az containerapp job execution list --name worklog-daily --resource-group $RG --output table"