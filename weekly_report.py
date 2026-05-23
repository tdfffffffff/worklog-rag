"""Aggregate Mon–Fri (or any custom range) and generate a weekly report via GPT-4.1."""
import datetime
import sys

import config
import cosmos_store
import rag_pipeline
import sql_mcp
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import AzureChatOpenAI

_llm = AzureChatOpenAI(
    azure_endpoint=config.AZURE_OAI_ENDPOINT,
    api_key=config.AZURE_OAI_KEY,
    api_version="2024-02-01",
    azure_deployment="gpt-4.1",
    temperature=0.3,
)

_SYSTEM_PROMPT = (
    "You are a professional intern activity reporter. "
    "Generate a structured weekly report with the following sections:\n"
    "1. Executive Summary\n"
    "2. Daily Highlights\n"
    "3. Key Accomplishments\n"
    "4. Challenges & Blockers\n"
    "5. Tools & Technologies Used\n"
    "6. Next Steps\n"
    "Be concise, professional, and data-driven."
)


def _week_id(date: datetime.date) -> str:
    return date.strftime("%Y-W%W")


def generate_report(start_date: datetime.date, end_date: datetime.date) -> str:
    week_id = _week_id(start_date)

    summaries = cosmos_store.get_week_summaries(week_id)
    context   = rag_pipeline.retrieve(
        query="key accomplishments challenges tools used this week",
        week_id=week_id,
        top=10,
    )
    try:
        activities = sql_mcp.get_activities(start_date.isoformat(), end_date.isoformat())
    except Exception:
        activities = []

    daily_block = "\n\n".join(
        f"**{s['date']}**\n{s['summary']}" for s in summaries
    ) or "(no summaries found)"

    rag_block = "\n".join(
        f"- {c['date']}: {c['summary'][:200]}" for c in context
    ) or "(no RAG context)"

    sql_block = "\n".join(
        f"- {a['date']} [{a['type']}] {a['description']} ({a['duration_min']} min)"
        for a in activities
    ) or "(no structured activities logged)"

    messages = [
        SystemMessage(content=_SYSTEM_PROMPT),
        HumanMessage(content=(
            f"Report period: {start_date} to {end_date}\n\n"
            f"=== DAILY SUMMARIES ===\n{daily_block}\n\n"
            f"=== RAG CONTEXT ===\n{rag_block}\n\n"
            f"=== STRUCTURED ACTIVITIES (SQL) ===\n{sql_block}"
        )),
    ]
    return _llm.invoke(messages).content


def run_weekly() -> str:
    today  = datetime.date.today()
    monday = today - datetime.timedelta(days=today.weekday())
    report = generate_report(monday, today)
    print("=== WEEKLY REPORT ===")
    print(report)
    return report


def run_custom(start_iso: str, end_iso: str) -> str:
    start  = datetime.date.fromisoformat(start_iso)
    end    = datetime.date.fromisoformat(end_iso)
    report = generate_report(start, end)
    print(f"=== REPORT: {start_iso} → {end_iso} ===")
    print(report)
    return report


if __name__ == "__main__":
    if len(sys.argv) == 3:
        run_custom(sys.argv[1], sys.argv[2])
    else:
        run_weekly()
