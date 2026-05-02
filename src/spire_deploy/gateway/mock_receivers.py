from __future__ import annotations

from fastapi import FastAPI, Header

from ..domain.models import DeploymentOutcomesBatch, LessonsLearnedBatch

mock_app = FastAPI(title="Mock System 1/2 Receivers")


@mock_app.post("/system1/v1/lessons-learned")
def receive_lessons(payload: LessonsLearnedBatch, idempotency_key: str = Header(alias="Idempotency-Key")):
    return {"status": "accepted", "idempotencyKey": idempotency_key, "count": len(payload.lessons)}


@mock_app.post("/system2/v1/deployment-outcomes")
def receive_outcomes(payload: DeploymentOutcomesBatch, idempotency_key: str = Header(alias="Idempotency-Key")):
    return {"status": "accepted", "idempotencyKey": idempotency_key, "count": len(payload.outcomes)}
