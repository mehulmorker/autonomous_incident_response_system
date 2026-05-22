import json
from pathlib import Path
from langgraph.graph import StateGraph, START, END
from langgraph.graph.state import CompiledStateGraph
from state.schema import IncidentState


from agents.metrics_analyzer import run_metrics_analyzer  # Phase 5
from agents.log_trace_sleuth import run_log_trace_sleuth  # Phase 6
from agents.rca_commander import run_rca_commander         # Phase 8


def route_after_log_sleuth(state: IncidentState) -> str:
    """
    Decide what happens after LogTraceSleuth runs.
    Returns 'loop_back' to re-run MetricsAnalyzer, or 'proceed' to go to RCACommander.
    """
    if state["needs_deeper_metrics"] and state["iteration_count"] < 3:
        return "loop_back"
    return "proceed"


def build_graph() -> CompiledStateGraph:
    builder = StateGraph(IncidentState)

    builder.add_node("metrics_analyzer", run_metrics_analyzer)
    builder.add_node("log_trace_sleuth", run_log_trace_sleuth)
    builder.add_node("rca_commander", run_rca_commander)

    builder.add_edge(START, "metrics_analyzer")
    builder.add_edge("metrics_analyzer", "log_trace_sleuth")
    builder.add_conditional_edges(
        "log_trace_sleuth",
        route_after_log_sleuth,
        {"loop_back": "metrics_analyzer", "proceed": "rca_commander"},
    )
    builder.add_edge("rca_commander", END)

    return builder.compile()


graph = build_graph()


if __name__ == "__main__":
    _ALERT_FILE = Path(__file__).parent.parent / "data" / "mock_telemetry" / "alert.json"
    alert = json.loads(_ALERT_FILE.read_text())

    initial_state: IncidentState = {
        "alert": alert,
        "metrics_findings": None,
        "log_findings": None,
        "trace_findings": None,
        "rca_report": None,
        "iteration_count": 0,
        "needs_deeper_metrics": False,
        "status": "investigating",
    }

    result = graph.invoke(initial_state)
    print("\nFinal state:")
    print(json.dumps({k: v for k, v in result.items() if k != "alert"}, indent=2))
