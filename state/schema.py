from typing import TypedDict, Optional

class IncidentState(TypedDict):
    # ── Input ──────────────────────────────────────────────────────
    alert: dict                        # The raw alert payload from alert.json

    # ── Agent findings (populated progressively) ───────────────────
    metrics_findings: Optional[dict]   # Output of MetricsAnalyzer
    log_findings: Optional[dict]       # Output of LogTraceSleuth (logs)
    trace_findings: Optional[dict]     # Output of LogTraceSleuth (traces)
    rca_report: Optional[dict]         # Output of RCACommander — the final report

    # ── Graph control ──────────────────────────────────────────────
    iteration_count: int               # How many MetricsAnalyzer→LogTraceSleuth loops have run
    needs_deeper_metrics: bool         # Signal from LogTraceSleuth to trigger a loop-back
    status: str                        # "investigating" | "complete" | "failed"