from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum
from typing import Any, Literal
from uuid import uuid4

from pydantic import Field

from ..domain.models import (
    COA,
    COAApprovalDecision,
    EnemyPattern,
    MissionContextResponse,
    RehearsalScenario,
    SourceRef,
    System3Model,
)
from ..domain.provenance import context_source_refs, dedupe_source_refs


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
    source_refs: list[SourceRef] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    metrics: dict[str, int | float | str | bool] = Field(default_factory=dict)


class PlanningState(System3Model):
    run_id: str = Field(default_factory=lambda: f"planning-run-{uuid4()}")
    mission_id: str
    requested_by: str
    produced_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    external_source_refs: list[SourceRef] = Field(default_factory=list)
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
            source_refs=self.collect_source_refs(),
            agent_trace=self.trace,
        )

    def collect_source_refs(self) -> list[SourceRef]:
        refs = [*self.external_source_refs]
        if self.context is not None:
            refs.extend(context_source_refs(self.context))
        for scenario in self.rehearsal_scenarios:
            refs.extend(scenario.source_refs)
        for coa in self.coas:
            refs.extend(coa.source_refs)
        return dedupe_source_refs(refs)


class COAProposalResponse(System3Model):
    run_id: str
    mission_id: str
    produced_at: datetime
    coas: list[COA]
    rehearsal_scenarios: list[RehearsalScenario] = Field(default_factory=list)
    source_refs: list[SourceRef] = Field(default_factory=list)
    agent_trace: list[AgentResult] = Field(default_factory=list)


class COAApprovalEvent(System3Model):
    event_id: str = Field(default_factory=lambda: f"approval-{uuid4()}")
    run_id: str
    coa_id: str
    reviewed_by: str
    decision: COAApprovalDecision
    justification: str
    source_refs: list[SourceRef] = Field(default_factory=list)
    occurred_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    payload: dict[str, str | int | float | bool | None] = Field(default_factory=dict)


class PlanningUpdateEvent(System3Model):
    update_id: str = Field(default_factory=lambda: f"update-{uuid4()}")
    app_id: str = "system3"
    actor_id: str
    object_type: str
    object_id: str
    operation: str
    source_refs: list[SourceRef] = Field(default_factory=list)
    reason: str
    occurred_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    payload: dict[str, str | int | float | bool | None] = Field(default_factory=dict)
