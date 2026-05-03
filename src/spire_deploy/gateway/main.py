from __future__ import annotations

from pathlib import Path
from typing import Annotated
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from ..agents import (
    AgenticAIConfigurationError,
    AgenticAIError,
    COAApprovalEvent,
    COAProposalResponse,
    MissionNotFoundError,
    PlanningOrchestrator,
    PlanningUpdateEvent,
    build_agentic_engine,
    build_planning_run_store,
)
from ..domain.models import (
    AgenticAdaptationRequest,
    AgenticAdaptationResponse,
    COAApprovalDecision,
    COAApprovalRequest,
    COAApprovalResponse,
    COAProposeRequest,
    COAState,
    DecisionContextResponse,
    DecisionOutcomeRecord,
    DecisionOutcomeRequest,
    EvidenceIngestResponse,
    FieldEvidence,
    FieldEvidenceInput,
    FoundryConnectionStatus,
    LessonCaptureRequest,
    LessonCaptureResponse,
    Mission,
    MissionAssignmentRequest,
    MissionContextResponse,
    MissionDashboardResponse,
    MissionStateEstimate,
    Observation,
    ROEStatus,
    RelianceGuidance,
    ScenarioInjectApprovalDecision,
    ScenarioInjectApprovalRequest,
    ScenarioInjectApprovalResponse,
    ScenarioInjectRecommendation,
    ScenarioInjectRecord,
    ScenarioInjectState,
    TeamCalibrationCaptureRequest,
    TeamCalibrationReport,
)
from ..domain.repository import SyntheticRepository
from ..config import load_settings
from ..infra import InfrastructureCheck, infrastructure_health
from ..logic import (
    build_decision_context_retriever,
    build_mission_state_store,
    build_team_calibration_report,
    build_team_calibration_snapshot,
    capture_lesson,
    field_evidence_from_request,
    process_field_evidence,
    recommendations_from_agentic_adaptation,
    signals_from_team_calibration,
)
from ..osdk import FoundryActionError, build_foundry_action_gateway, build_foundry_osdk_gateway
from .auth import require_service_auth

app = FastAPI(title="System 3 Operations Gateway", version="0.1.0")
FRONTEND_DIR = Path(__file__).resolve().parents[1] / "frontend"
FRONTEND_ASSETS_DIR = FRONTEND_DIR / "assets"
if FRONTEND_ASSETS_DIR.exists():
    app.mount("/assets", StaticFiles(directory=FRONTEND_ASSETS_DIR), name="frontend-assets")

settings = load_settings()
repository = SyntheticRepository()
planning_orchestrator = PlanningOrchestrator(repository)
planning_run_store = build_planning_run_store(settings)
mission_state_store = build_mission_state_store(settings)
agentic_engine = build_agentic_engine(settings)
decision_context_retriever = build_decision_context_retriever(settings)
foundry_osdk_gateway = build_foundry_osdk_gateway(settings)
foundry_action_gateway = build_foundry_action_gateway(settings, foundry_osdk_gateway)


@app.get("/", include_in_schema=False)
@app.get("/app", include_in_schema=False)
def frontend_index() -> FileResponse:
    index_path = FRONTEND_DIR / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=404, detail="frontend not found")
    return FileResponse(index_path)


@app.get("/v1/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok", "service": "system3-gateway"}


@app.get("/v1/healthz/infrastructure", response_model=list[InfrastructureCheck], dependencies=[Depends(require_service_auth)])
def infrastructure_healthz() -> list[InfrastructureCheck]:
    return infrastructure_health(load_settings())


@app.get("/v1/foundry/status", response_model=FoundryConnectionStatus, dependencies=[Depends(require_service_auth)])
def foundry_status() -> FoundryConnectionStatus:
    status = foundry_osdk_gateway.status()
    return status.model_copy(
        update={
            "write_mode": settings.foundry_write_mode,
            "action_api_names": foundry_action_gateway.action_api_names(),
        }
    )


@app.get("/v1/missions", response_model=list[Mission], dependencies=[Depends(require_service_auth)])
def list_missions() -> list[Mission]:
    return repository.list_missions()


@app.get("/v1/mission-context/{mission_id}", dependencies=[Depends(require_service_auth)])
def mission_context(mission_id: str):
    return _mission_context_or_404(mission_id)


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
    response = process_field_evidence(request, context)
    evidence = field_evidence_from_request(request, response.evidence_id)
    response = mission_state_store.save_ingest(evidence, response)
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
    _mirror_foundry_action(
        "IngestFieldEvidence",
        actor_id=request.reported_by,
        source_refs=response.state_estimate.source_refs,
        payload={
            "missionId": request.mission_id,
            "reportedBy": request.reported_by,
            "evidenceText": request.evidence_text,
            "sourceType": request.source_type.value,
        },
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


@app.get(
    "/v1/evidence/{evidence_id}",
    response_model=FieldEvidence,
    dependencies=[Depends(require_service_auth)],
)
def get_field_evidence(evidence_id: str) -> FieldEvidence:
    evidence = mission_state_store.get_evidence(evidence_id)
    if evidence is None:
        raise HTTPException(status_code=404, detail="field evidence not found")
    return evidence


@app.get(
    "/v1/evidence/{evidence_id}/ingest",
    response_model=EvidenceIngestResponse,
    dependencies=[Depends(require_service_auth)],
)
def get_evidence_ingest(evidence_id: str) -> EvidenceIngestResponse:
    ingest = mission_state_store.get_ingest(evidence_id)
    if ingest is None:
        raise HTTPException(status_code=404, detail="evidence ingest not found")
    return ingest


@app.get(
    "/v1/missions/{mission_id}/observations",
    response_model=list[Observation],
    dependencies=[Depends(require_service_auth)],
)
def list_mission_observations(
    mission_id: str,
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
) -> list[Observation]:
    _mission_context_or_404(mission_id)
    return mission_state_store.list_observations(mission_id, limit=limit)


@app.get(
    "/v1/missions/{mission_id}/state-estimates",
    response_model=list[MissionStateEstimate],
    dependencies=[Depends(require_service_auth)],
)
def list_mission_state_estimates(
    mission_id: str,
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
) -> list[MissionStateEstimate]:
    _mission_context_or_404(mission_id)
    return mission_state_store.list_state_estimates(mission_id, limit=limit)


@app.get(
    "/v1/missions/{mission_id}/recommendations",
    response_model=list[ScenarioInjectRecommendation],
    dependencies=[Depends(require_service_auth)],
)
def list_mission_recommendations(
    mission_id: str,
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
) -> list[ScenarioInjectRecommendation]:
    _mission_context_or_404(mission_id)
    return mission_state_store.list_recommendations(mission_id, limit=limit)


@app.get(
    "/v1/missions/{mission_id}/decision-context",
    response_model=DecisionContextResponse,
    dependencies=[Depends(require_service_auth)],
)
def mission_decision_context(
    mission_id: str,
    limit: Annotated[int, Query(ge=1, le=1000)] = 10,
) -> DecisionContextResponse:
    context = _mission_context_or_404(mission_id)
    return decision_context_retriever.retrieve(context, limit=limit)


@app.get(
    "/v1/scenario-injects/{inject_id}",
    response_model=ScenarioInjectRecord,
    dependencies=[Depends(require_service_auth)],
)
def get_scenario_inject(inject_id: str) -> ScenarioInjectRecord:
    inject = mission_state_store.get_scenario_inject_record(inject_id)
    if inject is None:
        raise HTTPException(status_code=404, detail="scenario inject not found")
    return inject


@app.get(
    "/v1/missions/{mission_id}/scenario-injects",
    response_model=list[ScenarioInjectRecord],
    dependencies=[Depends(require_service_auth)],
)
def list_mission_scenario_injects(
    mission_id: str,
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
) -> list[ScenarioInjectRecord]:
    _mission_context_or_404(mission_id)
    return mission_state_store.list_scenario_inject_records(mission_id, limit=limit)


@app.get(
    "/v1/lessons/{lesson_id}",
    response_model=LessonCaptureResponse,
    dependencies=[Depends(require_service_auth)],
)
def get_lesson(lesson_id: str) -> LessonCaptureResponse:
    lesson = mission_state_store.get_lesson(lesson_id)
    if lesson is None:
        raise HTTPException(status_code=404, detail="lesson not found")
    return lesson


@app.get(
    "/v1/missions/{mission_id}/lessons",
    response_model=list[LessonCaptureResponse],
    dependencies=[Depends(require_service_auth)],
)
def list_mission_lessons(
    mission_id: str,
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
) -> list[LessonCaptureResponse]:
    _mission_context_or_404(mission_id)
    return mission_state_store.list_lessons(mission_id, limit=limit)


@app.get(
    "/v1/missions/{mission_id}/dashboard",
    response_model=MissionDashboardResponse,
    dependencies=[Depends(require_service_auth)],
)
def mission_dashboard(
    mission_id: str,
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
) -> MissionDashboardResponse:
    context = _mission_context_or_404(mission_id)
    return MissionDashboardResponse(
        mission_context=context,
        latest_state=mission_state_store.latest_state(mission_id),
        observations=mission_state_store.list_observations(mission_id, limit=limit),
        state_history=mission_state_store.list_state_estimates(mission_id, limit=limit),
        recommendations=mission_state_store.list_recommendations(mission_id, limit=limit),
        approved_injects=mission_state_store.list_scenario_inject_records(mission_id, limit=limit),
        lessons=mission_state_store.list_lessons(mission_id, limit=limit),
        latest_team_calibration=mission_state_store.latest_team_calibration_snapshot(mission_id),
    )


@app.post(
    "/v1/team-calibration/capture",
    response_model=TeamCalibrationReport,
    dependencies=[Depends(require_service_auth)],
)
def capture_team_calibration(request: TeamCalibrationCaptureRequest) -> TeamCalibrationReport:
    context = _mission_context_or_404(request.mission_id)
    signals = signals_from_team_calibration(request, context)
    for signal in signals:
        mission_state_store.store_team_calibration_signal(signal)
    all_signals = mission_state_store.list_team_calibration_signals(
        request.mission_id,
        team_id=request.team_id,
        limit=1000,
    )
    snapshot = build_team_calibration_snapshot(context, team_id=request.team_id, signals=all_signals)
    snapshot = mission_state_store.store_team_calibration_snapshot(snapshot)
    report = build_team_calibration_report(
        mission_id=request.mission_id,
        team_id=request.team_id,
        signals=all_signals,
        latest_snapshot=snapshot,
    )
    planning_run_store.append_update_event(
        PlanningUpdateEvent(
            actor_id=request.recorded_by,
            object_type="TeamCalibrationSnapshot",
            object_id=snapshot.snapshot_id,
            operation="CaptureTeamCalibration",
            source_refs=report.source_refs,
            reason="Captured observable team-level calibration signals for instructor review.",
            payload={
                "missionId": request.mission_id,
                "teamId": request.team_id,
                "signalsCaptured": len(signals),
                "totalSignals": len(all_signals),
                "pressureGuidance": snapshot.pressure_guidance.value,
                "recommendedNextObservation": snapshot.recommended_next_observation,
            },
        )
    )
    _mirror_foundry_action(
        "CaptureTeamCalibration",
        actor_id=request.recorded_by,
        source_refs=report.source_refs,
        payload={
            "missionId": request.mission_id,
            "teamId": request.team_id,
            "recordedBy": request.recorded_by,
            "observationSummary": request.observation_summary,
        },
    )
    return report


@app.get(
    "/v1/missions/{mission_id}/team-calibration",
    response_model=TeamCalibrationReport,
    dependencies=[Depends(require_service_auth)],
)
def mission_team_calibration(
    mission_id: str,
    team_id: Annotated[str | None, Query(alias="teamId")] = None,
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
) -> TeamCalibrationReport:
    context = _mission_context_or_404(mission_id)
    snapshot = mission_state_store.latest_team_calibration_snapshot(mission_id, team_id=team_id)
    resolved_team_id = team_id or (snapshot.team_id if snapshot is not None else context.unit.unit_id)
    signals = mission_state_store.list_team_calibration_signals(
        mission_id,
        team_id=resolved_team_id,
        limit=limit,
    )
    return build_team_calibration_report(
        mission_id=mission_id,
        team_id=resolved_team_id,
        signals=signals,
        latest_snapshot=snapshot,
    )


@app.post("/v1/agentic/adapt", response_model=AgenticAdaptationResponse, dependencies=[Depends(require_service_auth)])
def agentic_adapt(request: AgenticAdaptationRequest) -> AgenticAdaptationResponse:
    context = _mission_context_or_404(request.mission_id)
    try:
        response = agentic_engine.run(request, context)
    except AgenticAIConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except AgenticAIError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    drafted_recommendations = recommendations_from_agentic_adaptation(request, context, response)
    for recommendation in drafted_recommendations:
        mission_state_store.store_recommendation(recommendation)
    response = response.model_copy(update={"drafted_recommendations": drafted_recommendations})

    blocked = sum(1 for candidate in response.candidate_actions if candidate.safety_audit.decision.value == "BLOCK")
    planning_run_store.append_update_event(
        PlanningUpdateEvent(
            actor_id=request.requested_by,
            object_type="AgenticAdaptation",
            object_id=response.adaptation_id,
            operation="AgenticAdaptationDrafted",
            source_refs=response.source_refs,
            reason="Model-backed mission adaptation draft generated for instructor review.",
            payload={
                "missionId": request.mission_id,
                "model": response.model,
                "candidateActions": len(response.candidate_actions),
                "draftedRecommendations": len(drafted_recommendations),
                "blockedActions": blocked,
                "humanActionRequired": response.human_action_required,
            },
        )
    )
    return response


@app.post("/v1/coa/propose", response_model=COAProposalResponse, dependencies=[Depends(require_service_auth)])
def propose_coas(request: COAProposeRequest) -> COAProposalResponse:
    context = _mission_context_or_404(request.mission_id)
    retrieved = decision_context_retriever.retrieve(context)
    request = request.model_copy(update={"source_refs": [*request.source_refs, *retrieved.source_refs]})
    try:
        state = planning_orchestrator.propose_coas(request)
    except MissionNotFoundError as exc:
        raise HTTPException(status_code=404, detail="mission not found")
    state = planning_run_store.save(state)
    response = state.to_response(include_rehearsal_scenarios=request.include_rehearsal_scenarios)
    _mirror_foundry_action(
        "ProposeCOA",
        actor_id=request.requested_by,
        source_refs=response.source_refs,
        payload={
            "missionId": request.mission_id,
            "requestedBy": request.requested_by,
        },
    )
    if request.include_rehearsal_scenarios:
        _mirror_foundry_action(
            "GenerateRehearsalScenario",
            actor_id=request.requested_by,
            source_refs=response.source_refs,
            payload={"missionId": request.mission_id},
        )
    return response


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
    if request.decision == ScenarioInjectApprovalDecision.APPROVE:
        failed_checks = [check for check in recommendation.evidence_bundle.policy_checks if not check.passed]
        if failed_checks:
            raise HTTPException(status_code=400, detail="scenario inject has failed policy checks")
        if _decision_support_blocks_approval(recommendation):
            raise HTTPException(status_code=400, detail="scenario inject decision support blocks approval")

    new_state = {
        ScenarioInjectApprovalDecision.APPROVE: ScenarioInjectState.APPROVED,
        ScenarioInjectApprovalDecision.REJECT: ScenarioInjectState.REJECTED,
        ScenarioInjectApprovalDecision.DEFER: ScenarioInjectState.DEFERRED,
    }[request.decision]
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
                **_decision_quality_payload(updated),
            },
        )
    )
    _mirror_foundry_action(
        "ApproveScenarioInject",
        actor_id=request.reviewed_by,
        source_refs=updated.source_refs,
        payload={
            "recommendationId": updated.recommendation_id,
            "reviewedBy": request.reviewed_by,
            "decision": request.decision.value,
            "justification": request.justification,
        },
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
    if request.decision == COAApprovalDecision.APPROVE and _decision_support_blocks_approval(selected):
        raise HTTPException(status_code=400, detail="COA decision support blocks approval")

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
                **_decision_quality_payload(reviewed),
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
                **_decision_quality_payload(reviewed),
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
    _mirror_foundry_action(
        "ExtractLessonsLearned",
        actor_id=request.recorded_by,
        source_refs=response.source_refs,
        payload={
            "missionId": request.mission_id,
            "aarText": request.aar_note,
            "telemetry": {},
        },
    )
    return response


@app.post(
    "/v1/decision-outcomes/capture",
    response_model=DecisionOutcomeRecord,
    dependencies=[Depends(require_service_auth)],
)
def capture_decision_outcome(request: DecisionOutcomeRequest) -> DecisionOutcomeRecord:
    _mission_context_or_404(request.mission_id)
    record = DecisionOutcomeRecord(
        mission_id=request.mission_id,
        object_type=request.object_type,
        object_id=request.object_id,
        recorded_by=request.recorded_by,
        outcome_summary=request.outcome_summary,
        realized_benefit=request.realized_benefit,
        realized_harm=request.realized_harm,
        calibration=request.calibration,
        source_refs=request.source_refs,
        classification_marking=request.classification_marking,
    )
    planning_run_store.append_update_event(
        PlanningUpdateEvent(
            actor_id=request.recorded_by,
            object_type="DecisionOutcome",
            object_id=record.outcome_id,
            operation="RecordDecisionOutcome",
            source_refs=record.source_refs,
            reason="Captured postdecision outcome for calibration feedback.",
            payload={
                "missionId": record.mission_id,
                "targetObjectType": record.object_type,
                "targetObjectId": record.object_id,
                "realizedBenefit": record.realized_benefit,
                "realizedHarm": record.realized_harm,
                "calibration": record.calibration.value,
            },
        )
    )
    _mirror_foundry_action(
        "CaptureDecisionOutcome",
        actor_id=request.recorded_by,
        source_refs=record.source_refs,
        payload={
            "missionId": request.mission_id,
            "objectType": request.object_type,
            "objectId": request.object_id,
            "recordedBy": request.recorded_by,
            "outcomeSummary": request.outcome_summary,
        },
    )
    return record


def _mirror_foundry_action(
    action_api_name: str,
    actor_id: str,
    source_refs: list[SourceRef],
    payload: dict[str, object],
) -> None:
    try:
        invocation = foundry_action_gateway.invoke(action_api_name, payload)
    except FoundryActionError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    if not invocation.attempted:
        return
    planning_run_store.append_update_event(
        PlanningUpdateEvent(
            actor_id=actor_id,
            object_type="FoundryActionInvocation",
            object_id=invocation.invocation_id,
            operation=action_api_name,
            source_refs=source_refs,
            reason=invocation.detail,
            payload={
                "actionApiName": action_api_name,
                "writeMode": invocation.mode,
                "succeeded": invocation.succeeded,
            },
        )
    )


def _mission_context_or_404(mission_id: str) -> MissionContextResponse:
    context = repository.mission_context(mission_id)
    if context is None:
        raise HTTPException(status_code=404, detail="mission not found")
    return context


def _decision_support_blocks_approval(record) -> bool:
    decision_support = getattr(record, "decision_support", None)
    return decision_support is not None and decision_support.reliance_guidance == RelianceGuidance.BLOCK_APPROVAL


def _decision_quality_payload(record) -> dict[str, str | int | float | bool | None]:
    decision_support = getattr(record, "decision_support", None)
    utility = getattr(record, "utility", None)
    if decision_support is None:
        return {}
    return {
        "relianceGuidance": decision_support.reliance_guidance.value,
        "decisionUncertainty": decision_support.uncertainty,
        "calibrationBand": decision_support.calibration_band.value,
        "decisionWarnings": ",".join(decision_support.warnings),
        "decisionWarningCount": len(decision_support.warnings),
        "netUtility": None if utility is None else utility.net_utility,
    }
