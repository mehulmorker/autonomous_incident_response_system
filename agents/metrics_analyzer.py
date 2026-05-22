from typing import Annotated, TypedDict
from langchain_core.messages import HumanMessage, SystemMessage, AnyMessage
from langgraph.graph import StateGraph, START, add_messages
from langgraph.prebuilt import ToolNode, tools_condition
from config import get_llm
from tools.metrics_tools import get_metric_anomalies
from state.schema import IncidentState

TOOLS = [get_metric_anomalies]

SYSTEM_PROMPT = """You are MetricsAnalyzer, a specialist in diagnosing infrastructure incidents from time-series metrics.

Your job:
1. Use the get_metric_anomalies tool to fetch metric anomalies for the affected service within the alert's investigation window.
2. Analyse the results: identify which metrics are anomalous, when the anomaly started, and how severe the deviation is.
3. Look for cascading patterns — e.g. a cache metric dropping to 0% causing a database metric to spike.
4. Produce a concise structured summary of your findings.

Always call get_metric_anomalies before producing your final answer.
"""


# Internal state — only used within this agent's sub-graph.
# add_messages reducer appends instead of replacing, preserving the full
# conversation history across LLM → tool → LLM turns.
class _AgentMessages(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]


def _build_agent():
    llm_with_tools = get_llm().bind_tools(TOOLS)

    def call_llm(state: _AgentMessages) -> dict:
        # state["messages"] already contains the SystemMessage (added at invoke time).
        # Do NOT prepend it here — that would stack a duplicate SystemMessage on every
        # tool → llm loop iteration, inflating the context window unnecessarily.
        return {"messages": [llm_with_tools.invoke(state["messages"])]}

    builder = StateGraph(_AgentMessages)
    builder.add_node("llm", call_llm)
    builder.add_node("tools", ToolNode(TOOLS))

    builder.add_edge(START, "llm")
    # tools_condition routes to "tools" if the last AIMessage has tool_calls,
    # otherwise routes to END — the ReAct loop expressed as graph edges.
    builder.add_conditional_edges("llm", tools_condition)
    builder.add_edge("tools", "llm")

    return builder.compile()


# Compiled once at module load — not per invocation.
_agent = _build_agent()


def run_metrics_analyzer(state: IncidentState) -> dict:
    alert = state["alert"]

    try:
        result = _agent.invoke(
            {
                # SystemMessage lives here so add_messages stores it once in state.
                # Subsequent call_llm invocations receive it as part of state["messages"]
                # without any prepending — no duplication across tool-call loop iterations.
                "messages": [
                    SystemMessage(content=SYSTEM_PROMPT),
                    HumanMessage(content=f"""
Incident Alert:
- ID: {alert['incident_id']}
- Service: {alert['labels']['service']}
- Severity: {alert['severity']}
- Description: {alert['description']}
- Investigation window: {alert['investigation_window']['start']} to {alert['investigation_window']['end']}

Please investigate the metrics for this incident.
"""),
                ]
            },
            config={"recursion_limit": 10},
        )
        # The last message is always the LLM's final text answer (no tool_calls).
        final_response = result["messages"][-1].content

    except Exception as e:
        final_response = f"MetricsAnalyzer failed: {e}"

    return {
        "metrics_findings": {
            "summary": final_response,
            "service": alert["labels"]["service"],
            "investigation_window": alert["investigation_window"],
        },
        "iteration_count": state["iteration_count"] + 1,
    }
