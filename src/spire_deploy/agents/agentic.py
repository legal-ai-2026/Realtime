from __future__ import annotations

from typing import Any, Protocol

from pydantic import Field, ValidationError

from ..config import InfrastructureSettings
from ..domain.models import (
    AgenticAARCard,
    AgenticAdaptationRequest,
    AgenticAdaptationResponse,
    AgenticAgentTrace,
    AgenticCandidateAction,
    AgenticExtractedEvidence,
    AgenticObjectiveTerms,
    AgenticSafetyAudit,
    AgenticStateSnapshot,
    MissionContextResponse,
    SourceRef,
    System3Model,
)
from ..domain.provenance import context_source_refs, dedupe_source_refs, synthetic_ref
from ..logic.decision_support import agentic_decision_support
from .openai_client import AIJSONResult, OpenAIClientError, OpenAIResponsesClient

EVIDENCE_PROMPT_VERSION = "agentic-evidence-v1"
STATE_PROMPT_VERSION = "agentic-state-v1"
DIRECTOR_PROMPT_VERSION = "agentic-director-v1"
AUDITOR_PROMPT_VERSION = "agentic-auditor-v1"
AAR_PROMPT_VERSION = "agentic-aar-v1"


class AgenticAIError(RuntimeError):
    pass


class AgenticAIConfigurationError(AgenticAIError):
    pass


class AgenticModelClient(Protocol):
    model: str

    def complete_json(
        self,
        *,
        system_prompt: str,
        user_payload: dict[str, Any],
        prompt_version: str,
    ) -> AIJSONResult:
        ...


class AgenticDirectorCandidate(System3Model):
    action: str
    parameters: dict[str, Any] = Field(default_factory=dict)
    target_dimension: str
    objective_terms: AgenticObjectiveTerms
    rationale: list[str] = Field(min_length=1)


class ScenarioDirectorOutput(System3Model):
    candidate_actions: list[AgenticDirectorCandidate] = Field(min_length=1, max_length=3)


def build_agentic_engine(settings: InfrastructureSettings) -> "AgenticMissionAdaptationEngine":
    client = None
    if settings.openai_api_key:
        client = OpenAIResponsesClient(
            api_key=settings.openai_api_key,
            model=settings.openai_model,
            base_url=settings.openai_base_url,
        )
    return AgenticMissionAdaptationEngine(client=client, default_model=settings.openai_model)


class AgenticMissionAdaptationEngine:
    def __init__(self, client: AgenticModelClient | None, default_model: str = "gpt-5.4-mini") -> None:
        self.client = client
        self.default_model = default_model

    def run(
        self,
        request: AgenticAdaptationRequest,
        context: MissionContextResponse,
    ) -> AgenticAdaptationResponse:
        if self.client is None:
            raise AgenticAIConfigurationError("OPENAI_API_KEY is required for agentic adaptation")

        trace: list[AgenticAgentTrace] = []
        base_refs = dedupe_source_refs(
            [
                synthetic_ref("Mission", context.mission.mission_id, "agentic_mission_context"),
                *context_source_refs(context),
                *request.source_refs,
            ]
        )

        evidence = self._extract_evidence(request, context, base_refs, trace)
        state = self._estimate_state(request, context, evidence, trace)
        director_output = self._direct_scenarios(request, context, evidence, state, trace)
        candidates = [
            self._audit_candidate(request, context, evidence, state, candidate, trace)
            for candidate in director_output.candidate_actions
        ]
        aar_card = self._generate_aar_card(request, context, evidence, state, candidates, trace)

        return AgenticAdaptationResponse(
            mission_id=request.mission_id,
            model=self.client.model,
            evidence=evidence,
            state_snapshot=state,
            candidate_actions=candidates,
            aar_card=aar_card,
            source_refs=base_refs,
            agent_trace=trace,
        )

    def _extract_evidence(
        self,
        request: AgenticAdaptationRequest,
        context: MissionContextResponse,
        source_refs: list[SourceRef],
        trace: list[AgenticAgentTrace],
    ) -> AgenticExtractedEvidence:
        payload = self._complete(
            agent_name="EvidenceIngestAgent",
            prompt_version=EVIDENCE_PROMPT_VERSION,
            system_prompt=EVIDENCE_PROMPT,
            user_payload={
                "mission": context.mission.model_dump(mode="json", by_alias=True),
                "assignedSoldiers": [soldier.model_dump(mode="json", by_alias=True) for soldier in context.assigned_soldiers],
                "request": request.model_dump(mode="json", by_alias=True),
            },
            trace=trace,
        )
        payload.setdefault("missionId", request.mission_id)
        payload.setdefault("studentId", request.student_id)
        evidence = self._validate("EvidenceIngestAgent", AgenticExtractedEvidence, payload)
        return evidence.model_copy(
            update={
                "mission_id": request.mission_id,
                "student_id": evidence.student_id or request.student_id,
                "source_refs": source_refs,
            }
        )

    def _estimate_state(
        self,
        request: AgenticAdaptationRequest,
        context: MissionContextResponse,
        evidence: AgenticExtractedEvidence,
        trace: list[AgenticAgentTrace],
    ) -> AgenticStateSnapshot:
        payload = self._complete(
            agent_name="CognitiveStateEstimatorAgent",
            prompt_version=STATE_PROMPT_VERSION,
            system_prompt=STATE_PROMPT,
            user_payload={
                "mission": context.mission.model_dump(mode="json", by_alias=True),
                "evidence": evidence.model_dump(mode="json", by_alias=True),
                "requestMetadata": request.mission_metadata,
            },
            trace=trace,
        )
        payload.setdefault("missionId", request.mission_id)
        payload.setdefault("studentId", evidence.student_id or request.student_id)
        state = self._validate("CognitiveStateEstimatorAgent", AgenticStateSnapshot, payload)
        return state.model_copy(
            update={
                "mission_id": request.mission_id,
                "student_id": state.student_id or evidence.student_id or request.student_id,
                "evidence_refs": evidence.source_refs,
            }
        )

    def _direct_scenarios(
        self,
        request: AgenticAdaptationRequest,
        context: MissionContextResponse,
        evidence: AgenticExtractedEvidence,
        state: AgenticStateSnapshot,
        trace: list[AgenticAgentTrace],
    ) -> ScenarioDirectorOutput:
        payload = self._complete(
            agent_name="ScenarioDirectorAgent",
            prompt_version=DIRECTOR_PROMPT_VERSION,
            system_prompt=SCENARIO_DIRECTOR_PROMPT,
            user_payload={
                "mission": context.mission.model_dump(mode="json", by_alias=True),
                "roeRules": [rule.model_dump(mode="json", by_alias=True) for rule in context.roe_rules],
                "terrainFeatures": [feature.model_dump(mode="json", by_alias=True) for feature in context.terrain_features],
                "evidence": evidence.model_dump(mode="json", by_alias=True),
                "stateSnapshot": state.model_dump(mode="json", by_alias=True),
                "allowedActionFamilies": [
                    "ambiguity_injection",
                    "time_pressure_change",
                    "information_degradation",
                    "role_rotation",
                    "environmental_modulation",
                    "support_or_constraint_change",
                ],
            },
            trace=trace,
        )
        return self._validate("ScenarioDirectorAgent", ScenarioDirectorOutput, payload)

    def _audit_candidate(
        self,
        request: AgenticAdaptationRequest,
        context: MissionContextResponse,
        evidence: AgenticExtractedEvidence,
        state: AgenticStateSnapshot,
        candidate: AgenticDirectorCandidate,
        trace: list[AgenticAgentTrace],
    ) -> AgenticCandidateAction:
        payload = self._complete(
            agent_name="SafetyDoctrineAuditorAgent",
            prompt_version=AUDITOR_PROMPT_VERSION,
            system_prompt=SAFETY_AUDITOR_PROMPT,
            user_payload={
                "mission": context.mission.model_dump(mode="json", by_alias=True),
                "roeRules": [rule.model_dump(mode="json", by_alias=True) for rule in context.roe_rules],
                "evidence": evidence.model_dump(mode="json", by_alias=True),
                "stateSnapshot": state.model_dump(mode="json", by_alias=True),
                "candidate": candidate.model_dump(mode="json", by_alias=True),
            },
            trace=trace,
        )
        audit = self._validate("SafetyDoctrineAuditorAgent", AgenticSafetyAudit, payload)
        return AgenticCandidateAction(
            action=candidate.action,
            parameters=candidate.parameters,
            target_dimension=candidate.target_dimension,
            objective_terms=candidate.objective_terms,
            rationale=candidate.rationale,
            evidence_refs=evidence.source_refs,
            safety_audit=audit,
            decision_support=agentic_decision_support(
                objective_terms=candidate.objective_terms,
                safety_audit=audit,
            ),
        )

    def _generate_aar_card(
        self,
        request: AgenticAdaptationRequest,
        context: MissionContextResponse,
        evidence: AgenticExtractedEvidence,
        state: AgenticStateSnapshot,
        candidates: list[AgenticCandidateAction],
        trace: list[AgenticAgentTrace],
    ) -> AgenticAARCard:
        payload = self._complete(
            agent_name="AARAgent",
            prompt_version=AAR_PROMPT_VERSION,
            system_prompt=AAR_PROMPT,
            user_payload={
                "mission": context.mission.model_dump(mode="json", by_alias=True),
                "evidence": evidence.model_dump(mode="json", by_alias=True),
                "stateSnapshot": state.model_dump(mode="json", by_alias=True),
                "candidateActions": [candidate.model_dump(mode="json", by_alias=True) for candidate in candidates],
                "requestedBy": request.requested_by,
            },
            trace=trace,
        )
        return self._validate("AARAgent", AgenticAARCard, payload)

    def _complete(
        self,
        *,
        agent_name: str,
        prompt_version: str,
        system_prompt: str,
        user_payload: dict[str, Any],
        trace: list[AgenticAgentTrace],
    ) -> dict[str, Any]:
        assert self.client is not None
        try:
            result = self.client.complete_json(
                system_prompt=system_prompt,
                user_payload=user_payload,
                prompt_version=prompt_version,
            )
        except OpenAIClientError as exc:
            raise AgenticAIError(str(exc)) from exc
        trace.append(
            AgenticAgentTrace(
                agent_name=agent_name,
                prompt_version=prompt_version,
                model=result.model,
                status="Succeeded",
                summary="Model returned strict JSON for typed validation.",
                response_id=result.response_id,
            )
        )
        return result.payload

    @staticmethod
    def _validate(agent_name: str, model_type: type[System3Model], payload: dict[str, Any]):
        payload = _unwrap_payload(model_type.__name__, payload)
        payload = _normalize_payload(model_type.__name__, payload)
        try:
            return model_type.model_validate(payload)
        except ValidationError as exc:
            raise AgenticAIError(f"{agent_name} returned invalid JSON for {model_type.__name__}: {exc}") from exc


def _unwrap_payload(model_name: str, payload: dict[str, Any]) -> dict[str, Any]:
    wrapper_keys = {
        "AgenticExtractedEvidence": "evidence",
        "AgenticStateSnapshot": "stateSnapshot",
        "ScenarioDirectorOutput": "scenarioDirector",
        "AgenticSafetyAudit": "safetyAudit",
        "AgenticAARCard": "aarCard",
    }
    key = wrapper_keys.get(model_name)
    if key and isinstance(payload.get(key), dict):
        return payload[key]
    return payload


def _normalize_payload(model_name: str, payload: dict[str, Any]) -> dict[str, Any]:
    normalized = dict(payload)
    if model_name == "AgenticExtractedEvidence":
        for key in [
            "observedTasks",
            "observedFailures",
            "observedStrengths",
            "freeTextEvidence",
            "timestamps",
            "missingFields",
        ]:
            normalized[key] = _as_string_list(normalized.get(key))
        normalized["sourceRefs"] = []
        normalized["evaluatorConfidence"] = _as_probability(normalized.get("evaluatorConfidence"), default=0.55)
        return normalized

    if model_name == "AgenticStateSnapshot":
        for key in [
            "taskMastery",
            "sensemaking",
            "criticalThinking",
            "systemsThinking",
            "fatigueLoad",
            "overloadRisk",
            "confidence",
        ]:
            normalized[key] = _as_probability(normalized.get(key), default=0.5)
        normalized["rationale"] = _as_string(normalized.get("rationale"), "State estimate generated from observable evidence.")
        normalized["evidenceRefs"] = []
        return normalized

    if model_name == "ScenarioDirectorOutput":
        actions = normalized.get("candidateActions") or normalized.get("candidate_actions") or normalized.get("actions")
        if isinstance(actions, list):
            normalized["candidateActions"] = [_normalize_candidate_payload(action) for action in actions if isinstance(action, dict)]
        return normalized

    if model_name == "AgenticSafetyAudit":
        reasons = _as_string_list(normalized.get("reasons"))
        decision = _as_string(normalized.get("decision", normalized.get("verdict")), "WARN").upper()
        reason_code = _as_optional_string(normalized.get("reasonCode", normalized.get("reason_code")))
        return {
            "decision": decision if decision in {"PASS", "WARN", "BLOCK"} else "WARN",
            "reasonCode": reason_code or ("model_block" if decision == "BLOCK" else None),
            "explanation": _as_string(
                normalized.get("explanation"),
                "; ".join(reasons) if reasons else "Safety audit completed.",
            ),
            "doctrineRefs": _as_string_list(normalized.get("doctrineRefs", normalized.get("doctrine_refs"))),
        }

    if model_name == "AgenticAARCard":
        return {
            "strengths": _as_string_list(normalized.get("strengths")),
            "weaknesses": _as_string_list(normalized.get("weaknesses")),
            "nextTrainingObjectives": _as_string_list(normalized.get("nextTrainingObjectives")),
            "stateDeltas": _normalize_state_deltas(normalized.get("stateDeltas")),
        }

    return normalized


def _normalize_candidate_payload(payload: dict[str, Any]) -> dict[str, Any]:
    normalized = dict(payload)
    normalized["action"] = _as_string(normalized.get("action"), "candidate_training_modification")
    normalized["targetDimension"] = _as_string(normalized.get("targetDimension"), "trainingState")
    normalized["parameters"] = _normalize_parameters(normalized.get("parameters"))
    normalized["rationale"] = _as_string_list(normalized.get("rationale"))
    terms = dict(normalized.get("objectiveTerms") or {})
    terms = {
        "learningGain": terms.get("learningGain", terms.get("learning")),
        "transferGain": terms.get("transferGain", terms.get("transfer")),
        "fatigueRisk": terms.get("fatigueRisk", terms.get("fatigue")),
        "safetyRisk": terms.get("safetyRisk", terms.get("safety")),
        "fairnessPenalty": terms.get("fairnessPenalty", terms.get("fairnessRisk", terms.get("fairness"))),
        "confidencePenalty": terms.get("confidencePenalty", terms.get("uncertainty", terms.get("confidencePenalty"))),
        "objectiveScore": terms.get("objectiveScore", terms.get("score")),
    }
    for key in [
        "learningGain",
        "transferGain",
        "fatigueRisk",
        "safetyRisk",
        "fairnessPenalty",
        "confidencePenalty",
    ]:
        terms[key] = _as_probability(terms.get(key), default=0.0)
    terms["objectiveScore"] = _objective_score(terms) if terms.get("objectiveScore") is None else _as_float(terms.get("objectiveScore"), 0.0)
    normalized["objectiveTerms"] = terms
    return normalized


def _objective_score(terms: dict[str, Any]) -> float:
    return round(
        _as_float(terms.get("learningGain"), 0.0)
        + _as_float(terms.get("transferGain"), 0.0)
        - _as_float(terms.get("fatigueRisk"), 0.0)
        - _as_float(terms.get("safetyRisk"), 0.0)
        - _as_float(terms.get("fairnessPenalty"), 0.0)
        - _as_float(terms.get("confidencePenalty"), 0.0),
        2,
    )


def _normalize_parameters(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    return {str(key): _normalize_parameter_value(item) for key, item in value.items()}


def _normalize_state_deltas(value: Any) -> dict[str, float]:
    if not isinstance(value, dict):
        return {}
    return {str(key): _as_float(item, 0.0) for key, item in value.items()}


def _normalize_parameter_value(value: Any) -> Any:
    if value is None or isinstance(value, str | int | float | bool):
        return value
    if isinstance(value, list):
        return [_normalize_parameter_value(item) for item in value if item is None or isinstance(item, str | int | float | bool)]
    return str(value)


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _as_string_list(value: Any) -> list[str]:
    items = _as_list(value)
    strings: list[str] = []
    for item in items:
        if item is None:
            continue
        if isinstance(item, str):
            strings.append(item)
        elif isinstance(item, dict):
            strings.append(_string_from_object(item))
        else:
            strings.append(str(item))
    return strings


def _as_optional_string(value: Any) -> str | None:
    if value is None:
        return None
    return _as_string(value, "")


def _as_string(value: Any, default: str) -> str:
    if value is None:
        return default
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return _string_from_object(value)
    return str(value)


def _string_from_object(value: dict[str, Any]) -> str:
    for key in ["text", "summary", "event", "description", "note", "value", "timestamp"]:
        item = value.get(key)
        if isinstance(item, str) and item:
            return item
    return str(value)


def _as_probability(value: Any, default: float) -> float:
    parsed = _as_float(value, default)
    return max(0.0, min(1.0, parsed))


def _as_float(value: Any, default: float) -> float:
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        normalized = value.strip().lower()
        labels = {
            "none": 0.0,
            "very low": 0.1,
            "low": 0.25,
            "medium-low": 0.4,
            "medium": 0.55,
            "moderate": 0.55,
            "medium-high": 0.7,
            "high": 0.82,
            "very high": 0.92,
        }
        if normalized in labels:
            return labels[normalized]
        try:
            return float(normalized)
        except ValueError:
            return default
    return default


EVIDENCE_PROMPT = """
You are the Evidence Ingest extractor for a military training adaptation system.
Use only the provided transcript, OCR text, instructor notes, and mission context.
Do not infer protected attributes.
Do not grade the student or make formal pass/fail personnel judgments.
Return JSON matching AgenticExtractedEvidence:
missionId, studentId, role, observedTasks, observedFailures, observedStrengths,
evaluatorConfidence, freeTextEvidence, timestamps, missingFields, sourceRefs.
All confidence and score fields must be numbers between 0 and 1.
All plural fields must be arrays, even when there is only one item.
Use null for unknown scalar fields and missingFields for absent evidence.
"""

STATE_PROMPT = """
You are the Cognitive State Estimator for instructor decision support.
Estimate latent training-support dimensions from observable evidence only:
taskMastery, sensemaking, criticalThinking, systemsThinking, fatigueLoad,
overloadRisk, and confidence.
Do not claim to know thoughts, intent, personality, or formal evaluation status.
Return JSON matching AgenticStateSnapshot with a concise rationale.
All state dimensions and confidence must be numbers between 0 and 1.
"""

SCENARIO_DIRECTOR_PROMPT = """
You are the Scenario Director.
Choose one to three candidate scenario changes from the allowed action families only.
Optimize expected learning and transfer while penalizing fatigue, safety risk,
fairness risk, and uncertainty. Keep changes instructor-approvable and doctrine-safe.
Return JSON with candidateActions. Each candidate needs action, parameters,
targetDimension, objectiveTerms, and rationale.
All objectiveTerms values must be numbers; rationale must be an array.
"""

SAFETY_AUDITOR_PROMPT = """
You are the Safety / Doctrine Auditor.
Review one candidate training modification and return PASS, WARN, or BLOCK.
Tie reasons to fatigue stacking, environmental danger, role overload,
cumulative stress, unsupported evidence, doctrine mismatch, or human approval.
Never allow autonomous execution. Return JSON matching AgenticSafetyAudit.
doctrineRefs must be an array.
"""

AAR_PROMPT = """
You are the AAR Agent.
Draft a short instructor-facing AAR card from evidence, state, and candidate actions.
Emphasize strengths, weaknesses, next training objectives, and state deltas.
Do not treat the estimates as formal grading or personnel selection.
Return JSON matching AgenticAARCard.
strengths, weaknesses, and nextTrainingObjectives must be arrays.
"""
