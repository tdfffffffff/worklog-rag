"""Embed and index daily summaries; hybrid-search retrieval via Azure Cognitive Search."""
import logging

import config
from azure.core.credentials import AzureKeyCredential
from azure.search.documents import SearchClient
from azure.search.documents.indexes import SearchIndexClient
from azure.search.documents.indexes.models import (
    HnswAlgorithmConfiguration,
    SearchField,
    SearchFieldDataType,
    SearchIndex,
    SearchableField,
    SimpleField,
    VectorSearch,
    VectorSearchProfile,
)
from azure.search.documents.models import VectorizedQuery
from openai import AzureOpenAI

logger = logging.getLogger("rag_pipeline")

INDEX_NAME = "intern-summaries"

_oai = AzureOpenAI(
    api_key=config.AZURE_OAI_KEY,
    api_version="2024-02-01",
    azure_endpoint=config.AZURE_OAI_ENDPOINT,
)
_cred = AzureKeyCredential(config.AZURE_SEARCH_KEY)


def _embed(text: str) -> list[float]:
    """Embed text using text-embedding-ada-002 (1536 dims, matches index schema)."""
    try:
        resp = _oai.embeddings.create(input=text, model="text-embedding-ada-002")
        return resp.data[0].embedding
    except Exception as exc:
        logger.error("[rag_pipeline] Embedding failed: %s", exc)
        raise


def ensure_index() -> None:
    """Create the search index if it does not already exist."""
    idx_client = SearchIndexClient(config.AZURE_SEARCH_ENDPOINT, _cred)
    fields = [
        SimpleField(name="id",      type=SearchFieldDataType.String, key=True),
        SimpleField(name="date",    type=SearchFieldDataType.String, filterable=True, sortable=True),
        SimpleField(name="week_id", type=SearchFieldDataType.String, filterable=True),
        SearchableField(name="summary", type=SearchFieldDataType.String),
        SearchField(
            name="embedding",
            type=SearchFieldDataType.Collection(SearchFieldDataType.Single),
            searchable=True,
            vector_search_dimensions=1536,
            vector_search_profile_name="hnsw-profile",
        ),
    ]
    vector_search = VectorSearch(
        algorithms=[HnswAlgorithmConfiguration(name="hnsw-algo")],
        profiles=[VectorSearchProfile(name="hnsw-profile", algorithm_configuration_name="hnsw-algo")],
    )
    idx = SearchIndex(name=INDEX_NAME, fields=fields, vector_search=vector_search)
    idx_client.create_or_update_index(idx)
    print(f"[rag_pipeline] Index '{INDEX_NAME}' ready.")


def index_summary(date: str, week_id: str, summary: str) -> None:
    """
    Embed and upsert a daily summary into the search index.

    Uses `date` (YYYY-MM-DD) as the document ID so that re-running the
    daily pipeline on the same date overwrites the existing document
    rather than creating a duplicate entry.

    merge_or_upload_documents is used instead of upload_documents so that
    partial field updates (e.g. re-summarising without re-embedding) are
    safe — fields not present in the document are left unchanged.
    """
    client = SearchClient(config.AZURE_SEARCH_ENDPOINT, INDEX_NAME, _cred)
    doc = {
        "id":        date,          # deterministic — re-runs update, never duplicate
        "date":      date,
        "week_id":   week_id,
        "summary":   summary,
        "embedding": _embed(summary),
    }
    try:
        result = client.merge_or_upload_documents([doc])
        logger.info("[rag_pipeline] Indexed summary for %s (succeeded=%s)", date, result[0].succeeded)
    except Exception as exc:
        logger.error("[rag_pipeline] Failed to index summary for %s: %s", date, exc)
        raise


def retrieve(query: str, week_id: str | None = None, top: int = 5) -> list[dict]:
    """
    Hybrid search: BM25 full-text + HNSW vector similarity in a single call.

    Passing both search_text and vector_queries to the Azure AI Search client
    triggers hybrid mode — results are ranked by Reciprocal Rank Fusion (RRF)
    across both signals. Optionally filtered to a specific week_id.
    """
    client = SearchClient(config.AZURE_SEARCH_ENDPOINT, INDEX_NAME, _cred)
    vec_query   = VectorizedQuery(vector=_embed(query), k_nearest_neighbors=top, fields="embedding")
    filter_expr = f"week_id eq '{week_id}'" if week_id else None
    try:
        results = client.search(
            search_text=query,          # BM25 full-text pass
            vector_queries=[vec_query], # HNSW vector pass — combined via RRF
            filter=filter_expr,
            top=top,
        )
        hits = [{"date": r["date"], "summary": r["summary"]} for r in results]
        logger.info("[rag_pipeline] retrieve: %d hits for query '%s'", len(hits), query[:60])
        return hits
    except Exception as exc:
        logger.error("[rag_pipeline] retrieve failed: %s", exc)
        return []