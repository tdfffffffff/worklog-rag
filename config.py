"""Load all secrets from Azure Key Vault at runtime. No credentials in code.

Credential resolution order (DefaultAzureCredential):
  1. Inside Azure (Container Apps Job) → Managed Identity (automatic, no config)
  2. Local dev                         → Azure CLI login (az login)
"""
import os
from azure.identity import DefaultAzureCredential
from azure.keyvault.secrets import SecretClient

# Set AZURE_KEYVAULT_URL as an environment variable or replace with your Key Vault URL
_KV_URL = os.environ.get("AZURE_KEYVAULT_URL", "https://<your-keyvault-name>.vault.azure.net/")
_client = SecretClient(vault_url=_KV_URL, credential=DefaultAzureCredential())


def get_secret(name: str) -> str:
    return _client.get_secret(name).value


# Secrets must exist in your Key Vault with these exact names
AZURE_OAI_ENDPOINT    = get_secret("AZURE-OAI-ENDPOINT")
AZURE_OAI_KEY         = get_secret("AZURE-OAI-KEY")
AZURE_SEARCH_ENDPOINT = get_secret("AZURE-SEARCH-ENDPOINT")
AZURE_SEARCH_KEY      = get_secret("AZURE-SEARCH-KEY")
COSMOS_ENDPOINT       = get_secret("AZURE-COSMOS-ENDPOINT")
COSMOS_KEY            = get_secret("AZURE-COSMOS-KEY")
SQL_CONN              = get_secret("AZURE-SQL-CONN")
