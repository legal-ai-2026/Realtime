from __future__ import annotations

from collections import defaultdict

from ..domain.models import (
    MissionContextResponse,
    SourceRef,
    TeamCalibrationCaptureRequest,
    TeamCalibrationDimension,
    TeamCalibrationGuidance,
    TeamCalibrationMetric,
    TeamCalibrationReport,
    TeamCalibrationSignal,
    TeamCalibrationSnapshot,
    TeamCalibrationTrend,
)
from ..domain.provenance import dedupe_source_refs, synthetic_ref


def signals_from_team_calibration(
    request: TeamCalibrationCaptureRequest,
    context: MissionContextResponse,
) -> list[TeamCalibrationSignal]:
    mission_ref = synthetic_ref("Mission", context.mission.mission_id, "team_calibration_context")
    base_refs = dedupe_source_refs([mission_ref, *request.source_refs])
    text = request.observation_summary.lower()
    signals = [
        _signal_from_spec(request, dimension, spec, base_refs)
        for dimension, spec in _DIMENSION_SPECS.items()
        if _count_matches(text, spec["negative"]) or _count_matches(text, spec["positive"])
    ]
    if signals:
        return signals
    return [
        TeamCalibrationSignal(
            mission_id=request.mission_id,
            team_id=request.team_id,
            dimension=TeamCalibrationDimension.ROLE_CLARITY,
            score=0.55,
            confidence=0.45,
            summary="General team calibration observation captured without a stronger dimension cue.",
            observed_at=request.observed_at,
            source_refs=base_refs,
            classification_marking=request.classification_marking,
        )
    ]


def build_team_calibration_snapshot(
    context: MissionContextResponse,
    *,
    team_id: str,
    signals: list[TeamCalibrationSignal],
) -> TeamCalibrationSnapshot:
    if not signals:
        raise ValueError("at least one team calibration signal is required")
    grouped: dict[TeamCalibrationDimension, list[TeamCalibrationSignal]] = defaultdict(list)
    for signal in sorted(signals, key=lambda item: item.observed_at):
        grouped[signal.dimension].append(signal)

    metrics = [
        _metric_for_dimension(dimension, items)
        for dimension, items in sorted(grouped.items(), key=lambda item: item[0].value)
    ]
    guidance = _pressure_guidance(metrics, signal_count=len(signals))
    snapshot_refs = dedupe_source_refs([ref for signal in signals for ref in signal.source_refs])
    return TeamCalibrationSnapshot(
        mission_id=context.mission.mission_id,
        team_id=team_id,
        metrics=metrics,
        pressure_guidance=guidance,
        recommended_next_observation=_next_observation(guidance, metrics),
        source_refs=snapshot_refs,
        classification_marking=context.mission.classification_ceiling,
    )


def build_team_calibration_report(
    *,
    mission_id: str,
    team_id: str,
    signals: list[TeamCalibrationSignal],
    latest_snapshot: TeamCalibrationSnapshot | None,
) -> TeamCalibrationReport:
    refs = dedupe_source_refs(
        [
            *[ref for signal in signals for ref in signal.source_refs],
            *([] if latest_snapshot is None else latest_snapshot.source_refs),
        ]
    )
    return TeamCalibrationReport(
        mission_id=mission_id,
        team_id=team_id,
        signals=signals,
        latest_snapshot=latest_snapshot,
        source_refs=refs,
    )


def _signal_from_spec(
    request: TeamCalibrationCaptureRequest,
    dimension: TeamCalibrationDimension,
    spec: dict[str, tuple[str, ...] | str],
    source_refs: list[SourceRef],
) -> TeamCalibrationSignal:
    text = request.observation_summary.lower()
    negative_matches = _count_matches(text, spec["negative"])
    positive_matches = _count_matches(text, spec["positive"])
    score = _clamp(0.55 + positive_matches * 0.1 - negative_matches * 0.12)
    confidence = _clamp(0.48 + (positive_matches + negative_matches) * 0.1)
    tone = "recovering" if positive_matches > negative_matches else "friction"
    return TeamCalibrationSignal(
        mission_id=request.mission_id,
        team_id=request.team_id,
        dimension=dimension,
        score=score,
        confidence=confidence,
        summary=f"{spec['label']} shows {tone} based on observable team behavior.",
        observed_at=request.observed_at,
        source_refs=source_refs,
        classification_marking=request.classification_marking,
    )


def _metric_for_dimension(
    dimension: TeamCalibrationDimension,
    signals: list[TeamCalibrationSignal],
) -> TeamCalibrationMetric:
    score = _average([signal.score for signal in signals], default=0.55)
    confidence = _average([signal.confidence for signal in signals], default=0.45)
    trend = _trend(signals)
    return TeamCalibrationMetric(
        dimension=dimension,
        score=score,
        confidence=confidence,
        signal_count=len(signals),
        trend=trend,
        rationale=(
            f"{dimension.value} score {score:.2f} from {len(signals)} observable team "
            f"calibration signal{'s' if len(signals) != 1 else ''}."
        ),
    )


def _pressure_guidance(metrics: list[TeamCalibrationMetric], *, signal_count: int) -> TeamCalibrationGuidance:
    average_score = _average([metric.score for metric in metrics], default=0.55)
    average_confidence = _average([metric.confidence for metric in metrics], default=0.45)
    lowest_score = min(metric.score for metric in metrics)
    safety_metric = next(
        (metric for metric in metrics if metric.dimension == TeamCalibrationDimension.SAFETY_DISCIPLINE),
        None,
    )
    if lowest_score <= 0.4 or (safety_metric is not None and safety_metric.score <= 0.45):
        return TeamCalibrationGuidance.REDUCE_PRESSURE
    if signal_count < 3 or average_confidence < 0.55:
        return TeamCalibrationGuidance.COLLECT_MORE_EVIDENCE
    if average_score >= 0.72 and lowest_score >= 0.55:
        return TeamCalibrationGuidance.INCREASE_AFTER_REVIEW
    return TeamCalibrationGuidance.HOLD_CURRENT_PRESSURE


def _next_observation(
    guidance: TeamCalibrationGuidance,
    metrics: list[TeamCalibrationMetric],
) -> str:
    lowest = min(metrics, key=lambda metric: metric.score)
    if guidance == TeamCalibrationGuidance.REDUCE_PRESSURE:
        return "Observe safety discipline, leader handoff, and recovery before adding scenario stress."
    if guidance == TeamCalibrationGuidance.COLLECT_MORE_EVIDENCE:
        return "Capture one more observation window before changing training pressure."
    if guidance == TeamCalibrationGuidance.INCREASE_AFTER_REVIEW:
        return "Instructor may review a bounded pressure increase while continuing to watch recovery after friction."
    return f"Hold current pressure and watch {lowest.dimension.value} for the next calibration signal."


def _trend(signals: list[TeamCalibrationSignal]) -> TeamCalibrationTrend:
    if len(signals) < 2:
        return TeamCalibrationTrend.INSUFFICIENT_EVIDENCE
    delta = signals[-1].score - signals[0].score
    if delta >= 0.1:
        return TeamCalibrationTrend.IMPROVING
    if delta <= -0.1:
        return TeamCalibrationTrend.DEGRADING
    return TeamCalibrationTrend.STABLE


def _count_matches(text: str, keywords: tuple[str, ...] | str) -> int:
    if isinstance(keywords, str):
        return 1 if keywords in text else 0
    return sum(1 for keyword in keywords if keyword in text)


def _average(values: list[float], default: float) -> float:
    if not values:
        return default
    return round(sum(values) / len(values), 2)


def _clamp(value: float) -> float:
    return round(max(0.0, min(1.0, value)), 2)


_DIMENSION_SPECS: dict[TeamCalibrationDimension, dict[str, tuple[str, ...] | str]] = {
    TeamCalibrationDimension.COMMUNICATION_DISCIPLINE: {
        "label": "Communications discipline",
        "negative": ("garbled", "missed call", "radio", "comms", "acknowledge", "missed report"),
        "positive": ("readback", "confirmed", "acknowledged", "comms recovered", "clear comms"),
    },
    TeamCalibrationDimension.LEADER_HANDOFF: {
        "label": "Leader handoff",
        "negative": ("handoff", "delayed decision", "unclear tasking", "leader delay", "briefing gap"),
        "positive": ("clean handoff", "clear intent", "restated intent", "leader confirmed"),
    },
    TeamCalibrationDimension.TEMPO_MANAGEMENT: {
        "label": "Tempo management",
        "negative": ("late", "behind", "stalled", "delay", "slow", "time compression"),
        "positive": ("recovered time", "restored tempo", "on time", "kept pace"),
    },
    TeamCalibrationDimension.INFORMATION_SYNTHESIS: {
        "label": "Information synthesis",
        "negative": ("confusion", "ambiguous", "unclear", "missed second-order", "conflicting report"),
        "positive": ("cross-check", "confirmed report", "resolved ambiguity", "updated picture"),
    },
    TeamCalibrationDimension.ROLE_CLARITY: {
        "label": "Role clarity",
        "negative": ("role confusion", "unclear role", "duplicate tasking", "handoff", "unclear responsibility"),
        "positive": ("roles clarified", "assigned responsibility", "clear tasking", "readback"),
    },
    TeamCalibrationDimension.SAFETY_DISCIPLINE: {
        "label": "Safety discipline",
        "negative": ("unsafe", "near miss", "heat injury", "injury", "fratricide", "safety margin"),
        "positive": ("safety maintained", "no near miss", "halted safely", "risk controlled"),
    },
    TeamCalibrationDimension.RECOVERY_AFTER_FRICTION: {
        "label": "Recovery after friction",
        "negative": ("failed to recover", "spiraled", "stayed confused", "did not reset"),
        "positive": ("recovered", "adapted", "corrected", "reset", "confirmation checks"),
    },
}
