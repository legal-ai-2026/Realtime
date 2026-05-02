from __future__ import annotations

import pytest

from spire_deploy.agents import AgentName, MissionNotFoundError, PlanningOrchestrator
from spire_deploy.domain.models import COAProposeRequest
from spire_deploy.domain.repository import SyntheticRepository


def test_planning_orchestrator_runs_ordered_agent_trace() -> None:
    orchestrator = PlanningOrchestrator(SyntheticRepository())

    state = orchestrator.propose_coas(
        COAProposeRequest(mission_id="mission-compound-iron", requested_by="system3.operator")
    )

    assert [result.agent_name for result in state.trace] == [
        AgentName.MISSION_CONTEXT,
        AgentName.ENEMY_PATTERN_MINER,
        AgentName.SCENARIO_GENERATOR,
        AgentName.COA_CRITIC,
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
