"""Read and write daily summaries to Azure Cosmos DB (NoSQL API)."""
import datetime
import config
from azure.cosmos import CosmosClient

_client = CosmosClient(config.COSMOS_ENDPOINT, config.COSMOS_KEY)
_db     = _client.get_database_client("InternLogs")
_ctr    = _db.get_container_client("DailySummaries")


def save_summary(date: str, week_id: str, summary: str, raw_logs: dict) -> None:
    _ctr.upsert_item({
        "id":         date,
        "week_id":    week_id,
        "date":       date,
        "summary":    summary,
        "raw_logs":   raw_logs,
        "created_at": datetime.datetime.utcnow().isoformat(),
    })
    print(f"[cosmos_store] Saved summary for {date}.")


def get_week_summaries(week_id: str) -> list[dict]:
    items = list(_ctr.query_items(
        query="SELECT * FROM c WHERE c.week_id = @wid ORDER BY c.date",
        parameters=[{"name": "@wid", "value": week_id}],
        enable_cross_partition_query=True,
    ))
    return items


def get_summary(date: str, week_id: str) -> dict | None:
    try:
        return _ctr.read_item(item=date, partition_key=week_id)
    except Exception:
        return None
