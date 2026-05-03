from __future__ import annotations

import pytest
from pydantic import ValidationError

from spire_deploy.agents import AgentName, AgentResult, AgentStatus, EvidenceRef, PlanningState


def test_planning_state_appends_agent_result_immutably() -> None:
    state = PlanningState(mission_id="mission-compound-iron", requested_by="system3.operator")
    result = AgentResult(
        agent_name=AgentName.MISSION_CONTEXT,
        status=AgentStatus.SUCCEEDED,
        summary="Loaded mission context.",
        output_refs=[EvidenceRef(source_type="Mission", source_id="mission-compound-iron")],
    )

    updated = state.append_result(result)

    assert state.trace == []
    assert updated.trace == [result]


def test_planning_state_builds_response_with_optional_rehearsals() -> None:
    state = PlanningState(mission_id="mission-compound-iron", requested_by="system3.operator")

    response = state.to_response(include_rehearsal_scenarios=False)

    assert response.run_id == state.run_id
    assert response.mission_id == "mission-compound-iron"
    assert response.produced_at == state.produced_at
    assert response.rehearsal_scenarios == []
    encoded = response.model_dump(mode="json", by_alias=True)
    assert encoded["runId"].startswith("planning-run-")
    assert encoded["agentTrace"] == []


def test_evidence_refs_reject_unknown_source_type() -> None:
    with pytest.raises(ValidationError):
        EvidenceRef(source_type="UnknownObject", source_id="object-1")
