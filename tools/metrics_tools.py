import json
from langchain_core.tools import tool
from pathlib import Path
from datetime import datetime, timezone

DATA_PATH = Path(__file__).parent.parent / "data" / "mock_telemetry" / "metrics.json"


def _load_metrics() -> dict:
    return json.loads(DATA_PATH.read_text())


def _parse_ts(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


@tool
def get_metric_anomalies(
    service: str, time_window_start: str, time_window_end: str
) -> dict:
    """
    Fetch and summarise metric anomalies for a service within a time window.

    Args:
        service: The service name to query (e.g. 'order-processing-service')
        time_window_start: ISO-8601 start timestamp (e.g. '2024-01-15T13:55:00Z')
        time_window_end: ISO-8601 end timestamp (e.g. '2024-01-15T14:10:00Z')

    Returns:
        A dict summarising anomalies found, with peak values and spike timestamps.
    """

    start_date = _parse_ts(time_window_start)
    end_date = _parse_ts(time_window_end)

    all_metrics = _load_metrics()["metrics"]

    service_specific_metrics = list(
        filter(lambda metric: metric["service"] == service, all_metrics)
    )

    anomalies = []

    for metric in service_specific_metrics:
        # 1. Filter samples to the requested time window
        in_window = [
            s
            for s in metric["samples"]
            if start_date <= _parse_ts(s["timestamp"]) <= end_date
        ]

        if not in_window:
            continue

        # 2. Compute peak and deviation from baseline
        peak_sample = max(in_window, key=lambda s: s["value"])
        peak_value = peak_sample["value"]
        peak_timestamp = peak_sample["timestamp"]
        baseline = metric["normal_baseline"]
        pct_deviation = (
            round((peak_value - baseline) / baseline * 100, 1) if baseline else 0
        )
        breached_threshold = peak_value > metric["alert_threshold"]

        # 3. Find when the anomaly started (first sample > 1.5× baseline)
        threshold_1_5x = baseline * 1.5
        anomaly_samples = [s for s in in_window if s["value"] > threshold_1_5x]
        anomaly_start = anomaly_samples[0]["timestamp"] if anomaly_samples else None

        # 4. Downward drop detection (e.g. cache hit rate collapsing to 0%)
        min_sample = min(in_window, key=lambda s: s["value"])
        min_deviation = round((min_sample["value"] - baseline) / baseline * 100, 1) if baseline else 0
        is_drop_anomaly = min_deviation < -20

        # Use the drop as the anomaly if the drop is worse than the spike
        if is_drop_anomaly and abs(min_deviation) > abs(pct_deviation):
            peak_value = min_sample["value"]
            peak_timestamp = min_sample["timestamp"]
            pct_deviation = min_deviation
            breached_threshold = breached_threshold or is_drop_anomaly
            drop_samples = [s for s in in_window if s["value"] < baseline * 0.5]
            anomaly_start = drop_samples[0]["timestamp"] if drop_samples else anomaly_start

        # 5. Only include metrics with meaningful deviation (> 20% in either direction)
        if abs(pct_deviation) > 20 or breached_threshold:
            anomalies.append(
                {
                    "name": metric["metric_name"],
                    "description": metric["description"],
                    "unit": metric["unit"],
                    "baseline": baseline,
                    "peak_value": peak_value,
                    "peak_timestamp": peak_timestamp,
                    "pct_deviation": pct_deviation,
                    "breached_threshold": breached_threshold,
                    "anomaly_start": anomaly_start,
                }
            )

    return {
        "service": service,
        "window": {"start": time_window_start, "end": time_window_end},
        "anomalies_found": len(anomalies),
        "metrics": anomalies,
    }


if __name__ == "__main__":
    result = get_metric_anomalies.invoke(
        {
            "service": "order-processing-service",
            "time_window_start": "2024-01-15T13:55:00Z",
            "time_window_end": "2024-01-15T14:10:00Z",
        }
    )
    print(json.dumps(result, indent=2))


"""
return result:

{
  "service": "order-processing-service",
  "window": {
    "start": "2024-01-15T13:55:00Z",
    "end": "2024-01-15T14:10:00Z"
  },
  "anomalies_found": 3,
  "metrics": [
    {
      "name": "app_http_error_rate_percent",
      "description": "Percentage of HTTP requests returning 5xx status codes over a 1-minute rolling window.",
      "unit": "percent",
      "baseline": 0.5,
      "peak_value": 81.3,
      "peak_timestamp": "2024-01-15T14:04:00Z",
      "pct_deviation": 16160.0,
      "breached_threshold": true,
      "anomaly_start": "2024-01-15T13:58:30Z"
    },
    {
      "name": "app_db_connection_pool_active",
      "description": "Number of currently active database connections. Pool maximum is 100.",
      "unit": "connections",
      "baseline": 12,
      "peak_value": 100,
      "peak_timestamp": "2024-01-15T14:03:00Z",
      "pct_deviation": 733.3,
      "breached_threshold": true,
      "anomaly_start": "2024-01-15T13:59:00Z"
    },
    {
      "name": "app_db_connection_wait_ms",
      "description": "Average time in milliseconds a request waits to acquire a database connection from the pool.",
      "unit": "milliseconds",
      "baseline": 2,
      "peak_value": 8523.7,
      "peak_timestamp": "2024-01-15T14:04:00Z",
      "pct_deviation": 426085.0,
      "breached_threshold": true,
      "anomaly_start": "2024-01-15T13:58:30Z"
    }
  ]
}

"""