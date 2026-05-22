from pydantic import BaseModel
from typing import Optional


class AlertLabels(BaseModel):
    alertname: Optional[str] = None
    env: Optional[str] = None
    region: Optional[str] = None
    service: Optional[str] = None
    team: Optional[str] = None
    severity: Optional[str] = None


class AlertAnnotations(BaseModel):
    summary: Optional[str] = None
    description: Optional[str] = None
    runbook_url: Optional[str] = None


class InvestigationWindow(BaseModel):
    start: str
    end: str


class AlertPayload(BaseModel):
    incident_id: str
    alert_name: str
    severity: str
    status: str
    service: str
    triggered_at: str
    description: str
    generator_url: Optional[str] = None
    labels: AlertLabels = AlertLabels()
    annotations: AlertAnnotations = AlertAnnotations()
    investigation_window: InvestigationWindow


class IncidentResponse(BaseModel):
    incident_id: str
    status: str
    iteration_count: int
    rca_report: dict
