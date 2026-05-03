from __future__ import annotations

from fastapi import Depends, FastAPI, HTTPException

from ..agents import COAProposalResponse, InMemoryPlanningRunStore, MissionNotFoundError, PlanningOrchestrator
from ..domain.models import COAProposeRequest, MissionAssignmentRequest
from ..domain.repository import SyntheticRepository
from .auth import require_service_auth

app = FastAPI(title="System 3 Operations Gateway", version="0.1.0")
repository = SyntheticRepository()
planning_orchestrator = PlanningOrchestrator(repository)
planning_run_store = InMemoryPlanningRunStore()


@app.get("/v1/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok", "service": "system3-gateway"}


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
