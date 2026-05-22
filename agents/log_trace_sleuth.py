from typing import Annotated, TypedDict
from langchain_core.messages import HumanMessage, SystemMessage, AnyMessage
from langgraph.graph import StateGraph, START, add_messages
from langgraph.prebuilt import ToolNode, tools_condition
from config import get_llm
from tools.log_tools import get_error_logs
from tools.trace_tools import get_slow_traces
from state.schema import IncidentState

TOOLS = [get_error_logs, get_slow_traces]

SYSTEM_PROMPT = """You are LogTraceSleuth, a specialist in diagnosing production incidents from application logs and distributed traces.

Your job:
1. Use get_error_logs to fetch error logs for the affected service within the investigation window.
2. Use get_slow_traces to fetch slow/errored distributed traces for the same service (use threshold_ms=1000).
3. Correlate the two: do the errored trace IDs match the log entries? Which span is the bottleneck?
4. Look for cross-service errors in the log results — these often reveal the true root cause.
5. Decide whether MetricsAnalyzer needs to re-run for a different service or time window.

Structure your response as:
## Log Analysis
[findings from get_error_logs]

## Trace Analysis
[findings from get_slow_traces]

## Correlation
[how logs and traces connect — shared trace IDs, bottleneck span, timeline]

## Root Cause Hypothesis
[your best assessment of what caused the incident based on all evidence]

End your response with EXACTLY one of these two lines (nothing after it):
DEEPER_METRICS_NEEDED: YES
DEEPER_METRICS_NEEDED: NO

Use YES only if you found strong evidence of a problem in a service or metric dimension
not yet covered by the existing metrics analysis.
"""


class _AgentMessages(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]


def _build_agent():
    llm_with_tools = get_llm().bind_tools(TOOLS)

    def call_llm(state: _AgentMessages) -> dict:
        return {"messages": [llm_with_tools.invoke(state["messages"])]}

    builder = StateGraph(_AgentMessages)
    builder.add_node("llm", call_llm)
    builder.add_node("tools", ToolNode(TOOLS))

    builder.add_edge(START, "llm")
    builder.add_conditional_edges("llm", tools_condition)
    builder.add_edge("tools", "llm")

    return builder.compile()


_agent = _build_agent()


def run_log_trace_sleuth(state: IncidentState) -> dict:
    alert   = state["alert"]
    metrics = state["metrics_findings"]
    window  = metrics["investigation_window"]
    service = metrics["service"]

    try:
        result = _agent.invoke(
            {
                "messages": [
                    SystemMessage(content=SYSTEM_PROMPT),
                    HumanMessage(content=f"""
Incident Alert:
- ID: {alert['incident_id']}
- Service: {service}
- Severity: {alert['severity']}
- Description: {alert['description']}
- Investigation window: {window['start']} to {window['end']}

Metrics findings so far:
{metrics['summary']}

Please investigate the logs and traces for this incident.
"""),
                ]
            },
            config={"recursion_limit": 10},
        )
        final_response = result["messages"][-1].content

    except Exception as e:
        final_response = f"LogTraceSleuth failed: {e}\nDEEPER_METRICS_NEEDED: NO"

    needs_deeper = "DEEPER_METRICS_NEEDED: YES" in final_response
    summary = (
        final_response
        .replace("DEEPER_METRICS_NEEDED: YES", "")
        .replace("DEEPER_METRICS_NEEDED: NO", "")
        .strip()
    )

    return {
        "log_findings": {
            "summary": summary,
            "service": service,
            "investigation_window": window,
        },
        "trace_findings": {
            "summary": summary,
            "service": service,
            "threshold_ms": 1000,
        },
        "needs_deeper_metrics": needs_deeper,
    }
