from fastapi import FastAPI, HTTPException
from graph.graph import graph
from state.schema import IncidentState
from api.models import AlertPayload, IncidentResponse

app = FastAPI(
    title="Autonomous Incident Response System",
    description="Autonomous multi-agent RCA pipeline triggered by alert webhooks",
    version="1.0.0",
)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/api/v1/incident", response_model=IncidentResponse)
def trigger_incident(alert: AlertPayload) -> IncidentResponse:
    initial_state: IncidentState = {
        "alert": alert.model_dump(),
        "metrics_findings": None,
        "log_findings": None,
        "trace_findings": None,
        "rca_report": None,
        "iteration_count": 0,
        "needs_deeper_metrics": False,
        "status": "investigating",
    }

    try:
        result = graph.invoke(initial_state)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    return IncidentResponse(
        incident_id=alert.incident_id,
        status=result["status"],
        iteration_count=result["iteration_count"],
        rca_report=result["rca_report"],
    )
