from __future__ import annotations

from typing import Annotated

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
    MissionAssignmentRequest,
    ROEStatus,
)
from ..domain.repository import SyntheticRepository
from ..config import load_settings
from ..infra import InfrastructureCheck, infrastructure_health
from .auth import require_service_auth

app = FastAPI(title="System 3 Operations Gateway", version="0.1.0")
repository = SyntheticRepository()
planning_orchestrator = PlanningOrchestrator(repository)
planning_run_store = build_planning_run_store(load_settings())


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
