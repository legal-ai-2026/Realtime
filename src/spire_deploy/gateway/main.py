from __future__ import annotations

from typing import Annotated
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Query

from ..agents import (
    COAApprovalEvent,
    COAProposalResponse,
    MissionNotFoundError,
    PlanningOrchestrator,
    PlanningUpdateEvent,
    build_planning_run_store,
)
from ..domain.models import (
    COAApprovalDecision,
    COAApprovalRequest,
    COAApprovalResponse,
    COAProposeRequest,
    COAState,
    EvidenceIngestResponse,
    FieldEvidenceInput,
    LessonCaptureRequest,
    LessonCaptureResponse,
    MissionAssignmentRequest,
    MissionStateEstimate,
    ROEStatus,
    ScenarioInjectApprovalRequest,
    ScenarioInjectApprovalResponse,
    ScenarioInjectState,
)
from ..domain.repository import SyntheticRepository
from ..config import load_settings
from ..infra import InfrastructureCheck, infrastructure_health
from ..logic import MissionStateMemoryStore, capture_lesson, process_field_evidence
from .auth import require_service_auth

app = FastAPI(title="System 3 Operations Gateway", version="0.1.0")
repository = SyntheticRepository()
planning_orchestrator = PlanningOrchestrator(repository)
planning_run_store = build_planning_run_store(load_settings())
mission_state_store = MissionStateMemoryStore()


@app.get("/v1/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok", "service": "system3-gateway"}


@app.get("/v1/healthz/infrastructure", response_model=list[InfrastructureCheck], dependencies=[Depends(require_service_auth)])
def infrastructure_healthz() -> list[InfrastructureCheck]:
    return infrastructure_health(load_settings())


@app.get("/v1/mission-context/{mission_id}", dependencies=[Depends(require_service_auth)])
def mission_context(mission_id: str):
    context = repository.mission_context(mission_id)
    if context is None:
        raise HTTPException(status_code=404, detail="mission not found")
    return context


@app.post("/v1/mission/assignment", dependencies=[Depends(require_service_auth)])
def assign_mission(request: MissionAssignmentRequest):
    try:
        mission = repository.assign_soldiers(request.mission_id, request.soldier_ids)
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if mission is None:
        raise HTTPException(status_code=404, detail="mission not found")
    return {"status": "assigned", "mission": mission}


@app.post("/v1/evidence/ingest", response_model=EvidenceIngestResponse, dependencies=[Depends(require_service_auth)])
def ingest_field_evidence(request: FieldEvidenceInput) -> EvidenceIngestResponse:
    context = repository.mission_context(request.mission_id)
    if context is None:
        raise HTTPException(status_code=404, detail="mission not found")
    response = mission_state_store.save_ingest(process_field_evidence(request, context))
    planning_run_store.append_update_event(
        PlanningUpdateEvent(
            actor_id=request.reported_by,
            object_type="MissionStateEstimate",
            object_id=response.state_estimate.state_estimate_id,
            operation="StateUpdated",
            source_refs=response.state_estimate.source_refs,
            reason="Field evidence ingested and mission/training state updated.",
            payload={
                "evidenceId": response.evidence_id,
                "missionId": response.mission_id,
                "observations": len(response.observations),
                "recommendations": len(response.recommendations),
            },
        )
    )
    return response


@app.get(
    "/v1/mission-state/{mission_id}",
    response_model=MissionStateEstimate,
    dependencies=[Depends(require_service_auth)],
)
def get_latest_mission_state(mission_id: str) -> MissionStateEstimate:
    state = mission_state_store.latest_state(mission_id)
    if state is None:
        raise HTTPException(status_code=404, detail="mission state not found")
    return state


@app.post("/v1/coa/propose", response_model=COAProposalResponse, dependencies=[Depends(require_service_auth)])
def propose_coas(request: COAProposeRequest) -> COAProposalResponse:
    try:
        state = planning_orchestrator.propose_coas(request)
    except MissionNotFoundError as exc:
        raise HTTPException(status_code=404, detail="mission not found")
    state = planning_run_store.save(state)
    return state.to_response(include_rehearsal_scenarios=request.include_rehearsal_scenarios)


@app.get("/v1/coa/proposals/{run_id}", response_model=COAProposalResponse, dependencies=[Depends(require_service_auth)])
def get_coa_proposal(run_id: str) -> COAProposalResponse:
    state = planning_run_store.get(run_id)
    if state is None:
        raise HTTPException(status_code=404, detail="planning run not found")
    return state.to_response(include_rehearsal_scenarios=True)


@app.get(
    "/v1/coa/proposals/{run_id}/approval-events",
    response_model=list[COAApprovalEvent],
    dependencies=[Depends(require_service_auth)],
)
def get_coa_approval_events(
    run_id: str,
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
) -> list[COAApprovalEvent]:
    if planning_run_store.get(run_id) is None:
        raise HTTPException(status_code=404, detail="planning run not found")
    return planning_run_store.list_approval_events(run_id=run_id, limit=limit)


@app.get(
    "/v1/update-events",
    response_model=list[PlanningUpdateEvent],
    dependencies=[Depends(require_service_auth)],
)
def list_update_events(
    object_type: Annotated[str | None, Query(alias="objectType")] = None,
    object_id: Annotated[str | None, Query(alias="objectId")] = None,
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
) -> list[PlanningUpdateEvent]:
    return planning_run_store.list_update_events(object_type=object_type, object_id=object_id, limit=limit)


@app.post(
    "/v1/scenario-injects/{recommendation_id}/approval",
    response_model=ScenarioInjectApprovalResponse,
    dependencies=[Depends(require_service_auth)],
)
def review_scenario_inject(
    recommendation_id: str,
    request: ScenarioInjectApprovalRequest,
) -> ScenarioInjectApprovalResponse:
    if request.recommendation_id != recommendation_id:
        raise HTTPException(status_code=400, detail="recommendation ID mismatch")
    recommendation = mission_state_store.get_recommendation(recommendation_id)
    if recommendation is None:
        raise HTTPException(status_code=404, detail="scenario inject recommendation not found")
    if request.decision == COAApprovalDecision.APPROVE:
        failed_checks = [check for check in recommendation.evidence_bundle.policy_checks if not check.passed]
        if failed_checks:
            raise HTTPException(status_code=400, detail="scenario inject has failed policy checks")

    new_state = ScenarioInjectState.APPROVED if request.decision == COAApprovalDecision.APPROVE else ScenarioInjectState.REJECTED
    updated = recommendation.model_copy(update={"state": new_state})
    inject_id = f"inject-{uuid4()}" if new_state == ScenarioInjectState.APPROVED else None
    if inject_id is not None:
        mission_state_store.store_approved_inject(inject_id, updated)
    else:
        mission_state_store.store_recommendation(updated)
    planning_run_store.append_update_event(
        PlanningUpdateEvent(
            actor_id=request.reviewed_by,
            object_type="ScenarioInject" if inject_id is not None else "ScenarioInjectRecommendation",
            object_id=inject_id or updated.recommendation_id,
            operation=request.decision.value,
            source_refs=updated.source_refs,
            reason=request.justification,
            payload={
                "recommendationId": updated.recommendation_id,
                "missionId": updated.mission_id,
                "state": updated.state.value,
            },
        )
    )
    return ScenarioInjectApprovalResponse(
        inject_id=inject_id,
        recommendation=updated,
        reviewed_by=request.reviewed_by,
        decision=request.decision,
        justification=request.justification,
    )


@app.post(
    "/v1/coa/proposals/{run_id}/approval",
    response_model=COAApprovalResponse,
    dependencies=[Depends(require_service_auth)],
)
def review_coa(run_id: str, request: COAApprovalRequest) -> COAApprovalResponse:
    state = planning_run_store.get(run_id)
    if state is None:
        raise HTTPException(status_code=404, detail="planning run not found")

    selected = next((coa for coa in state.coas if coa.coa_id == request.coa_id), None)
    if selected is None:
        raise HTTPException(status_code=404, detail="COA not found in planning run")
    if request.decision == COAApprovalDecision.APPROVE and selected.roe_status == ROEStatus.VIOLATION:
        raise HTTPException(status_code=400, detail="ROE violations cannot be approved")

    new_state = COAState.APPROVED if request.decision == COAApprovalDecision.APPROVE else COAState.REJECTED
    reviewed = selected.model_copy(update={"state": new_state})
    updated_coas = [reviewed if coa.coa_id == request.coa_id else coa for coa in state.coas]
    planning_run_store.save(state.model_copy(update={"coas": updated_coas}))
    planning_run_store.append_approval_event(
        COAApprovalEvent(
            run_id=run_id,
            coa_id=reviewed.coa_id,
            reviewed_by=request.reviewed_by,
            decision=request.decision,
            justification=request.justification,
            source_refs=reviewed.source_refs,
            payload={
                "beforeState": selected.state.value,
                "afterState": reviewed.state.value,
                "missionId": reviewed.mission_id,
            },
        )
    )
    planning_run_store.append_update_event(
        PlanningUpdateEvent(
            actor_id=request.reviewed_by,
            object_type="COA",
            object_id=reviewed.coa_id,
            operation=request.decision.value,
            source_refs=reviewed.source_refs,
            reason=request.justification,
            payload={
                "runId": run_id,
                "beforeState": selected.state.value,
                "afterState": reviewed.state.value,
            },
        )
    )

    return COAApprovalResponse(
        run_id=run_id,
        coa=reviewed,
        reviewed_by=request.reviewed_by,
        decision=request.decision,
        justification=request.justification,
    )


@app.post(
    "/v1/lessons-learned/capture",
    response_model=LessonCaptureResponse,
    dependencies=[Depends(require_service_auth)],
)
def capture_lesson_learned(request: LessonCaptureRequest) -> LessonCaptureResponse:
    approved_inject = mission_state_store.get_approved_inject(request.approved_inject_id)
    if approved_inject is None:
        raise HTTPException(status_code=404, detail="approved scenario inject not found")
    if approved_inject.mission_id != request.mission_id:
        raise HTTPException(status_code=400, detail="approved inject does not belong to mission")
    response = mission_state_store.store_lesson(capture_lesson(request, approved_inject))
    planning_run_store.append_update_event(
        PlanningUpdateEvent(
            actor_id=request.recorded_by,
            object_type="LessonLearned",
            object_id=response.lesson.lesson_id,
            operation="RecordLesson",
            source_refs=response.source_refs,
            reason="Captured AAR lesson from approved scenario inject.",
            payload={
                "missionId": request.mission_id,
                "approvedInjectId": request.approved_inject_id,
            },
        )
    )
    return response
