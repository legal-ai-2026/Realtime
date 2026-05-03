from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum
from typing import Any, Literal
from uuid import uuid4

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
    run_id: str = Field(default_factory=lambda: f"planning-run-{uuid4()}")
    mission_id: str
    requested_by: str
    produced_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    context: MissionContextResponse | None = None
    selected_enemy_patterns: list[EnemyPattern] = Field(default_factory=list)
    rehearsal_scenarios: list[RehearsalScenario] = Field(default_factory=list)
    coas: list[COA] = Field(default_factory=list)
    trace: list[AgentResult] = Field(default_factory=list)

    def append_result(self, result: AgentResult, **updates: Any) -> "PlanningState":
        return self.model_copy(update={**updates, "trace": [*self.trace, result]})

    def to_response(self, include_rehearsal_scenarios: bool = True) -> "COAProposalResponse":
        return COAProposalResponse(
            run_id=self.run_id,
            mission_id=self.mission_id,
            produced_at=self.produced_at,
            coas=self.coas,
            rehearsal_scenarios=self.rehearsal_scenarios if include_rehearsal_scenarios else [],
            agent_trace=self.trace,
        )


class COAProposalResponse(System3Model):
    run_id: str
    mission_id: str
    produced_at: datetime
    coas: list[COA]
    rehearsal_scenarios: list[RehearsalScenario] = Field(default_factory=list)
    agent_trace: list[AgentResult] = Field(default_factory=list)
