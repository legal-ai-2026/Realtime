from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def to_camel(value: str) -> str:
    parts = value.split("_")
    return parts[0] + "".join(part.capitalize() for part in parts[1:])


class System3Model(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, alias_generator=to_camel)


class ClassificationMarking(StrEnum):
    UNCLASSIFIED = "UNCLASSIFIED"
    CUI = "CUI"
    FOUO = "FOUO"


class ROEStatus(StrEnum):
    COMPLIANT = "Compliant"
    NEEDS_REVIEW = "NeedsReview"
    VIOLATION = "Violation"


class COAState(StrEnum):
    DRAFT = "Draft"
    PROPOSED = "Proposed"
    APPROVED = "Approved"
    REJECTED = "Rejected"


class LessonCategory(StrEnum):
    COMMUNICATIONS = "Communications"
    LOGISTICS = "Logistics"
    INTELLIGENCE = "Intelligence"
    MANEUVER = "Maneuver"
    MEDICAL = "Medical"


class LessonSeverity(StrEnum):
    LOW = "Low"
    MEDIUM = "Medium"
    HIGH = "High"


class InsertionOption(StrEnum):
    GROUND_CONVOY = "GroundConvoy"
    AIR_ASSAULT = "AirAssault"
    DISMOUNTED_PATROL = "DismountedPatrol"
    WATERBORNE = "Waterborne"


class SourceRef(System3Model):
    source_system: str = Field(min_length=1)
    object_type: str = Field(min_length=1)
    object_id: str = Field(min_length=1)
    locator: str = Field(min_length=1)
    role: str | None = None
    record_version: int | None = Field(default=None, ge=1)
    record_hash: str | None = None
    source_hash: str | None = None
    field_path: str | None = None


class Soldier(System3Model):
    soldier_id: str = Field(pattern=r"^soldier-[a-z0-9-]+$")
    display_name: str
    rank: str
    role: str
    unit_id: str
    qualifications: list[str] = Field(default_factory=list)
    classification_marking: ClassificationMarking = ClassificationMarking.UNCLASSIFIED


class Unit(System3Model):
    unit_id: str
    name: str
    echelon: str
    classification_marking: ClassificationMarking = ClassificationMarking.UNCLASSIFIED


class MissionPhase(System3Model):
    phase_id: str
    name: str
    sequence: int = Field(ge=1)
    objective: str
    start_offset_minutes: int = Field(ge=0)
    duration_minutes: int = Field(gt=0)


class TerrainFeature(System3Model):
    feature_id: str
    name: str
    feature_type: str
    grid: str
    tactical_note: str
    classification_marking: ClassificationMarking = ClassificationMarking.UNCLASSIFIED


class Mission(System3Model):
    mission_id: str
    name: str
    unit_id: str
    objective: str
    area_of_operations: str
    classification_ceiling: ClassificationMarking = ClassificationMarking.CUI
    phases: list[MissionPhase]
    assigned_soldier_ids: list[str]
    roe_rule_ids: list[str]
    intel_report_ids: list[str]
    terrain_feature_ids: list[str] = Field(default_factory=list)


class EnemyEntity(System3Model):
    enemy_id: str
    name: str
    disposition: str
    assessed_strength: str
    last_observed_grid: str
    classification_marking: ClassificationMarking = ClassificationMarking.CUI


class EnemyPattern(System3Model):
    pattern_id: str
    title: str
    summary: str
    confidence: float = Field(ge=0, le=1)
    cited_intel_report_ids: list[str]
    enemy_ids: list[str] = Field(default_factory=list)
    classification_marking: ClassificationMarking = ClassificationMarking.CUI


class IntelReport(System3Model):
    report_id: str
    title: str
    summary: str
    observed_at: datetime
    source_type: Literal["SyntheticSIGINT", "SyntheticHUMINT", "SyntheticUAS"]
    classification_marking: ClassificationMarking = ClassificationMarking.CUI


class ROERule(System3Model):
    roe_rule_id: str
    title: str
    text: str
    prohibits: list[str] = Field(default_factory=list)
    requires_human_approval: bool = True
    classification_marking: ClassificationMarking = ClassificationMarking.UNCLASSIFIED


class COA(System3Model):
    coa_id: str
    mission_id: str
    title: str
    insertion_option: InsertionOption
    summary: str
    key_decision_moments: list[str] = Field(min_length=3, max_length=3)
    cited_roe_rule_ids: list[str]
    cited_intel_report_ids: list[str]
    risk_score: float = Field(ge=0, le=1)
    roe_status: ROEStatus
    state: COAState = COAState.DRAFT
    classification_marking: ClassificationMarking = ClassificationMarking.CUI
    source_refs: list[SourceRef] = Field(default_factory=list)

    @model_validator(mode="after")
    def violation_cannot_be_approved(self) -> "COA":
        if self.roe_status == ROEStatus.VIOLATION and self.state == COAState.APPROVED:
            raise ValueError("ROE violations cannot be approved")
        return self


class RehearsalScenario(System3Model):
    scenario_id: str
    mission_id: str
    title: str
    insertion_option: InsertionOption
    narrative: str
    key_decision_moments: list[str] = Field(min_length=3, max_length=3)
    cited_pattern_ids: list[str]
    cited_roe_rule_ids: list[str]
    classification_marking: ClassificationMarking = ClassificationMarking.CUI
    source_refs: list[SourceRef] = Field(default_factory=list)


class LessonLearned(System3Model):
    lesson_id: str
    mission_id: str
    category: LessonCategory
    severity: LessonSeverity
    observation: str
    recommendation: str
    source_event_id: str
    classification_marking: ClassificationMarking = ClassificationMarking.UNCLASSIFIED


class MissionContextResponse(System3Model):
    mission: Mission
    unit: Unit
    assigned_soldiers: list[Soldier]
    intel_reports: list[IntelReport]
    enemy_patterns: list[EnemyPattern]
    roe_rules: list[ROERule]
    terrain_features: list[TerrainFeature] = Field(default_factory=list)


class MissionAssignmentRequest(System3Model):
    mission_id: str
    soldier_ids: list[str] = Field(min_length=1)
    requested_by: str
    justification: str


class COAProposeRequest(System3Model):
    mission_id: str
    requested_by: str
    include_rehearsal_scenarios: bool = True
    source_refs: list[SourceRef] = Field(default_factory=list)


class COAApprovalDecision(StrEnum):
    APPROVE = "Approve"
    REJECT = "Reject"


class COAApprovalRequest(System3Model):
    coa_id: str
    reviewed_by: str
    decision: COAApprovalDecision
    justification: str = Field(min_length=1)


class COAApprovalResponse(System3Model):
    run_id: str
    coa: COA
    reviewed_by: str
    decision: COAApprovalDecision
    justification: str


class LessonsLearnedBatch(System3Model):
    batch_id: str
    mission_id: str
    produced_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    lessons: list[LessonLearned]


class DeploymentOutcomesBatch(System3Model):
    batch_id: str
    mission_id: str
    produced_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    outcomes: list[dict[str, str | float | int | bool]]

    @field_validator("outcomes")
    @classmethod
    def outcomes_are_not_empty(cls, value: list[dict[str, str | float | int | bool]]):
        if not value:
            raise ValueError("outcomes must not be empty")
        return value
