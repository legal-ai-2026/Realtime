from __future__ import annotations

from ..domain.models import (
    AgenticAuditDecision,
    AgenticObjectiveTerms,
    AgenticSafetyAudit,
    CalibrationBand,
    COA,
    DecisionFrame,
    DecisionReversibility,
    DecisionSupportAssessment,
    DecisionUtility,
    MissionContextResponse,
    PolicyCheck,
    RecommendationKind,
    RelianceGuidance,
    ROEStatus,
    ScenarioFamily,
)


def scenario_decision_artifacts(
    *,
    context: MissionContextResponse,
    scenario_family: ScenarioFamily,
    recommendation_kind: RecommendationKind,
    expected_learning_value: float,
    safety_risk: float,
    confidence: float,
    uncertainty: float,
    policy_checks: list[PolicyCheck],
) -> dict[str, DecisionFrame | DecisionUtility | DecisionSupportAssessment]:
    failed_checks = [check.name for check in policy_checks if not check.passed]
    confidence_penalty = round(uncertainty * 0.35, 2)
    policy_penalty = round(min(1.0, len(failed_checks) * 0.35), 2)
    expected_benefit = round(expected_learning_value * confidence, 2)
    expected_harm = round(safety_risk, 2)
    net_utility = _clamp(
        expected_benefit - expected_harm * 0.55 - confidence_penalty - policy_penalty,
        -1.0,
        1.0,
    )
    guidance = _scenario_guidance(
        recommendation_kind=recommendation_kind,
        safety_risk=safety_risk,
        confidence=confidence,
        uncertainty=uncertainty,
        net_utility=net_utility,
        failed_checks=failed_checks,
    )
    frame = DecisionFrame(
        decision_point=f"{recommendation_kind.value} scenario inject for {scenario_family.value}",
        actor="Scenario inject approval authority",
        objectives=[
            "Improve training transfer from observable mission-state evidence",
            "Preserve a bounded safety envelope",
            "Maintain human approval, ROE, and classification constraints",
        ],
        constraints=[
            f"Mission classification ceiling: {context.mission.classification_ceiling.value}",
            "Scenario injects remain proposed until explicitly reviewed",
            "Synthetic training data only",
        ],
        stakeholders=[
            "training audience",
            "instructor cadre",
            "mission commander",
        ],
        reversibility=DecisionReversibility.PARTIALLY_REVERSIBLE,
        error_cost_notes=(
            "False escalation can overload the training audience or narrow safety margins; "
            "false deferral can miss a useful learning intervention."
        ),
    )
    return {
        "decision_frame": frame,
        "utility": DecisionUtility(
            decision_id=frame.decision_id,
            expected_benefit=expected_benefit,
            expected_harm=expected_harm,
            confidence_penalty=confidence_penalty,
            safety_penalty=round(safety_risk, 2),
            policy_penalty=policy_penalty,
            net_utility=net_utility,
            rationale=(
                "Scenario utility balances expected learning value against safety risk, "
                "uncertainty, and failed policy checks."
            ),
        ),
        "decision_support": DecisionSupportAssessment(
            decision_id=frame.decision_id,
            uncertainty=round(uncertainty, 2),
            calibration_band=_calibration_band(confidence),
            reliance_guidance=guidance,
            value_of_information=_scenario_value_of_information(
                guidance=guidance,
                recommendation_kind=recommendation_kind,
                failed_checks=failed_checks,
                uncertainty=uncertainty,
            ),
            warnings=_scenario_warnings(
                failed_checks=failed_checks,
                safety_risk=safety_risk,
                uncertainty=uncertainty,
                net_utility=net_utility,
            ),
        ),
    }


def coa_decision_artifacts(
    *,
    context: MissionContextResponse,
    coa: COA,
) -> dict[str, DecisionFrame | DecisionUtility | DecisionSupportAssessment]:
    pattern_confidence = _average([pattern.confidence for pattern in context.enemy_patterns], default=0.55)
    uncertainty = round(1.0 - pattern_confidence, 2)
    confidence_penalty = round(uncertainty * 0.3, 2)
    policy_penalty = _coa_policy_penalty(coa.roe_status)
    expected_benefit = round(max(0.0, (1.0 - coa.risk_score) * (0.5 + pattern_confidence * 0.35)), 2)
    expected_harm = round(coa.risk_score, 2)
    missing_citations = _missing_coa_citations(context, coa)
    net_utility = _clamp(
        expected_benefit - expected_harm * 0.45 - confidence_penalty - policy_penalty,
        -1.0,
        1.0,
    )
    guidance = _coa_guidance(
        coa=coa,
        uncertainty=uncertainty,
        net_utility=net_utility,
        missing_citations=missing_citations,
    )
    frame = DecisionFrame(
        decision_point=f"COA selection for {coa.insertion_option.value}",
        actor="COA approval authority",
        objectives=[
            "Select a feasible mission rehearsal COA",
            "Preserve ROE compliance and human approval",
            "Compare risk against cited intel and enemy patterns",
        ],
        constraints=[
            f"Mission classification ceiling: {context.mission.classification_ceiling.value}",
            "ROE violations cannot be approved",
            "Required mission intel and ROE citations must be preserved",
        ],
        stakeholders=[
            "mission commander",
            "assigned unit",
            "supported Systems 1 and 2",
        ],
        reversibility=DecisionReversibility.PARTIALLY_REVERSIBLE,
        error_cost_notes=(
            "A poor COA recommendation can waste rehearsal time, miss enemy-pattern risk, "
            "or pressure reviewers toward an unsafe option."
        ),
    )
    return {
        "decision_frame": frame,
        "utility": DecisionUtility(
            decision_id=frame.decision_id,
            expected_benefit=expected_benefit,
            expected_harm=expected_harm,
            confidence_penalty=confidence_penalty,
            safety_penalty=round(coa.risk_score, 2),
            policy_penalty=policy_penalty,
            net_utility=net_utility,
            rationale=(
                "COA utility balances mission option benefit against risk score, "
                "ROE posture, citation coverage, and enemy-pattern confidence."
            ),
        ),
        "decision_support": DecisionSupportAssessment(
            decision_id=frame.decision_id,
            uncertainty=uncertainty,
            calibration_band=_calibration_band(pattern_confidence),
            reliance_guidance=guidance,
            value_of_information=_coa_value_of_information(
                guidance=guidance,
                missing_citations=missing_citations,
                uncertainty=uncertainty,
            ),
            warnings=_coa_warnings(
                coa=coa,
                missing_citations=missing_citations,
                uncertainty=uncertainty,
                net_utility=net_utility,
            ),
        ),
    }


def agentic_decision_support(
    *,
    objective_terms: AgenticObjectiveTerms,
    safety_audit: AgenticSafetyAudit,
) -> DecisionSupportAssessment:
    uncertainty = round(objective_terms.confidence_penalty, 2)
    confidence = _clamp(1.0 - uncertainty, 0.0, 1.0)
    guidance = _agentic_guidance(objective_terms=objective_terms, safety_audit=safety_audit, uncertainty=uncertainty)
    return DecisionSupportAssessment(
        uncertainty=uncertainty,
        calibration_band=_calibration_band(confidence),
        reliance_guidance=guidance,
        value_of_information=_agentic_value_of_information(guidance),
        warnings=_agentic_warnings(objective_terms=objective_terms, safety_audit=safety_audit),
    )


def _scenario_guidance(
    *,
    recommendation_kind: RecommendationKind,
    safety_risk: float,
    confidence: float,
    uncertainty: float,
    net_utility: float,
    failed_checks: list[str],
) -> RelianceGuidance:
    if failed_checks or safety_risk >= 0.78:
        return RelianceGuidance.BLOCK_APPROVAL
    if recommendation_kind == RecommendationKind.HOLD_CURRENT_STATE or uncertainty >= 0.45 or confidence < 0.55:
        return RelianceGuidance.COLLECT_MORE_EVIDENCE
    if recommendation_kind == RecommendationKind.SAFER_FALLBACK or safety_risk >= 0.55 or net_utility < 0.1:
        return RelianceGuidance.PREFER_FALLBACK
    return RelianceGuidance.PROCEED_WITH_REVIEW


def _scenario_value_of_information(
    *,
    guidance: RelianceGuidance,
    recommendation_kind: RecommendationKind,
    failed_checks: list[str],
    uncertainty: float,
) -> str:
    if guidance == RelianceGuidance.BLOCK_APPROVAL:
        return f"Resolve failed policy checks before approval: {', '.join(failed_checks)}."
    if guidance == RelianceGuidance.COLLECT_MORE_EVIDENCE:
        return "Collect another observation window before adding training stress."
    if recommendation_kind == RecommendationKind.SAFER_FALLBACK:
        return "Use this lower-risk alternative as the comparison option during review."
    if uncertainty >= 0.35:
        return "A short confirmation observation may change the preferred inject."
    return "Additional evidence is unlikely to change this recommendation before human review."


def _scenario_warnings(
    *,
    failed_checks: list[str],
    safety_risk: float,
    uncertainty: float,
    net_utility: float,
) -> list[str]:
    warnings = [f"failed_policy_check:{name}" for name in failed_checks]
    if safety_risk >= 0.55:
        warnings.append("elevated_safety_risk")
    if uncertainty >= 0.35:
        warnings.append("high_uncertainty")
    if net_utility < 0.0:
        warnings.append("negative_net_utility")
    return warnings


def _coa_policy_penalty(roe_status: ROEStatus) -> float:
    if roe_status == ROEStatus.VIOLATION:
        return 0.6
    if roe_status == ROEStatus.NEEDS_REVIEW:
        return 0.12
    return 0.0


def _missing_coa_citations(context: MissionContextResponse, coa: COA) -> list[str]:
    missing: list[str] = []
    mission_roe_ids = set(context.mission.roe_rule_ids)
    mission_intel_ids = set(context.mission.intel_report_ids)
    if not mission_roe_ids.issubset(coa.cited_roe_rule_ids):
        missing.append("roe")
    if not set(coa.cited_intel_report_ids).issubset(mission_intel_ids) or not coa.cited_intel_report_ids:
        missing.append("intel")
    if not coa.source_refs:
        missing.append("source_refs")
    return missing


def _coa_guidance(
    *,
    coa: COA,
    uncertainty: float,
    net_utility: float,
    missing_citations: list[str],
) -> RelianceGuidance:
    if coa.roe_status == ROEStatus.VIOLATION or missing_citations:
        return RelianceGuidance.BLOCK_APPROVAL
    if coa.risk_score >= 0.7 or net_utility < 0.1:
        return RelianceGuidance.PREFER_FALLBACK
    if uncertainty >= 0.45:
        return RelianceGuidance.COLLECT_MORE_EVIDENCE
    return RelianceGuidance.PROCEED_WITH_REVIEW


def _coa_value_of_information(
    *,
    guidance: RelianceGuidance,
    missing_citations: list[str],
    uncertainty: float,
) -> str:
    if guidance == RelianceGuidance.BLOCK_APPROVAL:
        return f"Repair missing or blocking decision evidence before approval: {', '.join(missing_citations)}."
    if guidance == RelianceGuidance.PREFER_FALLBACK:
        return "Compare against lower-risk insertion options before approval."
    if guidance == RelianceGuidance.COLLECT_MORE_EVIDENCE or uncertainty >= 0.35:
        return "Refresh enemy-pattern confidence or request another intel check before selection."
    return "Current cited evidence is sufficient for human COA review."


def _coa_warnings(
    *,
    coa: COA,
    missing_citations: list[str],
    uncertainty: float,
    net_utility: float,
) -> list[str]:
    warnings = [f"missing_{item}" for item in missing_citations]
    if coa.roe_status == ROEStatus.NEEDS_REVIEW:
        warnings.append("roe_needs_review")
    if coa.risk_score >= 0.7:
        warnings.append("elevated_risk_score")
    if uncertainty >= 0.35:
        warnings.append("high_uncertainty")
    if net_utility < 0.0:
        warnings.append("negative_net_utility")
    return warnings


def _agentic_guidance(
    *,
    objective_terms: AgenticObjectiveTerms,
    safety_audit: AgenticSafetyAudit,
    uncertainty: float,
) -> RelianceGuidance:
    if safety_audit.decision == AgenticAuditDecision.BLOCK:
        return RelianceGuidance.BLOCK_APPROVAL
    if uncertainty >= 0.45:
        return RelianceGuidance.COLLECT_MORE_EVIDENCE
    if (
        safety_audit.decision == AgenticAuditDecision.WARN
        or objective_terms.safety_risk >= 0.45
        or objective_terms.fatigue_risk >= 0.45
        or objective_terms.objective_score < 0.1
    ):
        return RelianceGuidance.PREFER_FALLBACK
    return RelianceGuidance.PROCEED_WITH_REVIEW


def _agentic_value_of_information(guidance: RelianceGuidance) -> str:
    if guidance == RelianceGuidance.BLOCK_APPROVAL:
        return "Resolve the safety/doctrine audit finding before instructor approval."
    if guidance == RelianceGuidance.COLLECT_MORE_EVIDENCE:
        return "Collect more transcript, OCR, or instructor-observation evidence before adapting the scenario."
    if guidance == RelianceGuidance.PREFER_FALLBACK:
        return "Review a lower-risk or lower-fatigue action before selecting this candidate."
    return "Candidate is suitable for instructor review with existing evidence."


def _agentic_warnings(
    *,
    objective_terms: AgenticObjectiveTerms,
    safety_audit: AgenticSafetyAudit,
) -> list[str]:
    warnings: list[str] = []
    if safety_audit.decision != AgenticAuditDecision.PASS:
        warnings.append(f"safety_audit_{safety_audit.decision.value.lower()}")
    if objective_terms.safety_risk >= 0.45:
        warnings.append("elevated_safety_risk")
    if objective_terms.fatigue_risk >= 0.45:
        warnings.append("elevated_fatigue_risk")
    if objective_terms.confidence_penalty >= 0.35:
        warnings.append("high_uncertainty")
    if objective_terms.objective_score < 0.0:
        warnings.append("negative_objective_score")
    return warnings


def _calibration_band(confidence: float) -> CalibrationBand:
    if confidence >= 0.75:
        return CalibrationBand.HIGH
    if confidence >= 0.55:
        return CalibrationBand.MEDIUM
    return CalibrationBand.LOW


def _average(values: list[float], default: float) -> float:
    if not values:
        return default
    return sum(values) / len(values)


def _clamp(value: float, low: float, high: float) -> float:
    return round(max(low, min(high, value)), 2)
