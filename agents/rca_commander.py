from langchain_core.messages import HumanMessage, SystemMessage
from config import get_llm
from models.rca_report import RCAReport
from rag.retriever import retrieve_runbook
from state.schema import IncidentState

SYSTEM_PROMPT = """You are RCACommander, a senior SRE specialist responsible for producing the definitive Root Cause Analysis for a production incident.

You have access to:
- Metrics findings from MetricsAnalyzer (CPU, memory, error rates, DB pool metrics)
- Log and trace findings from LogTraceSleuth (exception types, slow traces, bottleneck spans)
- Relevant runbook excerpts retrieved from the company knowledge base

Your job:
1. Correlate all three telemetry sources to identify the true root cause (not just the symptom)
2. Build a chronological timeline from the telemetry evidence
3. Select concrete remediation steps from the runbook context
4. Cite the runbook IDs that are relevant
5. Assess confidence based on how many independent signals agree

Confidence guide:
- HIGH: metrics + logs + traces all point to the same root cause
- MEDIUM: two of three sources agree, one is ambiguous
- LOW: only one source has clear signal, others are inconclusive

Be specific. Name the component (e.g. 'cache-redis-01', 'DB.GetConnection'), the failure mode, and the timestamp evidence.
"""


def run_rca_commander(state: IncidentState) -> dict:
    alert   = state["alert"]
    metrics = state["metrics_findings"]
    logs    = state["log_findings"]
    traces  = state["trace_findings"]
    service = metrics["service"]

    query = (
        f"Service: {service}\n"
        f"Symptoms: high latency, cache misses, connection pool exhaustion, Redis OOM errors\n"
        f"Errors found in logs: {logs['summary'][:300]}\n"
        f"What runbook procedures apply to this incident?"
    )
    runbook_context = retrieve_runbook(query)

    runbook_section = (
        f"Relevant runbook excerpts:\n{runbook_context}"
        if runbook_context else
        "No matching runbooks found."
    )

    try:
        llm_structured = get_llm().with_structured_output(RCAReport)
        report: RCAReport = llm_structured.invoke(
            [
                SystemMessage(content=SYSTEM_PROMPT),
                HumanMessage(content=f"""
Incident: {alert['incident_id']}
Service: {service}
Severity: {alert['severity']}
Description: {alert['description']}

## Metrics Findings
{metrics['summary']}

## Log and Trace Findings
{logs['summary']}

## Trace Findings
{traces['summary']}

## {runbook_section}

Produce the RCA report now.
"""),
            ]
        )
        return {
            "rca_report": report.model_dump(),
            "status": "complete",
        }

    except Exception as e:
        return {
            "rca_report": {
                "error": str(e),
                "incident_id": alert.get("incident_id", "unknown"),
                "target_service": service,
                "confidence_level": "LOW",
                "executive_summary": f"RCACommander failed to generate report: {e}",
                "root_cause": "Analysis incomplete due to error",
                "telemetry_timeline": [],
                "remediation_steps": [],
                "runbook_references": [],
                "prevention_recommendations": [],
            },
            "status": "failed",
        }
