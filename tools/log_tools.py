import json
from pathlib import Path
from datetime import datetime
from collections import defaultdict
from langchain_core.tools import tool

_LOGS_FILE = Path(__file__).parent.parent / "data" / "mock_telemetry" / "logs.json"


def _load_logs() -> list:
    return json.loads(_LOGS_FILE.read_text())["logs"]


def _parse_ts(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


@tool
def get_error_logs(service: str, time_window_start: str, time_window_end: str) -> dict:
    """
    Extract and summarise error logs for a service within a time window.
    Groups errors by exception type, counts occurrences, and surfaces stack traces.

    Args:
        service: The service name to query (e.g. 'order-processing-service')
        time_window_start: ISO-8601 start timestamp (e.g. '2024-01-15T14:00:00Z')
        time_window_end: ISO-8601 end timestamp (e.g. '2024-01-15T14:10:00Z')

    Returns:
        A dict with unique exception types, occurrence counts, stack traces,
        and notable error messages without exceptions.
    """
    start_dt = _parse_ts(time_window_start)
    end_dt = _parse_ts(time_window_end)

    all_logs = _load_logs()

    # Filter to the time window (all services — some root causes come from other services)
    in_window = [
        log for log in all_logs
        if start_dt <= _parse_ts(log["timestamp"]) <= end_dt
    ]

    # Separate by target service vs other services
    service_logs = [log for log in in_window if log["service"] == service]
    other_logs = [log for log in in_window if log["service"] != service]

    # Count warnings and errors for the target service
    total_warnings = sum(1 for log in service_logs if log["level"] == "WARN")
    error_and_fatal = [log for log in service_logs if log["level"] in ("ERROR", "FATAL")]

    # Group exceptions by type
    exceptions_by_type: dict[str, list] = defaultdict(list)
    notable_messages = []

    for log in error_and_fatal:
        exc = log.get("exception")
        if exc and exc.get("type"):
            exceptions_by_type[exc["type"]].append(log)
        else:
            # ERROR/FATAL with no exception object — still important context
            notable_messages.append({
                "timestamp": log["timestamp"],
                "level": log["level"],
                "service": log["service"],
                "message": log["message"],
            })

    # Build summary per exception type
    exceptions_summary = []
    for exc_type, entries in exceptions_by_type.items():
        first = entries[0]
        trace_ids = [e["trace_id"] for e in entries if e.get("trace_id")]

        exceptions_summary.append({
            "type": exc_type,
            "message": first["exception"]["message"],
            "occurrences": len(entries),
            "first_seen": first["timestamp"],
            "last_seen": entries[-1]["timestamp"],
            "stack_trace": first["exception"].get("stack_trace") or [],
            "trace_ids": trace_ids,
        })

    # Also surface notable ERROR/FATAL events from other services in the window
    # (e.g. Redis OOM — a different service but the root cause of our incident)
    cross_service_errors = [
        {
            "timestamp": log["timestamp"],
            "level": log["level"],
            "service": log["service"],
            "message": log["message"],
        }
        for log in other_logs
        if log["level"] in ("ERROR", "FATAL")
    ]

    return {
        "service": service,
        "window": {"start": time_window_start, "end": time_window_end},
        "total_errors": len(error_and_fatal),
        "total_warnings": total_warnings,
        "unique_exception_types": len(exceptions_summary),
        "exceptions": exceptions_summary,
        "notable_messages": notable_messages,
        "cross_service_errors": cross_service_errors,
    }


if __name__ == "__main__":
    result = get_error_logs.invoke({
        "service": "order-processing-service",
        "time_window_start": "2024-01-15T14:00:00Z",
        "time_window_end": "2024-01-15T14:10:00Z",
    })
    print(json.dumps(result, indent=2))
