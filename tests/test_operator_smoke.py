from __future__ import annotations

from spire_deploy.domain.models import (
    COAApprovalDecision,
    COAApprovalRequest,
    COAProposeRequest,
    EvidenceSourceType,
    FieldEvidenceInput,
    LessonCaptureRequest,
    MissionAssignmentRequest,
    RecommendationKind,
    ScenarioInjectApprovalDecision,
    ScenarioInjectApprovalRequest,
    TeamCalibrationCaptureRequest,
)
from spire_deploy.gateway.main import (
    app,
    assign_mission,
    capture_lesson_learned,
    frontend_index,
    get_coa_approval_events,
    get_coa_proposal,
    get_evidence_ingest,
    get_field_evidence,
    get_lesson,
    get_scenario_inject,
    foundry_status,
    ingest_field_evidence,
    list_missions,
    list_mission_lessons,
    list_mission_observations,
    list_mission_recommendations,
    list_mission_scenario_injects,
    list_mission_state_estimates,
    list_update_events,
    mission_decision_context,
    mission_team_calibration,
    mission_context,
    mission_dashboard,
    propose_coas,
    review_coa,
    review_scenario_inject,
    capture_team_calibration,
)


def test_operator_console_assets_and_full_gateway_workflow() -> None:
    routes = {route.path for route in app.routes}
    assert "/" in routes
    assert "/app" in routes
    assert "/assets" in routes
    assert "/v1/agentic/adapt" in routes
    assert "/v1/foundry/status" in routes
    assert "/v1/decision-outcomes/capture" in routes
    assert "/v1/team-calibration/capture" in routes
    assert "/v1/missions/{mission_id}/team-calibration" in routes
    assert str(frontend_index().path).endswith("index.html")
    assert foundry_status().ready is False
    assert any(mission.mission_id == "mission-compound-iron" for mission in list_missions())

    context = mission_context("mission-compound-iron")
    assigned_ids = [soldier.soldier_id for soldier in context.assigned_soldiers]
    assignment = assign_mission(
        MissionAssignmentRequest(
            mission_id="mission-compound-iron",
            soldier_ids=assigned_ids,
            requested_by="system3.operator",
            justification="Operator smoke test preserves current assignment.",
        )
    )
    assert assignment["status"] == "assigned"

    starting_dashboard = mission_dashboard("mission-compound-iron")
    assert starting_dashboard.mission_context.mission.mission_id == "mission-compound-iron"
    assert mission_decision_context("mission-compound-iron").chunks

    ingest = ingest_field_evidence(
        FieldEvidenceInput(
            mission_id="mission-compound-iron",
            reported_by="instructor.viper",
            source_type=EvidenceSourceType.INSTRUCTOR_OBSERVATION,
            evidence_text="Radio acknowledgement was garbled and delayed decision handoff slowed movement.",
        )
    )
    assert ingest.observations
    assert len(ingest.recommendations) == 3
    assert get_field_evidence(ingest.evidence_id).evidence_id == ingest.evidence_id
    assert get_evidence_ingest(ingest.evidence_id).state_estimate.state_estimate_id == ingest.state_estimate.state_estimate_id
    assert list_mission_observations("mission-compound-iron")
    assert list_mission_state_estimates("mission-compound-iron")
    assert list_mission_recommendations("mission-compound-iron")

    calibration = capture_team_calibration(
        TeamCalibrationCaptureRequest(
            mission_id="mission-compound-iron",
            team_id="team-viper-31",
            recorded_by="instructor.viper",
            observation_summary="Radio acknowledgement was garbled but the team recovered with confirmation checks.",
        )
    )
    assert calibration.latest_snapshot is not None
    assert mission_team_calibration("mission-compound-iron", team_id="team-viper-31").signals

    recommendation = next(
        item for item in ingest.recommendations if item.recommendation_kind == RecommendationKind.RECOMMENDED_CHANGE
    )
    approval = review_scenario_inject(
        recommendation.recommendation_id,
        ScenarioInjectApprovalRequest(
            recommendation_id=recommendation.recommendation_id,
            reviewed_by="commander.viper",
            decision=ScenarioInjectApprovalDecision.APPROVE,
            justification="Approved by operator smoke test.",
        ),
    )
    assert approval.inject_id is not None
    inject_record = get_scenario_inject(approval.inject_id)
    assert inject_record.inject_id == approval.inject_id
    assert inject_record.recommendation.recommendation_id == recommendation.recommendation_id
    assert any(item.inject_id == approval.inject_id for item in list_mission_scenario_injects("mission-compound-iron"))

    lesson = capture_lesson_learned(
        LessonCaptureRequest(
            mission_id="mission-compound-iron",
            approved_inject_id=approval.inject_id,
            recorded_by="instructor.viper",
            aar_note="Team recovered comms discipline after explicit confirmation checks.",
        )
    )
    assert get_lesson(lesson.lesson.lesson_id).lesson.lesson_id == lesson.lesson.lesson_id
    assert any(item.lesson.lesson_id == lesson.lesson.lesson_id for item in list_mission_lessons("mission-compound-iron"))

    proposal = propose_coas(
        COAProposeRequest(
            mission_id="mission-compound-iron",
            requested_by="system3.operator",
            include_rehearsal_scenarios=True,
        )
    )
    assert len(proposal.coas) == 3
    assert len(proposal.rehearsal_scenarios) == 3
    selected_coa = proposal.coas[0]
    coa_review = review_coa(
        proposal.run_id,
        COAApprovalRequest(
            coa_id=selected_coa.coa_id,
            reviewed_by="commander.viper",
            decision=COAApprovalDecision.APPROVE,
            justification="Approved by operator smoke test.",
        ),
    )
    assert coa_review.coa.coa_id == selected_coa.coa_id
    assert get_coa_proposal(proposal.run_id).run_id == proposal.run_id
    assert get_coa_approval_events(proposal.run_id)
    assert list_update_events()

    final_dashboard = mission_dashboard("mission-compound-iron")
    assert any(item.inject_id == approval.inject_id for item in final_dashboard.approved_injects)
    assert any(item.lesson.lesson_id == lesson.lesson.lesson_id for item in final_dashboard.lessons)
    assert final_dashboard.latest_team_calibration is not None
