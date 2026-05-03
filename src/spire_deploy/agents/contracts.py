from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal

from pydantic import Field

from ..domain.models import COA, EnemyPattern, MissionContextResponse, RehearsalScenario, System3Model


class AgentName(StrEnum):
    MISSION_CONTEXT = "MissionContextAgent"
    ENEMY_PATTERN_MINER = "EnemyPatternMinerAgent"
    SCENARIO_GENERATOR = "ScenarioGeneratorAgent"
    COA_CRITIC = "COACriticAgent"
    PLANNING_GUARD = "PlanningGuardAgent"


class AgentStatus(StrEnum):
    SUCCEEDED = "Succeeded"
    SKIPPED = "Skipped"
    FAILED = "Failed"


class EvidenceRef(System3Model):
    source_type: Literal[
        "Mission",
        "MissionPhase",
        "Soldier",
        "Unit",
        "IntelReport",
        "EnemyPattern",
        "ROERule",
        "TerrainFeature",
        "COA",
        "RehearsalScenario",
    ]
    source_id: str
    note: str | None = None


class AgentResult(System3Model):
    agent_name: AgentName
    status: AgentStatus
    summary: str
    input_refs: list[EvidenceRef] = Field(default_factory=list)
    output_refs: list[EvidenceRef] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    metrics: dict[str, int | float | str | bool] = Field(default_factory=dict)


class PlanningState(System3Model):
    mission_id: str
    requested_by: str
    context: MissionContextResponse | None = None
    selected_enemy_patterns: list[EnemyPattern] = Field(default_factory=list)
    rehearsal_scenarios: list[RehearsalScenario] = Field(default_factory=list)
    coas: list[COA] = Field(default_factory=list)
    trace: list[AgentResult] = Field(default_factory=list)

    def append_result(self, result: AgentResult, **updates: Any) -> "PlanningState":
        return self.model_copy(update={**updates, "trace": [*self.trace, result]})

    def to_response(self, include_rehearsal_scenarios: bool = True) -> "COAProposalResponse":
        return COAProposalResponse(
            mission_id=self.mission_id,
            coas=self.coas,
            rehearsal_scenarios=self.rehearsal_scenarios if include_rehearsal_scenarios else [],
            agent_trace=self.trace,
        )


class COAProposalResponse(System3Model):
    mission_id: str
    coas: list[COA]
    rehearsal_scenarios: list[RehearsalScenario] = Field(default_factory=list)
    agent_trace: list[AgentResult] = Field(default_factory=list)
