from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum
from typing import Literal
from uuid import uuid4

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


class EvidenceSourceType(StrEnum):
    VOICE_NOTE = "VoiceNote"
    SITREP = "SITREP"
    AAR_NOTE = "AARNote"
    CHECKLIST = "Checklist"
    TELEMETRY = "Telemetry"
    WEATHER = "Weather"
    INSTRUCTOR_OBSERVATION = "InstructorObservation"


class ObservationType(StrEnum):
    COMMUNICATIONS = "Communications"
    NAVIGATION = "Navigation"
    FATIGUE = "Fatigue"
    LEADERSHIP = "Leadership"
    TEMPO = "Tempo"
    SAFETY = "Safety"
    WEATHER = "Weather"
    TASK_PERFORMANCE = "TaskPerformance"


class StateDimension(StrEnum):
    FATIGUE_LOAD = "FatigueLoad"
    COMMUNICATION_DEGRADATION = "CommunicationDegradation"
    SITUATIONAL_CONFUSION = "SituationalConfusion"
    LEADERSHIP_STRESS = "LeadershipStress"
    TEMPO_LOSS = "TempoLoss"
    SAFETY_MARGIN_RISK = "SafetyMarginRisk"


class ScenarioFamily(StrEnum):
    COMMUNICATIONS_LOSS = "CommunicationsLoss"
    MISLEADING_INTELLIGENCE = "MisleadingIntelligence"
    DEGRADED_MOBILITY = "DegradedMobility"
    WEATHER_DETERIORATION = "WeatherDeterioration"
    TIME_COMPRESSION = "TimeCompression"
    CASUALTY_FRICTION = "CasualtyFriction"
    ROLE_AMBIGUITY = "RoleAmbiguity"
    LOGISTICS_SHORTFALL = "LogisticsShortfall"
    HOLD_CURRENT_STATE = "HoldCurrentState"


class RecommendationKind(StrEnum):
    RECOMMENDED_CHANGE = "RecommendedChange"
    SAFER_FALLBACK = "SaferFallback"
    HOLD_CURRENT_STATE = "HoldCurrentState"


class ScenarioInjectState(StrEnum):
    PROPOSED = "Proposed"
    APPROVED = "Approved"
    REJECTED = "Rejected"
    DEFERRED = "Deferred"


class COAApprovalDecision(StrEnum):
    APPROVE = "Approve"
    REJECT = "Reject"


class ScenarioInjectApprovalDecision(StrEnum):
    APPROVE = "Approve"
    REJECT = "Reject"
    DEFER = "Defer"


class AgenticAuditDecision(StrEnum):
    PASS = "PASS"
    WARN = "WARN"
    BLOCK = "BLOCK"


class RelianceGuidance(StrEnum):
    PROCEED_WITH_REVIEW = "ProceedWithReview"
    PREFER_FALLBACK = "PreferFallback"
    COLLECT_MORE_EVIDENCE = "CollectMoreEvidence"
    BLOCK_APPROVAL = "BlockApproval"


class CalibrationBand(StrEnum):
    LOW = "Low"
    MEDIUM = "Medium"
    HIGH = "High"


class DecisionReversibility(StrEnum):
    REVERSIBLE = "Reversible"
    PARTIALLY_REVERSIBLE = "PartiallyReversible"
    IRREVERSIBLE = "Irreversible"


class DecisionOutcomeCalibration(StrEnum):
    WELL_CALIBRATED = "WellCalibrated"
    OVERESTIMATED = "Overestimated"
    UNDERESTIMATED = "Underestimated"
    INCONCLUSIVE = "Inconclusive"


class TeamCalibrationDimension(StrEnum):
    COMMUNICATION_DISCIPLINE = "CommunicationDiscipline"
    LEADER_HANDOFF = "LeaderHandoff"
    TEMPO_MANAGEMENT = "TempoManagement"
    INFORMATION_SYNTHESIS = "InformationSynthesis"
    ROLE_CLARITY = "RoleClarity"
    SAFETY_DISCIPLINE = "SafetyDiscipline"
    RECOVERY_AFTER_FRICTION = "RecoveryAfterFriction"


class TeamCalibrationTrend(StrEnum):
    IMPROVING = "Improving"
    STABLE = "Stable"
    DEGRADING = "Degrading"
    INSUFFICIENT_EVIDENCE = "InsufficientEvidence"


class TeamCalibrationGuidance(StrEnum):
    INCREASE_AFTER_REVIEW = "IncreaseAfterReview"
    HOLD_CURRENT_PRESSURE = "HoldCurrentPressure"
    REDUCE_PRESSURE = "ReducePressure"
    COLLECT_MORE_EVIDENCE = "CollectMoreEvidence"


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


class PolicyCheck(System3Model):
    name: str = Field(min_length=1)
    passed: bool
    detail: str = Field(min_length=1)


class DecisionFrame(System3Model):
    decision_id: str = Field(default_factory=lambda: f"decision-{uuid4()}")
    decision_point: str = Field(min_length=1)
    actor: str = Field(min_length=1)
    objectives: list[str] = Field(min_length=1)
    constraints: list[str] = Field(default_factory=list)
    stakeholders: list[str] = Field(min_length=1)
    reversibility: DecisionReversibility
    error_cost_notes: str = Field(min_length=1)
    classification_marking: ClassificationMarking = ClassificationMarking.UNCLASSIFIED


class DecisionUtility(System3Model):
    decision_id: str = Field(default_factory=lambda: f"decision-{uuid4()}")
    expected_benefit: float = Field(ge=0, le=1)
    expected_harm: float = Field(ge=0, le=1)
    confidence_penalty: float = Field(ge=0, le=1)
    safety_penalty: float = Field(ge=0, le=1)
    policy_penalty: float = Field(ge=0, le=1)
    net_utility: float = Field(ge=-1, le=1)
    rationale: str = Field(min_length=1)
    classification_marking: ClassificationMarking = ClassificationMarking.UNCLASSIFIED


class DecisionSupportAssessment(System3Model):
    decision_id: str = Field(default_factory=lambda: f"decision-{uuid4()}")
    uncertainty: float = Field(ge=0, le=1)
    calibration_band: CalibrationBand
    reliance_guidance: RelianceGuidance
    value_of_information: str = Field(min_length=1)
    warnings: list[str] = Field(default_factory=list)
    classification_marking: ClassificationMarking = ClassificationMarking.UNCLASSIFIED


class FieldEvidenceInput(System3Model):
    mission_id: str
    reported_by: str = Field(min_length=1)
    evidence_text: str = Field(min_length=1, max_length=20_000)
    source_type: EvidenceSourceType
    observed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    source_refs: list[SourceRef] = Field(default_factory=list)
    classification_marking: ClassificationMarking = ClassificationMarking.UNCLASSIFIED


class FieldEvidence(System3Model):
    evidence_id: str
    mission_id: str
    reported_by: str = Field(min_length=1)
    evidence_text: str = Field(min_length=1, max_length=20_000)
    source_type: EvidenceSourceType
    observed_at: datetime
    source_refs: list[SourceRef] = Field(default_factory=list)
    classification_marking: ClassificationMarking = ClassificationMarking.UNCLASSIFIED


class Observation(System3Model):
    observation_id: str = Field(default_factory=lambda: f"observation-{uuid4()}")
    mission_id: str
    observation_type: ObservationType
    summary: str = Field(min_length=1)
    confidence: float = Field(ge=0, le=1)
    source_refs: list[SourceRef] = Field(min_length=1)
    classification_marking: ClassificationMarking = ClassificationMarking.UNCLASSIFIED


class StateMetric(System3Model):
    dimension: StateDimension
    score: float = Field(ge=0, le=1)
    confidence: float = Field(ge=0, le=1)
    rationale: str = Field(min_length=1)
    source_refs: list[SourceRef] = Field(default_factory=list)


class MissionStateEstimate(System3Model):
    state_estimate_id: str = Field(default_factory=lambda: f"state-estimate-{uuid4()}")
    mission_id: str
    produced_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    metrics: list[StateMetric] = Field(min_length=1)
    source_refs: list[SourceRef] = Field(default_factory=list)
    classification_marking: ClassificationMarking = ClassificationMarking.UNCLASSIFIED


class EvidenceBundle(System3Model):
    observation_ids: list[str] = Field(min_length=1)
    state_estimate_id: str
    source_refs: list[SourceRef] = Field(min_length=1)
    uncertainty: float = Field(ge=0, le=1)
    policy_checks: list[PolicyCheck] = Field(min_length=1)


class ScenarioInjectRecommendation(System3Model):
    recommendation_id: str = Field(default_factory=lambda: f"scenario-rec-{uuid4()}")
    mission_id: str
    title: str = Field(min_length=1)
    scenario_family: ScenarioFamily
    recommendation_kind: RecommendationKind
    training_objective: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    expected_learning_value: float = Field(ge=0, le=1)
    safety_risk: float = Field(ge=0, le=1)
    confidence: float = Field(ge=0, le=1)
    state: ScenarioInjectState = ScenarioInjectState.PROPOSED
    evidence_bundle: EvidenceBundle
    decision_frame: DecisionFrame | None = None
    utility: DecisionUtility | None = None
    decision_support: DecisionSupportAssessment | None = None
    source_refs: list[SourceRef] = Field(min_length=1)
    classification_marking: ClassificationMarking = ClassificationMarking.UNCLASSIFIED

    @model_validator(mode="after")
    def proposed_injects_need_passing_policy_checks(self) -> "ScenarioInjectRecommendation":
        if self.state == ScenarioInjectState.APPROVED:
            failed = [check.name for check in self.evidence_bundle.policy_checks if not check.passed]
            if failed:
                raise ValueError(f"approved scenario inject has failed policy checks: {', '.join(failed)}")
        return self


class EvidenceIngestResponse(System3Model):
    evidence_id: str
    mission_id: str
    observations: list[Observation]
    state_estimate: MissionStateEstimate
    recommendations: list[ScenarioInjectRecommendation]


class ScenarioInjectApprovalRequest(System3Model):
    recommendation_id: str
    reviewed_by: str = Field(min_length=1)
    decision: ScenarioInjectApprovalDecision
    justification: str = Field(min_length=1)


class ScenarioInjectApprovalResponse(System3Model):
    inject_id: str | None = None
    recommendation: ScenarioInjectRecommendation
    reviewed_by: str
    decision: ScenarioInjectApprovalDecision
    justification: str


class ScenarioInjectRecord(System3Model):
    inject_id: str
    recommendation: ScenarioInjectRecommendation


class LessonCaptureRequest(System3Model):
    mission_id: str
    approved_inject_id: str
    recorded_by: str = Field(min_length=1)
    aar_note: str = Field(min_length=1, max_length=20_000)
    classification_marking: ClassificationMarking = ClassificationMarking.UNCLASSIFIED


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
    decision_frame: DecisionFrame | None = None
    utility: DecisionUtility | None = None
    decision_support: DecisionSupportAssessment | None = None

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


class LessonCaptureResponse(System3Model):
    lesson: LessonLearned
    source_refs: list[SourceRef]


class TeamCalibrationCaptureRequest(System3Model):
    mission_id: str
    team_id: str = Field(min_length=1)
    recorded_by: str = Field(min_length=1)
    observation_summary: str = Field(min_length=1, max_length=20_000)
    observed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    source_refs: list[SourceRef] = Field(default_factory=list)
    classification_marking: ClassificationMarking = ClassificationMarking.UNCLASSIFIED


class TeamCalibrationSignal(System3Model):
    signal_id: str = Field(default_factory=lambda: f"team-cal-signal-{uuid4()}")
    mission_id: str
    team_id: str = Field(min_length=1)
    dimension: TeamCalibrationDimension
    score: float = Field(ge=0, le=1)
    confidence: float = Field(ge=0, le=1)
    summary: str = Field(min_length=1)
    observed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    source_refs: list[SourceRef] = Field(default_factory=list)
    classification_marking: ClassificationMarking = ClassificationMarking.UNCLASSIFIED


class TeamCalibrationMetric(System3Model):
    dimension: TeamCalibrationDimension
    score: float = Field(ge=0, le=1)
    confidence: float = Field(ge=0, le=1)
    signal_count: int = Field(ge=1)
    trend: TeamCalibrationTrend
    rationale: str = Field(min_length=1)


class TeamCalibrationSnapshot(System3Model):
    snapshot_id: str = Field(default_factory=lambda: f"team-cal-snapshot-{uuid4()}")
    mission_id: str
    team_id: str = Field(min_length=1)
    produced_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    metrics: list[TeamCalibrationMetric] = Field(min_length=1)
    pressure_guidance: TeamCalibrationGuidance
    recommended_next_observation: str = Field(min_length=1)
    source_refs: list[SourceRef] = Field(default_factory=list)
    classification_marking: ClassificationMarking = ClassificationMarking.UNCLASSIFIED


class TeamCalibrationReport(System3Model):
    mission_id: str
    team_id: str = Field(min_length=1)
    latest_snapshot: TeamCalibrationSnapshot | None = None
    signals: list[TeamCalibrationSignal] = Field(default_factory=list)
    source_refs: list[SourceRef] = Field(default_factory=list)


class MissionContextResponse(System3Model):
    mission: Mission
    unit: Unit
    assigned_soldiers: list[Soldier]
    intel_reports: list[IntelReport]
    enemy_patterns: list[EnemyPattern]
    roe_rules: list[ROERule]
    terrain_features: list[TerrainFeature] = Field(default_factory=list)


class MissionDashboardResponse(System3Model):
    mission_context: MissionContextResponse
    latest_state: MissionStateEstimate | None = None
    observations: list[Observation] = Field(default_factory=list)
    state_history: list[MissionStateEstimate] = Field(default_factory=list)
    recommendations: list[ScenarioInjectRecommendation] = Field(default_factory=list)
    approved_injects: list[ScenarioInjectRecord] = Field(default_factory=list)
    lessons: list[LessonCaptureResponse] = Field(default_factory=list)
    latest_team_calibration: TeamCalibrationSnapshot | None = None


class RetrievedContextChunk(System3Model):
    chunk_id: str
    mission_id: str
    title: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    source_type: str = Field(min_length=1)
    relevance_score: float = Field(ge=0, le=1)
    source_refs: list[SourceRef] = Field(min_length=1)
    classification_marking: ClassificationMarking = ClassificationMarking.UNCLASSIFIED


class DecisionContextResponse(System3Model):
    mission_id: str
    chunks: list[RetrievedContextChunk] = Field(default_factory=list)
    source_refs: list[SourceRef] = Field(default_factory=list)
    retrieval_modes: list[str] = Field(default_factory=list)
    uses_vector_index: bool = False
    uses_graph_context: bool = False


class FoundryConnectionStatus(System3Model):
    configured: bool
    ready: bool
    hostname: str | None = None
    osdk_module: str | None = None
    auth_mode: str | None = None
    write_mode: str = "disabled"
    action_api_names: list[str] = Field(default_factory=list)
    detail: str


class FoundryActionInvocation(System3Model):
    invocation_id: str = Field(default_factory=lambda: f"foundry-action-{uuid4()}")
    action_api_name: str
    mode: Literal["disabled", "best_effort", "required"]
    attempted: bool
    succeeded: bool | None = None
    detail: str


ScalarValue = str | int | float | bool | None
ParameterValue = ScalarValue | list[ScalarValue]


class AgenticAdaptationRequest(System3Model):
    mission_id: str
    requested_by: str = Field(min_length=1)
    student_id: str | None = None
    voice_transcript: str | None = Field(default=None, max_length=20_000)
    ocr_text: str | None = Field(default=None, max_length=20_000)
    instructor_notes: str | None = Field(default=None, max_length=20_000)
    mission_metadata: dict[str, ScalarValue] = Field(default_factory=dict)
    source_refs: list[SourceRef] = Field(default_factory=list)

    @model_validator(mode="after")
    def requires_evidence_text(self) -> "AgenticAdaptationRequest":
        if not any([self.voice_transcript, self.ocr_text, self.instructor_notes]):
            raise ValueError("voiceTranscript, ocrText, or instructorNotes is required")
        return self


class AgenticExtractedEvidence(System3Model):
    mission_id: str
    student_id: str | None = None
    role: str | None = None
    observed_tasks: list[str] = Field(default_factory=list)
    observed_failures: list[str] = Field(default_factory=list)
    observed_strengths: list[str] = Field(default_factory=list)
    evaluator_confidence: float = Field(ge=0, le=1)
    free_text_evidence: list[str] = Field(default_factory=list)
    timestamps: list[str] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)
    source_refs: list[SourceRef] = Field(default_factory=list)


class AgenticStateSnapshot(System3Model):
    snapshot_id: str = Field(default_factory=lambda: f"agentic-state-{uuid4()}")
    mission_id: str
    student_id: str | None = None
    task_mastery: float = Field(ge=0, le=1)
    sensemaking: float = Field(ge=0, le=1)
    critical_thinking: float = Field(ge=0, le=1)
    systems_thinking: float = Field(ge=0, le=1)
    fatigue_load: float = Field(ge=0, le=1)
    overload_risk: float = Field(ge=0, le=1)
    confidence: float = Field(ge=0, le=1)
    rationale: str = Field(min_length=1)
    evidence_refs: list[SourceRef] = Field(default_factory=list)


class AgenticObjectiveTerms(System3Model):
    learning_gain: float = Field(ge=0, le=1)
    transfer_gain: float = Field(ge=0, le=1)
    fatigue_risk: float = Field(ge=0, le=1)
    safety_risk: float = Field(ge=0, le=1)
    fairness_penalty: float = Field(ge=0, le=1)
    confidence_penalty: float = Field(ge=0, le=1)
    objective_score: float = Field(ge=-1, le=2)


class AgenticSafetyAudit(System3Model):
    decision: AgenticAuditDecision
    reason_code: str | None = None
    explanation: str = Field(min_length=1)
    doctrine_refs: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def blocked_audits_need_reason(self) -> "AgenticSafetyAudit":
        if self.decision == AgenticAuditDecision.BLOCK and not self.reason_code:
            raise ValueError("blocked safety audits require reasonCode")
        return self


class AgenticCandidateAction(System3Model):
    candidate_id: str = Field(default_factory=lambda: f"agentic-candidate-{uuid4()}")
    action: str = Field(min_length=1)
    parameters: dict[str, ParameterValue] = Field(default_factory=dict)
    target_dimension: str = Field(min_length=1)
    objective_terms: AgenticObjectiveTerms
    rationale: list[str] = Field(min_length=1)
    evidence_refs: list[SourceRef] = Field(default_factory=list)
    safety_audit: AgenticSafetyAudit
    decision_support: DecisionSupportAssessment | None = None


class AgenticAARCard(System3Model):
    strengths: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)
    next_training_objectives: list[str] = Field(default_factory=list)
    state_deltas: dict[str, float] = Field(default_factory=dict)


class AgenticAgentTrace(System3Model):
    agent_name: str
    prompt_version: str
    model: str
    status: str
    summary: str
    response_id: str | None = None
    validation_warnings: list[str] = Field(default_factory=list)


class AgenticAdaptationResponse(System3Model):
    adaptation_id: str = Field(default_factory=lambda: f"agentic-adaptation-{uuid4()}")
    mission_id: str
    produced_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    model: str
    evidence: AgenticExtractedEvidence
    state_snapshot: AgenticStateSnapshot
    candidate_actions: list[AgenticCandidateAction] = Field(min_length=1)
    drafted_recommendations: list[ScenarioInjectRecommendation] = Field(default_factory=list)
    aar_card: AgenticAARCard | None = None
    human_action_required: bool = True
    source_refs: list[SourceRef] = Field(default_factory=list)
    agent_trace: list[AgenticAgentTrace] = Field(default_factory=list)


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


class DecisionOutcomeRequest(System3Model):
    mission_id: str
    object_type: Literal["COA", "ScenarioInject", "ScenarioInjectRecommendation", "AgenticAdaptation"]
    object_id: str = Field(min_length=1)
    recorded_by: str = Field(min_length=1)
    outcome_summary: str = Field(min_length=1, max_length=20_000)
    realized_benefit: float = Field(ge=0, le=1)
    realized_harm: float = Field(ge=0, le=1)
    calibration: DecisionOutcomeCalibration
    source_refs: list[SourceRef] = Field(default_factory=list)
    classification_marking: ClassificationMarking = ClassificationMarking.UNCLASSIFIED


class DecisionOutcomeRecord(System3Model):
    outcome_id: str = Field(default_factory=lambda: f"decision-outcome-{uuid4()}")
    mission_id: str
    object_type: str
    object_id: str
    recorded_by: str
    outcome_summary: str
    realized_benefit: float = Field(ge=0, le=1)
    realized_harm: float = Field(ge=0, le=1)
    calibration: DecisionOutcomeCalibration
    source_refs: list[SourceRef] = Field(default_factory=list)
    classification_marking: ClassificationMarking = ClassificationMarking.UNCLASSIFIED
    recorded_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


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
