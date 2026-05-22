import json
from pathlib import Path
from langchain_core.tools import tool

_TRACES_FILE = Path(__file__).parent.parent / "data" / "mock_telemetry" / "traces.json"


def _load_traces() -> list:
    return json.loads(_TRACES_FILE.read_text())["traces"]


@tool
def get_slow_traces(service: str, threshold_ms: int) -> dict:
    """
    Find distributed traces involving a service that exceeded a duration threshold.
    Identifies the bottleneck span and builds a human-readable call path.

    Args:
        service: The service name to query (e.g. 'order-processing-service')
        threshold_ms: Minimum total trace duration in milliseconds to consider slow (e.g. 1000)

    Returns:
        A dict with slow traces, bottleneck spans, error spans, and call paths.
    """
    all_traces = _load_traces()

    slow_traces = []

    for trace in all_traces:
        involves_service = any(s["service"] == service for s in trace["spans"])
        is_slow = trace["total_duration_ms"] >= threshold_ms

        if not (involves_service and is_slow):
            continue

        spans = trace["spans"]

        # Bottleneck: prefer the slowest errored span; fall back to slowest overall
        error_spans = [s for s in spans if s["status"] != "OK"]
        bottleneck = (
            max(error_spans, key=lambda s: s["duration_ms"])
            if error_spans
            else max(spans, key=lambda s: s["duration_ms"])
        )

        # Extract error message from tags if present
        bottleneck_error_msg = (
            bottleneck.get("tags", {}).get("error.message")
            or bottleneck.get("tags", {}).get("error.type")
            or None
        )

        # Build call path — sort spans by start_time, join into readable string
        sorted_spans = sorted(spans, key=lambda s: s["start_time"])
        path_parts = []
        for span in sorted_spans:
            status_str = f" {span['status']}" if span["status"] != "OK" else ""
            path_parts.append(
                f"{span['service']} [{span['operation_name']}{status_str} {span['duration_ms']}ms]"
            )
        call_path = " → ".join(path_parts)

        # Summarise all error/timeout spans for the agent
        error_span_summaries = [
            {
                "operation_name": s["operation_name"],
                "service": s["service"],
                "duration_ms": s["duration_ms"],
                "status": s["status"],
                "error_type": s.get("tags", {}).get("error.type"),
                "error_message": s.get("tags", {}).get("error.message"),
            }
            for s in spans
            if s["status"] != "OK"
        ]

        slow_traces.append({
            "trace_id": trace["trace_id"],
            "total_duration_ms": trace["total_duration_ms"],
            "status": trace["status"],
            "started_at": trace["started_at"],
            "bottleneck_span": {
                "operation_name": bottleneck["operation_name"],
                "service": bottleneck["service"],
                "duration_ms": bottleneck["duration_ms"],
                "status": bottleneck["status"],
                "error_message": bottleneck_error_msg,
            },
            "call_path": call_path,
            "error_spans": error_span_summaries,
        })

    return {
        "service": service,
        "threshold_ms": threshold_ms,
        "slow_traces_found": len(slow_traces),
        "traces": slow_traces,
    }


if __name__ == "__main__":
    result = get_slow_traces.invoke({
        "service": "order-processing-service",
        "threshold_ms": 1000,
    })
    print(json.dumps(result, indent=2))
