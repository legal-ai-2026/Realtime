from __future__ import annotations

import pytest
from fastapi import HTTPException
from starlette.responses import FileResponse

from spire_deploy.agents import AgentName
from spire_deploy.gateway import main as gateway_main
from spire_deploy.gateway.auth import require_service_auth
from spire_deploy.gateway.main import (
    agentic_adapt,
    assign_mission,
    capture_lesson_learned,
    get_coa_approval_events,
    get_coa_proposal,
    get_evidence_ingest,
    get_field_evidence,
    get_latest_mission_state,
    get_lesson,
    get_scenario_inject,
    foundry_status,
    frontend_index,
    healthz,
    ingest_field_evidence,
    infrastructure_healthz,
    list_missions,
    list_mission_lessons,
    list_mission_observations,
    list_mission_recommendations,
    list_mission_scenario_injects,
    list_mission_state_estimates,
    list_update_events,
    mission_decision_context,
    mission_dashboard,
    mission_team_calibration,
    mission_context,
    propose_coas,
    review_scenario_inject,
    review_coa,
    capture_decision_outcome,
    capture_team_calibration,
)
from spire_deploy.domain.models import (
    AgenticAdaptationRequest,
    AgenticAdaptationResponse,
    AgenticAgentTrace,
    AgenticAuditDecision,
    AgenticCandidateAction,
    AgenticExtractedEvidence,
    AgenticObjectiveTerms,
    AgenticSafetyAudit,
    AgenticStateSnapshot,
    COAApprovalDecision,
    COAApprovalRequest,
    COAProposeRequest,
    COAState,
    DecisionOutcomeCalibration,
    DecisionOutcomeRequest,
    EvidenceSourceType,
    FieldEvidenceInput,
    LessonCaptureRequest,
    MissionAssignmentRequest,
    RecommendationKind,
    RelianceGuidance,
    ScenarioInjectApprovalDecision,
    ScenarioInjectApprovalRequest,
    ScenarioInjectState,
    SourceRef,
    StateDimension,
    TeamCalibrationCaptureRequest,
)

pytestmark = pytest.mark.usefixtures("service_api_key")


@pytest.fixture
def service_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SYSTEM3_API_KEY", "test-system3-key")


def test_healthz_is_public() -> None:
    assert healthz()["status"] == "ok"


def test_frontend_index_serves_operator_console() -> None:
    response = frontend_index()

    assert isinstance(response, FileResponse)
    assert str(response.path).endswith("index.html")


def test_infrastructure_healthz_returns_safe_status(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REDIS_URL", "redis://:secret@redis:6379/0")
    checks = infrastructure_healthz()
    encoded = [check.model_dump(mode="json", by_alias=True) for check in checks]
    assert {check["backend"] for check in encoded} == {"postgres", "redis", "falkordb"}
    assert "secret" not in str(encoded)


def test_foundry_status_reports_disabled_without_osdk_config() -> None:
    status = foundry_status()

    assert status.configured is False
    assert status.ready is False


def test_auth_required_for_mission_context() -> None:
    with pytest.raises(HTTPException) as exc:
        require_service_auth(x_api_key=None)
    assert exc.value.status_code == 401


def test_auth_accepts_configured_service_key() -> None:
    assert require_service_auth(x_api_key="test-system3-key") is None


def test_mission_context_returns_soldiers_patterns_and_roe() -> None:
    payload = mission_context("mission-compound-iron")
    encoded = payload.model_dump(mode="json", by_alias=True)
    assert encoded["mission"]["name"] == "Operation Compound Iron"
    assert encoded["assignedSoldiers"]
    assert encoded["enemyPatterns"]
    assert encoded["roeRules"]


def test_list_missions_returns_synthetic_mission_catalog() -> None:
    missions = list_missions()

    assert {mission.mission_id for mission in missions} >= {"mission-compound-iron"}


def test_mission_decision_context_returns_retrieved_chunks() -> None:
    context = mission_decision_context("mission-compound-iron", limit=3)

    assert context.mission_id == "mission-compound-iron"
    assert len(context.chunks) == 3
    assert context.source_refs
    assert "synthetic_repository" in context.retrieval_modes


def test_team_calibration_capture_returns_report_and_dashboard_snapshot() -> None:
    report = capture_team_calibration(
        TeamCalibrationCaptureRequest(
            mission_id="mission-compound-iron",
            team_id="team-viper-31",
            recorded_by="instructor.viper",
            observation_summary=(
                "Radio acknowledgement was garbled and leader handoff delayed, "
                "but the team recovered with confirmation checks and readback."
            ),
        )
    )

    fetched = mission_team_calibration("mission-compound-iron", team_id="team-viper-31")
    dashboard = mission_dashboard("mission-compound-iron")

    assert report.latest_snapshot is not None
    events = list_update_events(object_type="TeamCalibrationSnapshot", object_id=report.latest_snapshot.snapshot_id)
    assert report.signals
    assert fetched.latest_snapshot.snapshot_id == report.latest_snapshot.snapshot_id
    assert dashboard.latest_team_calibration is not None
    assert dashboard.latest_team_calibration.snapshot_id == report.latest_snapshot.snapshot_id
    assert events[-1].payload["teamId"] == "team-viper-31"
    assert events[-1].payload["signalsCaptured"] == len(report.signals)


def test_mission_not_found() -> None:
    with pytest.raises(HTTPException) as exc:
        mission_context("mission-missing")
    assert exc.value.status_code == 404


def test_field_evidence_ingest_updates_state_and_generates_bounded_options() -> None:
    payload = ingest_field_evidence(
        FieldEvidenceInput(
            mission_id="mission-compound-iron",
            reported_by="instructor.viper",
            source_type=EvidenceSourceType.INSTRUCTOR_OBSERVATION,
            evidence_text=(
                "Radio acknowledgement was garbled, the team missed call windows, "
                "and the leader delayed decision handoff after a route deviation."
            ),
        )
    )

    assert payload.observations
    assert len(payload.recommendations) == 3
    assert {recommendation.recommendation_kind for recommendation in payload.recommendations} == {
        RecommendationKind.RECOMMENDED_CHANGE,
        RecommendationKind.SAFER_FALLBACK,
        RecommendationKind.HOLD_CURRENT_STATE,
    }
    assert all(recommendation.evidence_bundle.source_refs for recommendation in payload.recommendations)
    assert all(check.name != "read_minds" for recommendation in payload.recommendations for check in recommendation.evidence_bundle.policy_checks)
    assert all(recommendation.decision_frame is not None for recommendation in payload.recommendations)
    assert all(recommendation.utility is not None for recommendation in payload.recommendations)
    assert all(recommendation.decision_support is not None for recommendation in payload.recommendations)
    dimensions = {metric.dimension for metric in payload.state_estimate.metrics}
    assert StateDimension.COMMUNICATION_DEGRADATION in dimensions

    latest = get_latest_mission_state("mission-compound-iron")
    assert latest.state_estimate_id == payload.state_estimate.state_estimate_id
    update_events = list_update_events(object_type="MissionStateEstimate", object_id=latest.state_estimate_id)
    assert update_events[-1].payload["recommendations"] == 3


def test_mission_state_read_endpoints_return_persisted_loop() -> None:
    ingest = ingest_field_evidence(
        FieldEvidenceInput(
            mission_id="mission-compound-iron",
            reported_by="instructor.viper",
            source_type=EvidenceSourceType.INSTRUCTOR_OBSERVATION,
            evidence_text="Radio acknowledgement was garbled and delayed decision handoff slowed movement.",
        )
    )

    evidence = get_field_evidence(ingest.evidence_id)
    ingest_lookup = get_evidence_ingest(ingest.evidence_id)
    observations = list_mission_observations("mission-compound-iron")
    states = list_mission_state_estimates("mission-compound-iron")
    recommendations = list_mission_recommendations("mission-compound-iron")

    assert evidence.evidence_id == ingest.evidence_id
    assert ingest_lookup.state_estimate.state_estimate_id == ingest.state_estimate.state_estimate_id
    assert {observation.observation_id for observation in ingest.observations}.issubset(
        {observation.observation_id for observation in observations}
    )
    assert ingest.state_estimate.state_estimate_id in {state.state_estimate_id for state in states}
    assert {recommendation.recommendation_id for recommendation in ingest.recommendations}.issubset(
        {recommendation.recommendation_id for recommendation in recommendations}
    )

    recommendation = next(
        item for item in ingest.recommendations if item.recommendation_kind == RecommendationKind.RECOMMENDED_CHANGE
    )
    approval = review_scenario_inject(
        recommendation.recommendation_id,
        ScenarioInjectApprovalRequest(
            recommendation_id=recommendation.recommendation_id,
            reviewed_by="commander.viper",
            decision=ScenarioInjectApprovalDecision.APPROVE,
            justification="Approved bounded training inject.",
        ),
    )
    assert approval.inject_id is not None

    inject = get_scenario_inject(approval.inject_id)
    injects = list_mission_scenario_injects("mission-compound-iron")
    assert inject.inject_id == approval.inject_id
    assert inject.recommendation.recommendation_id == recommendation.recommendation_id
    assert approval.inject_id in {
        event.object_id for event in list_update_events(object_type="ScenarioInject", object_id=approval.inject_id)
    }
    assert recommendation.recommendation_id in {item.recommendation.recommendation_id for item in injects}

    lesson = capture_lesson_learned(
        LessonCaptureRequest(
            mission_id="mission-compound-iron",
            approved_inject_id=approval.inject_id,
            recorded_by="instructor.viper",
            aar_note="Team recovered comms discipline after explicit confirmation checks.",
        )
    )
    fetched_lesson = get_lesson(lesson.lesson.lesson_id)
    lessons = list_mission_lessons("mission-compound-iron")
    dashboard = mission_dashboard("mission-compound-iron")

    assert fetched_lesson.lesson.lesson_id == lesson.lesson.lesson_id
    assert lesson.lesson.lesson_id in {item.lesson.lesson_id for item in lessons}
    assert dashboard.latest_state is not None
    assert dashboard.latest_state.state_estimate_id == get_latest_mission_state("mission-compound-iron").state_estimate_id
    assert approval.inject_id in {item.inject_id for item in dashboard.approved_injects}
    assert lesson.lesson.lesson_id in {item.lesson.lesson_id for item in dashboard.lessons}


def test_field_evidence_ingest_returns_404_for_missing_mission() -> None:
    with pytest.raises(HTTPException) as exc:
        ingest_field_evidence(
            FieldEvidenceInput(
                mission_id="mission-missing",
                reported_by="instructor.viper",
                source_type=EvidenceSourceType.SITREP,
                evidence_text="Radio acknowledgement was garbled.",
            )
        )
    assert exc.value.status_code == 404


def test_mission_scoped_read_endpoint_returns_404_for_missing_mission() -> None:
    with pytest.raises(HTTPException) as exc:
        list_mission_observations("mission-missing")

    assert exc.value.status_code == 404


def test_agentic_adapt_endpoint_uses_ai_engine_and_records_update(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeAgenticEngine:
        def run(self, request: AgenticAdaptationRequest, context) -> AgenticAdaptationResponse:
            source_ref = SourceRef(
                source_system="system3",
                object_type="Mission",
                object_id=request.mission_id,
                locator=f"synthetic://Mission/{request.mission_id}",
            )
            return AgenticAdaptationResponse(
                mission_id=request.mission_id,
                model="gpt-5.4-mini",
                evidence=AgenticExtractedEvidence(
                    mission_id=request.mission_id,
                    student_id=request.student_id,
                    role="PL",
                    observed_tasks=["leader recon sequencing"],
                    observed_failures=["missed second-order route effects"],
                    observed_strengths=["maintained security posture"],
                    evaluator_confidence=0.82,
                    free_text_evidence=["Radio acknowledgement was garbled."],
                    missing_fields=[],
                    source_refs=[source_ref],
                ),
                state_snapshot=AgenticStateSnapshot(
                    mission_id=request.mission_id,
                    student_id=request.student_id,
                    task_mastery=0.58,
                    sensemaking=0.44,
                    critical_thinking=0.51,
                    systems_thinking=0.39,
                    fatigue_load=0.72,
                    overload_risk=0.48,
                    confidence=0.78,
                    rationale="Observable evidence shows systems-thinking degradation under comms friction.",
                    evidence_refs=[source_ref],
                ),
                candidate_actions=[
                    AgenticCandidateAction(
                        action="inject_degraded_comms_and_ambiguous_civilian_report",
                        parameters={"comms_degradation": "medium"},
                        target_dimension="systemsThinking",
                        objective_terms=AgenticObjectiveTerms(
                            learning_gain=0.27,
                            transfer_gain=0.11,
                            fatigue_risk=0.05,
                            safety_risk=0.03,
                            fairness_penalty=0.0,
                            confidence_penalty=0.04,
                            objective_score=0.31,
                        ),
                        rationale=["Targets systems thinking while preserving human approval."],
                        evidence_refs=[source_ref],
                        safety_audit=AgenticSafetyAudit(
                            decision=AgenticAuditDecision.PASS,
                            reason_code=None,
                            explanation="Passes bounded scenario adaptation policy.",
                            doctrine_refs=["FM 7-0 changing conditions"],
                        ),
                    )
                ],
                source_refs=[source_ref],
                agent_trace=[
                    AgenticAgentTrace(
                        agent_name="EvidenceIngestAgent",
                        prompt_version="agentic-evidence-v1",
                        model="gpt-5.4-mini",
                        status="Succeeded",
                        summary="Model returned strict JSON.",
                    )
                ],
            )

    monkeypatch.setattr(gateway_main, "agentic_engine", FakeAgenticEngine())

    response = agentic_adapt(
        AgenticAdaptationRequest(
            mission_id="mission-compound-iron",
            requested_by="instructor.viper",
            student_id="team-viper-31",
            voice_transcript="Radio acknowledgement was garbled.",
        )
    )

    assert response.model == "gpt-5.4-mini"
    assert response.human_action_required is True
    assert len(response.drafted_recommendations) == 1
    assert response.drafted_recommendations[0].source_refs
    persisted = list_mission_recommendations("mission-compound-iron")
    assert response.drafted_recommendations[0].recommendation_id in {
        recommendation.recommendation_id for recommendation in persisted
    }
    events = list_update_events(object_type="AgenticAdaptation", object_id=response.adaptation_id)
    assert events[-1].operation == "AgenticAdaptationDrafted"
    assert events[-1].payload["candidateActions"] == 1
    assert events[-1].payload["draftedRecommendations"] == 1


def test_propose_coas_returns_three_rehearsals_and_three_coas() -> None:
    payload = propose_coas(COAProposeRequest(mission_id="mission-compound-iron", requested_by="system3.operator"))
    encoded = {
        "coas": [coa.model_dump(mode="json", by_alias=True) for coa in payload.coas],
        "rehearsalScenarios": [
            scenario.model_dump(mode="json", by_alias=True) for scenario in payload.rehearsal_scenarios
        ],
        "agentTrace": [result.model_dump(mode="json", by_alias=True) for result in payload.agent_trace],
    }
    assert len(encoded["coas"]) == 3
    assert len(encoded["rehearsalScenarios"]) == 3
    assert all(coa["sourceRefs"] for coa in encoded["coas"])
    assert payload.source_refs
    assert {coa["insertionOption"] for coa in encoded["coas"]} == {
        "GroundConvoy",
        "AirAssault",
        "DismountedPatrol",
    }
    assert all("roeStatus" in coa for coa in encoded["coas"])
    assert all("decisionFrame" in coa for coa in encoded["coas"])
    assert all("utility" in coa for coa in encoded["coas"])
    assert all("decisionSupport" in coa for coa in encoded["coas"])
    assert [result["agentName"] for result in encoded["agentTrace"]] == [
        AgentName.MISSION_CONTEXT.value,
        AgentName.ENEMY_PATTERN_MINER.value,
        AgentName.SCENARIO_GENERATOR.value,
        AgentName.COA_CRITIC.value,
        AgentName.PLANNING_GUARD.value,
    ]


def test_propose_coas_carries_system1_and_system2_source_refs() -> None:
    source_refs = [
        SourceRef(
            source_system="system1",
            object_type="Recommendation",
            object_id="rec-1",
            locator="postgres://ranger_runs/run-1#record.recommendations[0]",
            role="upstream_recommendation",
        ),
        SourceRef(
            source_system="system2",
            object_type="AgentRun",
            object_id="system2-run-1",
            locator="postgres://system2_agent_runs/system2-run-1#recommendation",
            role="roster_recommendation",
        ),
    ]

    payload = propose_coas(
        COAProposeRequest(
            mission_id="mission-compound-iron",
            requested_by="system3.operator",
            source_refs=source_refs,
        )
    )

    source_systems = {ref.source_system for ref in payload.source_refs}
    assert {"system1", "system2"}.issubset(source_systems)
    assert all({"system1", "system2"}.issubset({ref.source_system for ref in coa.source_refs}) for coa in payload.coas)


def test_propose_coas_can_hide_rehearsals_without_skipping_agent_trace() -> None:
    payload = propose_coas(
        COAProposeRequest(
            mission_id="mission-compound-iron",
            requested_by="system3.operator",
            include_rehearsal_scenarios=False,
        )
    )
    assert len(payload.coas) == 3
    assert payload.rehearsal_scenarios == []
    assert [result.agent_name for result in payload.agent_trace] == [
        AgentName.MISSION_CONTEXT,
        AgentName.ENEMY_PATTERN_MINER,
        AgentName.SCENARIO_GENERATOR,
        AgentName.COA_CRITIC,
        AgentName.PLANNING_GUARD,
    ]


def test_coa_proposal_lookup_returns_stored_full_response() -> None:
    proposed = propose_coas(
        COAProposeRequest(
            mission_id="mission-compound-iron",
            requested_by="system3.operator",
            include_rehearsal_scenarios=False,
        )
    )

    fetched = get_coa_proposal(proposed.run_id)

    assert fetched.run_id == proposed.run_id
    assert len(fetched.coas) == 3
    assert len(fetched.rehearsal_scenarios) == 3


def test_review_coa_approves_stored_planning_run_coa() -> None:
    proposed = propose_coas(COAProposeRequest(mission_id="mission-compound-iron", requested_by="system3.operator"))
    target_coa = proposed.coas[0]

    response = review_coa(
        proposed.run_id,
        COAApprovalRequest(
            coa_id=target_coa.coa_id,
            reviewed_by="system3.commander",
            decision=COAApprovalDecision.APPROVE,
            justification="Human approval for rehearsal execution.",
        ),
    )

    assert response.coa.coa_id == target_coa.coa_id
    assert response.coa.state == COAState.APPROVED
    fetched = get_coa_proposal(proposed.run_id)
    assert next(coa for coa in fetched.coas if coa.coa_id == target_coa.coa_id).state == COAState.APPROVED


def test_review_coa_blocks_decision_support_block() -> None:
    proposed = propose_coas(COAProposeRequest(mission_id="mission-compound-iron", requested_by="system3.operator"))
    target_coa = proposed.coas[0]
    assert target_coa.decision_support is not None
    blocked = target_coa.model_copy(
        update={
            "decision_support": target_coa.decision_support.model_copy(
                update={"reliance_guidance": RelianceGuidance.BLOCK_APPROVAL}
            )
        }
    )
    state = gateway_main.planning_run_store.get(proposed.run_id)
    assert state is not None
    gateway_main.planning_run_store.save(
        state.model_copy(update={"coas": [blocked if coa.coa_id == target_coa.coa_id else coa for coa in state.coas]})
    )

    with pytest.raises(HTTPException) as exc:
        review_coa(
            proposed.run_id,
            COAApprovalRequest(
                coa_id=target_coa.coa_id,
                reviewed_by="system3.commander",
                decision=COAApprovalDecision.APPROVE,
                justification="Blocked guidance should fail.",
            ),
        )

    assert exc.value.status_code == 400
    assert "decision support blocks approval" in exc.value.detail


def test_review_coa_records_approval_and_update_events() -> None:
    from spire_deploy.gateway.main import planning_run_store

    proposed = propose_coas(COAProposeRequest(mission_id="mission-compound-iron", requested_by="system3.operator"))
    target_coa = proposed.coas[0]

    review_coa(
        proposed.run_id,
        COAApprovalRequest(
            coa_id=target_coa.coa_id,
            reviewed_by="system3.commander",
            decision=COAApprovalDecision.APPROVE,
            justification="Human approval for rehearsal execution.",
        ),
    )

    approval_events = planning_run_store.list_approval_events(run_id=proposed.run_id)
    update_events = planning_run_store.list_update_events(object_type="COA", object_id=target_coa.coa_id)
    assert approval_events[-1].coa_id == target_coa.coa_id
    assert approval_events[-1].payload["afterState"] == COAState.APPROVED.value
    assert target_coa.decision_support is not None
    assert approval_events[-1].payload["relianceGuidance"] == target_coa.decision_support.reliance_guidance.value
    assert "netUtility" in approval_events[-1].payload
    assert update_events[-1].object_id == target_coa.coa_id
    assert update_events[-1].source_refs


def test_approval_and_update_event_endpoints_return_ledgers() -> None:
    proposed = propose_coas(COAProposeRequest(mission_id="mission-compound-iron", requested_by="system3.operator"))
    target_coa = proposed.coas[0]

    review_coa(
        proposed.run_id,
        COAApprovalRequest(
            coa_id=target_coa.coa_id,
            reviewed_by="system3.commander",
            decision=COAApprovalDecision.APPROVE,
            justification="Human approval for rehearsal execution.",
        ),
    )

    approval_events = get_coa_approval_events(proposed.run_id)
    update_events = list_update_events(object_type="COA", object_id=target_coa.coa_id)
    assert approval_events[-1].run_id == proposed.run_id
    assert approval_events[-1].source_refs
    assert update_events[-1].object_id == target_coa.coa_id
    assert update_events[-1].payload["afterState"] == COAState.APPROVED.value


def test_capture_decision_outcome_records_calibration_feedback() -> None:
    outcome = capture_decision_outcome(
        DecisionOutcomeRequest(
            mission_id="mission-compound-iron",
            object_type="COA",
            object_id="coa-mission-compound-iron-1",
            recorded_by="instructor.viper",
            outcome_summary="COA risk estimate matched the rehearsal outcome.",
            realized_benefit=0.72,
            realized_harm=0.18,
            calibration=DecisionOutcomeCalibration.WELL_CALIBRATED,
        )
    )

    events = list_update_events(object_type="DecisionOutcome", object_id=outcome.outcome_id)

    assert outcome.outcome_id.startswith("decision-outcome-")
    assert events[-1].payload["targetObjectId"] == "coa-mission-compound-iron-1"
    assert events[-1].payload["calibration"] == DecisionOutcomeCalibration.WELL_CALIBRATED.value


def test_scenario_inject_approval_and_lesson_capture_close_training_loop() -> None:
    ingest = ingest_field_evidence(
        FieldEvidenceInput(
            mission_id="mission-compound-iron",
            reported_by="instructor.viper",
            source_type=EvidenceSourceType.INSTRUCTOR_OBSERVATION,
            evidence_text="Comms were garbled and delayed decision handoff slowed movement.",
        )
    )
    recommendation = next(
        item for item in ingest.recommendations if item.recommendation_kind == RecommendationKind.RECOMMENDED_CHANGE
    )

    approval = review_scenario_inject(
        recommendation.recommendation_id,
        ScenarioInjectApprovalRequest(
            recommendation_id=recommendation.recommendation_id,
            reviewed_by="commander.viper",
            decision=ScenarioInjectApprovalDecision.APPROVE,
            justification="Approved bounded training inject.",
        ),
    )

    assert approval.inject_id is not None
    assert approval.recommendation.state == ScenarioInjectState.APPROVED
    update_events = list_update_events(object_type="ScenarioInject", object_id=approval.inject_id)
    assert update_events[-1].payload["recommendationId"] == recommendation.recommendation_id
    assert recommendation.decision_support is not None
    assert update_events[-1].payload["relianceGuidance"] == recommendation.decision_support.reliance_guidance.value

    lesson = capture_lesson_learned(
        LessonCaptureRequest(
            mission_id="mission-compound-iron",
            approved_inject_id=approval.inject_id,
            recorded_by="instructor.viper",
            aar_note="Team recovered comms discipline after explicit confirmation checks.",
        )
    )

    assert lesson.lesson.source_event_id == approval.inject_id
    assert lesson.source_refs
    lesson_events = list_update_events(object_type="LessonLearned", object_id=lesson.lesson.lesson_id)
    assert lesson_events[-1].payload["approvedInjectId"] == approval.inject_id


def test_scenario_inject_approval_rejects_mismatched_recommendation_id() -> None:
    ingest = ingest_field_evidence(
        FieldEvidenceInput(
            mission_id="mission-compound-iron",
            reported_by="instructor.viper",
            source_type=EvidenceSourceType.SITREP,
            evidence_text="Comms were delayed.",
        )
    )

    with pytest.raises(HTTPException) as exc:
        review_scenario_inject(
            ingest.recommendations[0].recommendation_id,
            ScenarioInjectApprovalRequest(
                recommendation_id="scenario-rec-mismatch",
                reviewed_by="commander.viper",
                decision=ScenarioInjectApprovalDecision.APPROVE,
                justification="mismatch should fail",
            ),
        )
    assert exc.value.status_code == 400


def test_scenario_inject_approval_blocks_decision_support_block() -> None:
    ingest = ingest_field_evidence(
        FieldEvidenceInput(
            mission_id="mission-compound-iron",
            reported_by="instructor.viper",
            source_type=EvidenceSourceType.SITREP,
            evidence_text="Comms were delayed.",
        )
    )
    recommendation = ingest.recommendations[0]
    assert recommendation.decision_support is not None
    blocked = recommendation.model_copy(
        update={
            "decision_support": recommendation.decision_support.model_copy(
                update={"reliance_guidance": RelianceGuidance.BLOCK_APPROVAL}
            )
        }
    )
    gateway_main.mission_state_store.store_recommendation(blocked)

    with pytest.raises(HTTPException) as exc:
        review_scenario_inject(
            recommendation.recommendation_id,
            ScenarioInjectApprovalRequest(
                recommendation_id=recommendation.recommendation_id,
                reviewed_by="commander.viper",
                decision=ScenarioInjectApprovalDecision.APPROVE,
                justification="Blocked guidance should fail.",
            ),
        )

    assert exc.value.status_code == 400
    assert "decision support blocks approval" in exc.value.detail


def test_scenario_inject_review_can_defer_recommendation_without_creating_inject() -> None:
    ingest = ingest_field_evidence(
        FieldEvidenceInput(
            mission_id="mission-compound-iron",
            reported_by="instructor.viper",
            source_type=EvidenceSourceType.INSTRUCTOR_OBSERVATION,
            evidence_text="Comms were delayed but instructor wants more evidence before adding friction.",
        )
    )
    recommendation = next(
        item for item in ingest.recommendations if item.recommendation_kind == RecommendationKind.RECOMMENDED_CHANGE
    )

    response = review_scenario_inject(
        recommendation.recommendation_id,
        ScenarioInjectApprovalRequest(
            recommendation_id=recommendation.recommendation_id,
            reviewed_by="commander.viper",
            decision=ScenarioInjectApprovalDecision.DEFER,
            justification="Collect another observation window before changing the scenario.",
        ),
    )

    assert response.inject_id is None
    assert response.recommendation.state == ScenarioInjectState.DEFERRED
    inject_recommendation_ids = {
        item.recommendation.recommendation_id for item in list_mission_scenario_injects("mission-compound-iron")
    }
    assert response.recommendation.recommendation_id not in inject_recommendation_ids
    persisted = next(
        item
        for item in list_mission_recommendations("mission-compound-iron")
        if item.recommendation_id == recommendation.recommendation_id
    )
    assert persisted.state == ScenarioInjectState.DEFERRED
    update_events = list_update_events(
        object_type="ScenarioInjectRecommendation",
        object_id=recommendation.recommendation_id,
    )
    assert update_events[-1].operation == ScenarioInjectApprovalDecision.DEFER.value


def test_approval_event_endpoint_returns_404_for_missing_run() -> None:
    with pytest.raises(HTTPException) as exc:
        get_coa_approval_events("planning-run-missing")
    assert exc.value.status_code == 404


def test_assignment_updates_in_memory_repository() -> None:
    response = assign_mission(
        MissionAssignmentRequest(
            mission_id="mission-compound-iron",
            soldier_ids=["soldier-viper-31-actual"],
            requested_by="system3.operator",
            justification="contract test",
        )
    )
    encoded = response["mission"].model_dump(mode="json", by_alias=True)
    assert encoded["assignedSoldierIds"] == ["soldier-viper-31-actual"]
