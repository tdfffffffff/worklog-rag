"""LangGraph agent: collect logs → summarize (gpt-4.1-mini) → store → retrieve."""
import datetime
from typing import TypedDict

import config
import cosmos_store
import log_collector
import rag_pipeline
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import AzureChatOpenAI
from langgraph.graph import END, StateGraph

_llm = AzureChatOpenAI(
    azure_endpoint=config.AZURE_OAI_ENDPOINT,
    api_key=config.AZURE_OAI_KEY,
    api_version="2024-02-01",
    azure_deployment="gpt-4.1-mini",
    temperature=0.2,
)

_SYSTEM_PROMPT = (
    "You are an intern activity summarizer. "
    "Given raw logs from the terminal, VS Code, and Claude Code, "
    "produce a concise, professional daily summary (≤300 words) "
    "with exactly these four sections:\n"
    "- Key tasks completed\n"
    "- Tools used\n"
    "- Problems encountered\n"
    "- Blockers (if any)\n"
    "Always include 'Problems encountered' even if minor. "
    "Only describe activity that appears in the logs provided."
)


class AgentState(TypedDict):
    date:     str
    week_id:  str
    raw_logs: dict
    summary:  str
    context:  list[dict]


# ── nodes ──────────────────────────────────────────────────────────────────

def collect_node(state: AgentState) -> AgentState:
    state["raw_logs"] = log_collector.collect_today()
    return state


def summarize_node(state: AgentState) -> AgentState:
    logs_text = "\n\n".join(
        f"=== {src.upper()} ===\n{content}"
        for src, content in state["raw_logs"].items()
        if content
    )
    messages = [
        SystemMessage(content=_SYSTEM_PROMPT),
        HumanMessage(content=f"Date: {state['date']}\n\nLogs:\n{logs_text[:12000]}"),
    ]
    state["summary"] = _llm.invoke(messages).content
    return state


def store_node(state: AgentState) -> AgentState:
    cosmos_store.save_summary(
        state["date"], state["week_id"], state["summary"], state["raw_logs"]
    )
    rag_pipeline.index_summary(state["date"], state["week_id"], state["summary"])
    return state


def retrieve_node(state: AgentState) -> AgentState:
    state["context"] = rag_pipeline.retrieve(
        query=f"activities for week {state['week_id']}",
        week_id=state["week_id"],
    )
    return state


# ── graph ──────────────────────────────────────────────────────────────────

def build_graph():
    g = StateGraph(AgentState)
    g.add_node("collect",   collect_node)
    g.add_node("summarize", summarize_node)
    g.add_node("store",     store_node)
    g.add_node("retrieve",  retrieve_node)
    g.set_entry_point("collect")
    g.add_edge("collect",   "summarize")
    g.add_edge("summarize", "store")
    g.add_edge("store",     "retrieve")
    g.add_edge("retrieve",  END)
    return g.compile()


def run_daily() -> dict:
    today   = datetime.date.today()
    week_id = today.strftime("%Y-W%W")
    result  = build_graph().invoke({"date": today.isoformat(), "week_id": week_id})
    print("\n=== TODAY'S SUMMARY ===")
    print(result["summary"])
    return result


if __name__ == "__main__":
    run_daily()
