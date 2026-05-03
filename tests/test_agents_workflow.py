from __future__ import annotations

import pytest

from spire_deploy.agents import AgentName, MissionNotFoundError, PlanningGuardAgent, PlanningGuardrailError, PlanningOrchestrator
from spire_deploy.agents.contracts import PlanningState
from spire_deploy.domain.models import COA, COAProposeRequest, ClassificationMarking, InsertionOption, ROEStatus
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
    assert {coa.insertion_option for coa in state.coas} == {
        scenario.insertion_option for scenario in state.rehearsal_scenarios
    }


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
