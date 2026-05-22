from pydantic import BaseModel, Field
from typing import Literal


class RCAReport(BaseModel):
    incident_id: str = Field(description="The incident ID from the alert")
    target_service: str = Field(description="The primary affected service")
    confidence_level: Literal["HIGH", "MEDIUM", "LOW"] = Field(
        description="Confidence in the root cause assessment: HIGH if metrics+logs+traces all agree, MEDIUM if two of three agree, LOW if only one source has clear signal"
    )
    executive_summary: str = Field(
        description="2-3 sentence summary of what happened and why, for a non-technical audience"
    )
    root_cause: str = Field(
        description="Technical root cause — specific component, failure mode, and evidence"
    )
    telemetry_timeline: list[str] = Field(
        description="Ordered list of key events with timestamps, from first signal to full impact"
    )
    remediation_steps: list[str] = Field(
        description="Ordered list of concrete actions to resolve the incident right now"
    )
    runbook_references: list[str] = Field(
        description="Runbook IDs cited (e.g. RUN-REDIS-OOM, RUN-DB-POOL-EXHAUSTED)"
    )
    prevention_recommendations: list[str] = Field(
        description="3-5 changes to prevent recurrence"
    )
