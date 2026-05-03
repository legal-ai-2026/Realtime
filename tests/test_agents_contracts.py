from __future__ import annotations

import pytest
from pydantic import ValidationError

from spire_deploy.agents import AgentName, AgentResult, AgentStatus, EvidenceRef, PlanningState
from spire_deploy.domain import SourceRef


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
    upstream_ref = SourceRef(
        source_system="system1",
        object_type="Recommendation",
        object_id="rec-1",
        locator="postgres://ranger_runs/run-1#record.recommendations[0]",
        role="upstream_recommendation",
    )
    state = PlanningState(
        mission_id="mission-compound-iron",
        requested_by="system3.operator",
        external_source_refs=[upstream_ref],
    )

    response = state.to_response(include_rehearsal_scenarios=False)

    assert response.run_id == state.run_id
    assert response.mission_id == "mission-compound-iron"
    assert response.produced_at == state.produced_at
    assert response.rehearsal_scenarios == []
    encoded = response.model_dump(mode="json", by_alias=True)
    assert encoded["runId"].startswith("planning-run-")
    assert encoded["agentTrace"] == []
    assert encoded["sourceRefs"][0]["sourceSystem"] == "system1"


def test_evidence_refs_reject_unknown_source_type() -> None:
    with pytest.raises(ValidationError):
        EvidenceRef(source_type="UnknownObject", source_id="object-1")
