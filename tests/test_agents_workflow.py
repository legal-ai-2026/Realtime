from __future__ import annotations

import pytest

from spire_deploy.agents import AgentName, MissionNotFoundError, PlanningGuardAgent, PlanningGuardrailError, PlanningOrchestrator
from spire_deploy.agents.contracts import PlanningState
from spire_deploy.domain.models import COA, COAProposeRequest, ClassificationMarking, InsertionOption, ROEStatus, SourceRef
from spire_deploy.domain.repository import SyntheticRepository


def test_planning_orchestrator_runs_ordered_agent_trace() -> None:
    orchestrator = PlanningOrchestrator(SyntheticRepository())

    state = orchestrator.propose_coas(
        COAProposeRequest(mission_id="mission-compound-iron", requested_by="system3.operator")
    )

    assert state.run_id.startswith("planning-run-")
    assert state.produced_at.tzinfo is not None
    assert [result.agent_name for result in state.trace] == [
        AgentName.MISSION_CONTEXT,
        AgentName.ENEMY_PATTERN_MINER,
        AgentName.SCENARIO_GENERATOR,
        AgentName.COA_CRITIC,
        AgentName.PLANNING_GUARD,
    ]
    assert len(state.selected_enemy_patterns) == 2
    assert len(state.rehearsal_scenarios) == 3
    assert len(state.coas) == 3
    assert all(coa.source_refs for coa in state.coas)
    assert all(scenario.source_refs for scenario in state.rehearsal_scenarios)
    assert {coa.insertion_option for coa in state.coas} == {
        scenario.insertion_option for scenario in state.rehearsal_scenarios
    }


def test_planning_orchestrator_preserves_upstream_source_refs() -> None:
    orchestrator = PlanningOrchestrator(SyntheticRepository())
    upstream_ref = SourceRef(
        source_system="system2",
        object_type="AgentRun",
        object_id="system2-run-1",
        locator="postgres://system2_agent_runs/system2-run-1#recommendation",
        role="roster_recommendation",
        source_hash="sha256:system2-run-1",
    )

    state = orchestrator.propose_coas(
        COAProposeRequest(
            mission_id="mission-compound-iron",
            requested_by="system3.operator",
            source_refs=[upstream_ref],
        )
    )

    assert upstream_ref in state.collect_source_refs()
    assert all(upstream_ref in coa.source_refs for coa in state.coas)
    assert any(upstream_ref in result.source_refs for result in state.trace)


def test_planning_orchestrator_reports_missing_mission() -> None:
    orchestrator = PlanningOrchestrator(SyntheticRepository())

    with pytest.raises(MissionNotFoundError, match="mission-missing"):
        orchestrator.propose_coas(COAProposeRequest(mission_id="mission-missing", requested_by="system3.operator"))


def test_planning_guard_blocks_classification_ceiling_overrun() -> None:
    context = SyntheticRepository().mission_context("mission-compound-iron")
    assert context is not None
    limited_mission = context.mission.model_copy(update={"classification_ceiling": ClassificationMarking.UNCLASSIFIED})
    state = PlanningState(
        mission_id="mission-compound-iron",
        requested_by="system3.operator",
        context=context.model_copy(update={"mission": limited_mission}),
        coas=[
            COA(
                coa_id="coa-test-overrun",
                mission_id="mission-compound-iron",
                title="Overrun",
                insertion_option=InsertionOption.GROUND_CONVOY,
                summary="requires approval before effects escalation",
                key_decision_moments=["one", "two", "three"],
                cited_roe_rule_ids=limited_mission.roe_rule_ids,
                cited_intel_report_ids=limited_mission.intel_report_ids,
                risk_score=0.5,
                roe_status=ROEStatus.NEEDS_REVIEW,
                classification_marking=ClassificationMarking.CUI,
            )
        ],
    )

    with pytest.raises(PlanningGuardrailError, match="classification ceiling"):
        PlanningGuardAgent().run(state)


def test_planning_guard_blocks_outputs_without_source_refs() -> None:
    context = SyntheticRepository().mission_context("mission-compound-iron")
    assert context is not None
    state = PlanningState(
        mission_id="mission-compound-iron",
        requested_by="system3.operator",
        context=context,
        coas=[
            COA(
                coa_id="coa-test-without-source-refs",
                mission_id="mission-compound-iron",
                title="Missing Source Refs",
                insertion_option=InsertionOption.GROUND_CONVOY,
                summary="requires approval before effects escalation",
                key_decision_moments=["one", "two", "three"],
                cited_roe_rule_ids=context.mission.roe_rule_ids,
                cited_intel_report_ids=context.mission.intel_report_ids,
                risk_score=0.5,
                roe_status=ROEStatus.NEEDS_REVIEW,
            )
        ],
    )

    with pytest.raises(PlanningGuardrailError, match="source references"):
        PlanningGuardAgent().run(state)
