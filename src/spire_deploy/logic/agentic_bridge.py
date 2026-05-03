from __future__ import annotations

from ..domain.models import (
    AgenticAdaptationRequest,
    AgenticAdaptationResponse,
    AgenticAuditDecision,
    EvidenceBundle,
    MissionContextResponse,
    PolicyCheck,
    RecommendationKind,
    ScenarioFamily,
    ScenarioInjectRecommendation,
    SourceRef,
)
from ..domain.provenance import dedupe_source_refs, synthetic_ref
from .decision_support import scenario_decision_artifacts


def recommendations_from_agentic_adaptation(
    request: AgenticAdaptationRequest,
    context: MissionContextResponse,
    response: AgenticAdaptationResponse,
) -> list[ScenarioInjectRecommendation]:
    adaptation_ref = SourceRef(
        source_system="system3",
        object_type="AgenticAdaptation",
        object_id=response.adaptation_id,
        locator=f"memory://system3/AgenticAdaptation/{response.adaptation_id}",
        role="agentic_adaptation",
    )
    base_refs = dedupe_source_refs(
        [
            adaptation_ref,
            synthetic_ref("Mission", context.mission.mission_id, "agentic_recommendation_mission"),
            *response.source_refs,
            *request.source_refs,
        ]
    )
    recommendations: list[ScenarioInjectRecommendation] = []
    for candidate in response.candidate_actions:
        scenario_family = _scenario_family_for_candidate(candidate.action, candidate.target_dimension)
        safety_risk = round(max(candidate.objective_terms.safety_risk, candidate.objective_terms.fatigue_risk * 0.75), 2)
        expected_learning_value = round(
            min(1.0, candidate.objective_terms.learning_gain + candidate.objective_terms.transfer_gain * 0.5),
            2,
        )
        uncertainty = (
            candidate.decision_support.uncertainty
            if candidate.decision_support is not None
            else candidate.objective_terms.confidence_penalty
        )
        confidence = round(max(0.0, min(1.0, 1.0 - uncertainty)), 2)
        checks = _agentic_policy_checks(candidate.safety_audit.decision, safety_risk, base_refs)
        artifacts = scenario_decision_artifacts(
            context=context,
            scenario_family=scenario_family,
            recommendation_kind=RecommendationKind.RECOMMENDED_CHANGE,
            expected_learning_value=expected_learning_value,
            safety_risk=safety_risk,
            confidence=confidence,
            uncertainty=uncertainty,
            policy_checks=checks,
        )
        recommendations.append(
            ScenarioInjectRecommendation(
                mission_id=context.mission.mission_id,
                title=f"Agentic draft: {candidate.action}",
                scenario_family=scenario_family,
                recommendation_kind=RecommendationKind.RECOMMENDED_CHANGE,
                training_objective=f"Target {candidate.target_dimension} with instructor-reviewed adaptation.",
                summary="; ".join(candidate.rationale),
                expected_learning_value=expected_learning_value,
                safety_risk=safety_risk,
                confidence=confidence,
                evidence_bundle=EvidenceBundle(
                    observation_ids=[f"{response.adaptation_id}:{candidate.candidate_id}"],
                    state_estimate_id=response.state_snapshot.snapshot_id,
                    source_refs=base_refs,
                    uncertainty=uncertainty,
                    policy_checks=checks,
                ),
                **artifacts,
                source_refs=base_refs,
                classification_marking=context.mission.classification_ceiling,
            )
        )
    return recommendations


def _agentic_policy_checks(
    audit_decision: AgenticAuditDecision,
    safety_risk: float,
    source_refs: list[SourceRef],
) -> list[PolicyCheck]:
    return [
        PolicyCheck(
            name="agentic_safety_audit_not_blocked",
            passed=audit_decision != AgenticAuditDecision.BLOCK,
            detail=f"Safety/doctrine audit returned {audit_decision.value}.",
        ),
        PolicyCheck(
            name="human_approval_required",
            passed=True,
            detail="Agentic adaptation remains Proposed until explicit scenario-inject approval.",
        ),
        PolicyCheck(
            name="agentic_draft_only",
            passed=True,
            detail="Model-backed output drafts a recommendation and does not execute an inject.",
        ),
        PolicyCheck(
            name="safe_stress_envelope",
            passed=safety_risk < 0.78,
            detail=f"Estimated safety risk is {safety_risk:.2f}; approval is blocked at 0.78 or higher.",
        ),
        PolicyCheck(
            name="source_refs_present",
            passed=bool(source_refs),
            detail="Agentic draft includes provenance refs to the adaptation run and mission context.",
        ),
    ]


def _scenario_family_for_candidate(action: str, target_dimension: str) -> ScenarioFamily:
    text = f"{action} {target_dimension}".lower()
    if "comms" in text or "communication" in text:
        return ScenarioFamily.COMMUNICATIONS_LOSS
    if "ambigu" in text or "intel" in text or "sensemaking" in text:
        return ScenarioFamily.MISLEADING_INTELLIGENCE
    if "time" in text or "tempo" in text:
        return ScenarioFamily.TIME_COMPRESSION
    if "role" in text or "leader" in text:
        return ScenarioFamily.ROLE_AMBIGUITY
    if "weather" in text or "environment" in text:
        return ScenarioFamily.WEATHER_DETERIORATION
    if "logistic" in text or "support" in text:
        return ScenarioFamily.LOGISTICS_SHORTFALL
    if "casualty" in text or "casevac" in text or "medical" in text:
        return ScenarioFamily.CASUALTY_FRICTION
    if "fatigue" in text or "mobility" in text:
        return ScenarioFamily.DEGRADED_MOBILITY
    return ScenarioFamily.ROLE_AMBIGUITY
