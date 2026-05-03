from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from ..domain.models import (
    COAApprovalDecision,
    ClassificationMarking,
    EvidenceBundle,
    EvidenceIngestResponse,
    FieldEvidenceInput,
    LessonCaptureRequest,
    LessonCaptureResponse,
    LessonCategory,
    LessonLearned,
    LessonSeverity,
    MissionContextResponse,
    MissionStateEstimate,
    Observation,
    ObservationType,
    PolicyCheck,
    RecommendationKind,
    ScenarioFamily,
    ScenarioInjectRecommendation,
    ScenarioInjectState,
    SourceRef,
    StateDimension,
    StateMetric,
)
from ..domain.provenance import dedupe_source_refs, synthetic_ref


class MissionStateMemoryStore:
    def __init__(self) -> None:
        self._ingests: dict[str, EvidenceIngestResponse] = {}
        self._latest_state_by_mission: dict[str, MissionStateEstimate] = {}
        self._recommendations: dict[str, ScenarioInjectRecommendation] = {}
        self._approved_injects: dict[str, ScenarioInjectRecommendation] = {}
        self._lessons: dict[str, LessonCaptureResponse] = {}

    def save_ingest(self, response: EvidenceIngestResponse) -> EvidenceIngestResponse:
        stored = response.model_copy(deep=True)
        self._ingests[stored.evidence_id] = stored
        self._latest_state_by_mission[stored.mission_id] = stored.state_estimate
        for recommendation in stored.recommendations:
            self._recommendations[recommendation.recommendation_id] = recommendation
        return stored.model_copy(deep=True)

    def latest_state(self, mission_id: str) -> MissionStateEstimate | None:
        state = self._latest_state_by_mission.get(mission_id)
        if state is None:
            return None
        return state.model_copy(deep=True)

    def get_recommendation(self, recommendation_id: str) -> ScenarioInjectRecommendation | None:
        recommendation = self._recommendations.get(recommendation_id)
        if recommendation is None:
            return None
        return recommendation.model_copy(deep=True)

    def store_recommendation(
        self,
        recommendation: ScenarioInjectRecommendation,
    ) -> ScenarioInjectRecommendation:
        stored = recommendation.model_copy(deep=True)
        self._recommendations[stored.recommendation_id] = stored
        return stored.model_copy(deep=True)

    def store_approved_inject(
        self,
        inject_id: str,
        recommendation: ScenarioInjectRecommendation,
    ) -> ScenarioInjectRecommendation:
        stored = recommendation.model_copy(deep=True)
        self._approved_injects[inject_id] = stored
        self._recommendations[stored.recommendation_id] = stored
        return stored.model_copy(deep=True)

    def get_approved_inject(self, inject_id: str) -> ScenarioInjectRecommendation | None:
        recommendation = self._approved_injects.get(inject_id)
        if recommendation is None:
            return None
        return recommendation.model_copy(deep=True)

    def store_lesson(self, response: LessonCaptureResponse) -> LessonCaptureResponse:
        stored = response.model_copy(deep=True)
        self._lessons[stored.lesson.lesson_id] = stored
        return stored.model_copy(deep=True)


def process_field_evidence(
    request: FieldEvidenceInput,
    context: MissionContextResponse,
) -> EvidenceIngestResponse:
    evidence_id = f"evidence-{uuid4()}"
    evidence_ref = SourceRef(
        source_system="system3",
        object_type="FieldEvidence",
        object_id=evidence_id,
        locator=f"memory://system3/FieldEvidence/{evidence_id}",
        role="raw_evidence",
        field_path="$.evidenceText",
    )
    source_refs = dedupe_source_refs([evidence_ref, *request.source_refs])
    observations = _observations_from_text(request, evidence_id, source_refs)
    state_estimate = estimate_mission_state(request.mission_id, observations, source_refs)
    recommendations = generate_scenario_recommendations(context, observations, state_estimate, source_refs)
    return EvidenceIngestResponse(
        evidence_id=evidence_id,
        mission_id=request.mission_id,
        observations=observations,
        state_estimate=state_estimate,
        recommendations=recommendations,
    )


def estimate_mission_state(
    mission_id: str,
    observations: list[Observation],
    source_refs: list[SourceRef],
) -> MissionStateEstimate:
    scores = {dimension: 0.1 for dimension in StateDimension}
    weights: dict[ObservationType, dict[StateDimension, float]] = {
        ObservationType.FATIGUE: {
            StateDimension.FATIGUE_LOAD: 0.38,
            StateDimension.SAFETY_MARGIN_RISK: 0.12,
        },
        ObservationType.COMMUNICATIONS: {
            StateDimension.COMMUNICATION_DEGRADATION: 0.45,
            StateDimension.SITUATIONAL_CONFUSION: 0.15,
        },
        ObservationType.NAVIGATION: {
            StateDimension.SITUATIONAL_CONFUSION: 0.42,
            StateDimension.TEMPO_LOSS: 0.18,
        },
        ObservationType.LEADERSHIP: {
            StateDimension.LEADERSHIP_STRESS: 0.4,
            StateDimension.TEMPO_LOSS: 0.14,
        },
        ObservationType.TEMPO: {
            StateDimension.TEMPO_LOSS: 0.4,
            StateDimension.FATIGUE_LOAD: 0.1,
        },
        ObservationType.SAFETY: {
            StateDimension.SAFETY_MARGIN_RISK: 0.5,
        },
        ObservationType.WEATHER: {
            StateDimension.FATIGUE_LOAD: 0.16,
            StateDimension.SAFETY_MARGIN_RISK: 0.2,
            StateDimension.TEMPO_LOSS: 0.12,
        },
        ObservationType.TASK_PERFORMANCE: {
            StateDimension.SITUATIONAL_CONFUSION: 0.12,
            StateDimension.LEADERSHIP_STRESS: 0.08,
        },
    }
    for observation in observations:
        for dimension, weight in weights[observation.observation_type].items():
            scores[dimension] = min(1.0, scores[dimension] + weight * observation.confidence)

    confidence = _average([observation.confidence for observation in observations], default=0.45)
    observation_refs = dedupe_source_refs([ref for observation in observations for ref in observation.source_refs])
    metrics = [
        StateMetric(
            dimension=dimension,
            score=round(score, 2),
            confidence=round(confidence, 2),
            rationale=_metric_rationale(dimension, score, observations),
            source_refs=observation_refs,
        )
        for dimension, score in scores.items()
    ]
    return MissionStateEstimate(
        mission_id=mission_id,
        metrics=metrics,
        source_refs=dedupe_source_refs([*source_refs, *observation_refs]),
    )


def generate_scenario_recommendations(
    context: MissionContextResponse,
    observations: list[Observation],
    state_estimate: MissionStateEstimate,
    source_refs: list[SourceRef],
) -> list[ScenarioInjectRecommendation]:
    top_metric = max(state_estimate.metrics, key=lambda metric: metric.score)
    top_family = _family_for_dimension(top_metric.dimension)
    objective = _objective_for_family(top_family)
    observation_ids = [observation.observation_id for observation in observations]
    refs = dedupe_source_refs(
        [
            synthetic_ref("Mission", context.mission.mission_id, "mission_state"),
            *source_refs,
            *state_estimate.source_refs,
        ]
    )
    safety_risk = round(min(0.9, 0.2 + top_metric.score * 0.45 + _score_for(state_estimate, StateDimension.SAFETY_MARGIN_RISK) * 0.2), 2)
    checks = _policy_checks(context, state_estimate, refs, safety_risk)
    uncertainty = round(1 - top_metric.confidence, 2)

    recommended = ScenarioInjectRecommendation(
        mission_id=context.mission.mission_id,
        title=f"Targeted {top_family.value} inject",
        scenario_family=top_family,
        recommendation_kind=RecommendationKind.RECOMMENDED_CHANGE,
        training_objective=objective,
        summary=(
            f"Use a bounded {top_family.value} stressor because observable evidence raised "
            f"{top_metric.dimension.value} to {top_metric.score:.2f}."
        ),
        expected_learning_value=round(min(1.0, 0.45 + top_metric.score * 0.45), 2),
        safety_risk=safety_risk,
        confidence=top_metric.confidence,
        evidence_bundle=EvidenceBundle(
            observation_ids=observation_ids,
            state_estimate_id=state_estimate.state_estimate_id,
            source_refs=refs,
            uncertainty=uncertainty,
            policy_checks=checks,
        ),
        source_refs=refs,
        classification_marking=context.mission.classification_ceiling,
    )
    fallback = ScenarioInjectRecommendation(
        mission_id=context.mission.mission_id,
        title="Safer coaching fallback",
        scenario_family=ScenarioFamily.ROLE_AMBIGUITY,
        recommendation_kind=RecommendationKind.SAFER_FALLBACK,
        training_objective="Reduce confusion while preserving learning value through instructor-guided correction.",
        summary="Pause escalation, run a leader confirmation drill, and resume the scenario after the team restates intent.",
        expected_learning_value=0.55,
        safety_risk=round(max(0.05, safety_risk - 0.25), 2),
        confidence=top_metric.confidence,
        evidence_bundle=EvidenceBundle(
            observation_ids=observation_ids,
            state_estimate_id=state_estimate.state_estimate_id,
            source_refs=refs,
            uncertainty=uncertainty,
            policy_checks=checks,
        ),
        source_refs=refs,
        classification_marking=ClassificationMarking.UNCLASSIFIED,
    )
    hold = ScenarioInjectRecommendation(
        mission_id=context.mission.mission_id,
        title="Hold current state and collect more evidence",
        scenario_family=ScenarioFamily.HOLD_CURRENT_STATE,
        recommendation_kind=RecommendationKind.HOLD_CURRENT_STATE,
        training_objective="Avoid automation bias when evidence confidence is not strong enough for escalation.",
        summary="Keep the current scenario unchanged and collect another observation window before adding friction.",
        expected_learning_value=0.25,
        safety_risk=0.05,
        confidence=top_metric.confidence,
        evidence_bundle=EvidenceBundle(
            observation_ids=observation_ids,
            state_estimate_id=state_estimate.state_estimate_id,
            source_refs=refs,
            uncertainty=uncertainty,
            policy_checks=checks,
        ),
        source_refs=refs,
        classification_marking=ClassificationMarking.UNCLASSIFIED,
    )
    return [recommended, fallback, hold]


def capture_lesson(
    request: LessonCaptureRequest,
    approved_inject: ScenarioInjectRecommendation,
) -> LessonCaptureResponse:
    lesson = LessonLearned(
        lesson_id=f"lesson-{request.mission_id}-{uuid4()}",
        mission_id=request.mission_id,
        category=_lesson_category_for_family(approved_inject.scenario_family),
        severity=LessonSeverity.HIGH if approved_inject.safety_risk >= 0.65 else LessonSeverity.MEDIUM,
        observation=request.aar_note,
        recommendation=(
            f"Next rehearsal should account for {approved_inject.scenario_family.value} effects "
            f"observed during approved inject {request.approved_inject_id}."
        ),
        source_event_id=request.approved_inject_id,
        classification_marking=request.classification_marking,
    )
    inject_ref = SourceRef(
        source_system="system3",
        object_type="ScenarioInject",
        object_id=request.approved_inject_id,
        locator=f"memory://system3/ScenarioInject/{request.approved_inject_id}",
        role="lesson_source",
    )
    return LessonCaptureResponse(lesson=lesson, source_refs=dedupe_source_refs([inject_ref, *approved_inject.source_refs]))


def _observations_from_text(
    request: FieldEvidenceInput,
    evidence_id: str,
    source_refs: list[SourceRef],
) -> list[Observation]:
    text = request.evidence_text.lower()
    candidates: list[tuple[ObservationType, tuple[str, ...], str]] = [
        (
            ObservationType.COMMUNICATIONS,
            ("radio", "comms", "communication", "acknowledge", "garbled", "missed call"),
            "Communications discipline is degraded by observable reporting or acknowledgement issues.",
        ),
        (
            ObservationType.NAVIGATION,
            ("wrong grid", "off route", "route deviation", "lost", "navigation", "azimuth"),
            "Navigation evidence indicates route or location uncertainty.",
        ),
        (
            ObservationType.FATIGUE,
            ("fatigue", "tired", "sleep", "slow reaction", "exhausted", "heat burden"),
            "Evidence indicates fatigue load from observable tempo, sleep, or environmental burden.",
        ),
        (
            ObservationType.LEADERSHIP,
            ("delayed decision", "handoff", "brief", "leader", "commander", "unclear tasking"),
            "Leadership process shows delayed decisions, unclear handoffs, or briefing issues.",
        ),
        (
            ObservationType.TEMPO,
            ("late", "behind", "stalled", "delay", "slow", "time"),
            "Mission tempo is slowing based on observable timing cues.",
        ),
        (
            ObservationType.SAFETY,
            ("unsafe", "near miss", "casualty", "heat injury", "injury", "fratricide"),
            "Safety margin is narrowing based on observed risk cues.",
        ),
        (
            ObservationType.WEATHER,
            ("rain", "storm", "cold", "heat", "wind", "visibility", "weather"),
            "Environmental burden is affecting execution conditions.",
        ),
    ]
    observations = [
        Observation(
            mission_id=request.mission_id,
            observation_type=observation_type,
            summary=summary,
            confidence=_confidence_for_keywords(text, keywords),
            source_refs=source_refs,
            classification_marking=request.classification_marking,
        )
        for observation_type, keywords, summary in candidates
        if any(keyword in text for keyword in keywords)
    ]
    if observations:
        return observations
    return [
        Observation(
            observation_id=f"observation-{evidence_id}",
            mission_id=request.mission_id,
            observation_type=ObservationType.TASK_PERFORMANCE,
            summary="Evidence was captured as a task-performance observation without a stronger proxy signal.",
            confidence=0.45,
            source_refs=source_refs,
            classification_marking=request.classification_marking,
        )
    ]


def _confidence_for_keywords(text: str, keywords: tuple[str, ...]) -> float:
    matches = sum(1 for keyword in keywords if keyword in text)
    return round(min(0.9, 0.5 + matches * 0.12), 2)


def _metric_rationale(dimension: StateDimension, score: float, observations: list[Observation]) -> str:
    linked = ", ".join(sorted({observation.observation_type.value for observation in observations}))
    return f"{dimension.value} score {score:.2f} from observable proxies: {linked}."


def _policy_checks(
    context: MissionContextResponse,
    state_estimate: MissionStateEstimate,
    source_refs: list[SourceRef],
    safety_risk: float,
) -> list[PolicyCheck]:
    return [
        PolicyCheck(
            name="evidence_bundle_present",
            passed=bool(source_refs),
            detail="Recommendation has raw evidence and state-estimate source references.",
        ),
        PolicyCheck(
            name="human_approval_required",
            passed=True,
            detail="Recommendation remains Proposed until an explicit approval action is submitted.",
        ),
        PolicyCheck(
            name="safe_stress_envelope",
            passed=safety_risk < 0.78,
            detail=f"Estimated safety risk is {safety_risk:.2f}; approval is blocked at 0.78 or higher.",
        ),
        PolicyCheck(
            name="classification_within_ceiling",
            passed=context.mission.classification_ceiling in {ClassificationMarking.UNCLASSIFIED, ClassificationMarking.CUI},
            detail=f"Mission ceiling is {context.mission.classification_ceiling.value}.",
        ),
        PolicyCheck(
            name="state_estimate_available",
            passed=bool(state_estimate.metrics),
            detail="Latent performance state was estimated from observable proxies.",
        ),
    ]


def _family_for_dimension(dimension: StateDimension) -> ScenarioFamily:
    return {
        StateDimension.COMMUNICATION_DEGRADATION: ScenarioFamily.COMMUNICATIONS_LOSS,
        StateDimension.SITUATIONAL_CONFUSION: ScenarioFamily.MISLEADING_INTELLIGENCE,
        StateDimension.FATIGUE_LOAD: ScenarioFamily.DEGRADED_MOBILITY,
        StateDimension.LEADERSHIP_STRESS: ScenarioFamily.ROLE_AMBIGUITY,
        StateDimension.TEMPO_LOSS: ScenarioFamily.TIME_COMPRESSION,
        StateDimension.SAFETY_MARGIN_RISK: ScenarioFamily.HOLD_CURRENT_STATE,
    }[dimension]


def _objective_for_family(family: ScenarioFamily) -> str:
    return {
        ScenarioFamily.COMMUNICATIONS_LOSS: "Maintain communications discipline under degraded radio conditions.",
        ScenarioFamily.MISLEADING_INTELLIGENCE: "Resolve ambiguous information through confirmation discipline.",
        ScenarioFamily.DEGRADED_MOBILITY: "Sustain command and control while mobility and tempo are degraded.",
        ScenarioFamily.WEATHER_DETERIORATION: "Adapt movement and timing under changing weather burden.",
        ScenarioFamily.TIME_COMPRESSION: "Make deliberate decisions under compressed timing without skipping ROE checks.",
        ScenarioFamily.CASUALTY_FRICTION: "Re-prioritize tasks under casualty friction while preserving safety.",
        ScenarioFamily.ROLE_AMBIGUITY: "Clarify roles and leader handoffs under ambiguity.",
        ScenarioFamily.LOGISTICS_SHORTFALL: "Maintain mission continuity with constrained resources.",
        ScenarioFamily.HOLD_CURRENT_STATE: "Collect more evidence before adding training stress.",
    }[family]


def _lesson_category_for_family(family: ScenarioFamily) -> LessonCategory:
    return {
        ScenarioFamily.COMMUNICATIONS_LOSS: LessonCategory.COMMUNICATIONS,
        ScenarioFamily.MISLEADING_INTELLIGENCE: LessonCategory.INTELLIGENCE,
        ScenarioFamily.DEGRADED_MOBILITY: LessonCategory.MANEUVER,
        ScenarioFamily.WEATHER_DETERIORATION: LessonCategory.MANEUVER,
        ScenarioFamily.TIME_COMPRESSION: LessonCategory.MANEUVER,
        ScenarioFamily.CASUALTY_FRICTION: LessonCategory.MEDICAL,
        ScenarioFamily.ROLE_AMBIGUITY: LessonCategory.COMMUNICATIONS,
        ScenarioFamily.LOGISTICS_SHORTFALL: LessonCategory.LOGISTICS,
        ScenarioFamily.HOLD_CURRENT_STATE: LessonCategory.INTELLIGENCE,
    }[family]


def _score_for(state_estimate: MissionStateEstimate, dimension: StateDimension) -> float:
    metric = next(metric for metric in state_estimate.metrics if metric.dimension == dimension)
    return metric.score


def _average(values: list[float], default: float) -> float:
    if not values:
        return default
    return sum(values) / len(values)
