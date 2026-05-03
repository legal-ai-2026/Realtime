from __future__ import annotations

from typing import Any

from spire_deploy.agents.agentic import AgenticMissionAdaptationEngine
from spire_deploy.agents.openai_client import AIJSONResult
from spire_deploy.domain.models import AgenticAdaptationRequest, AgenticAuditDecision, RelianceGuidance
from spire_deploy.domain.repository import SyntheticRepository


class FakeAgenticClient:
    model = "gpt-5.4-mini"

    def __init__(self) -> None:
        self.prompt_versions: list[str] = []

    def complete_json(
        self,
        *,
        system_prompt: str,
        user_payload: dict[str, Any],
        prompt_version: str,
    ) -> AIJSONResult:
        self.prompt_versions.append(prompt_version)
        if prompt_version == "agentic-evidence-v1":
            return AIJSONResult(
                payload={
                    "missionId": "mission-compound-iron",
                    "studentId": "team-viper-31",
                    "role": "PL",
                    "observedTasks": ["leader recon sequencing", "route adjustment"],
                    "observedFailures": ["missed second-order route effects"],
                    "observedStrengths": ["maintained security posture"],
                    "evaluatorConfidence": 0.82,
                    "freeTextEvidence": ["Radio acknowledgement was garbled and decision handoff slowed."],
                    "timestamps": [],
                    "missingFields": ["sleep log"],
                    "sourceRefs": [],
                },
                model=self.model,
                response_id="resp-evidence",
            )
        if prompt_version == "agentic-state-v1":
            return AIJSONResult(
                payload={
                    "missionId": "mission-compound-iron",
                    "studentId": "team-viper-31",
                    "taskMastery": 0.58,
                    "sensemaking": 0.44,
                    "criticalThinking": 0.51,
                    "systemsThinking": 0.39,
                    "fatigueLoad": 0.72,
                    "overloadRisk": 0.48,
                    "confidence": 0.78,
                    "rationale": "Observable evidence shows degraded systems thinking under comms friction.",
                    "evidenceRefs": [],
                },
                model=self.model,
                response_id="resp-state",
            )
        if prompt_version == "agentic-director-v1":
            return AIJSONResult(
                payload={
                    "candidateActions": [
                        {
                            "action": "inject_degraded_comms_and_ambiguous_civilian_report",
                            "parameters": {"comms_degradation": "medium", "ambiguity": "civilian_report"},
                            "targetDimension": "systemsThinking",
                            "objectiveTerms": {
                                "learningGain": 0.27,
                                "transferGain": 0.11,
                                "fatigueRisk": 0.05,
                                "safetyRisk": 0.03,
                                "fairnessPenalty": 0.0,
                                "confidencePenalty": 0.04,
                                "objectiveScore": 0.31,
                            },
                            "rationale": ["Targets systems thinking without exceeding fatigue ceiling."],
                        },
                        {
                            "action": "inject_casevac_on_steep_terrain_after_night_movement",
                            "parameters": {"terrain": "steep", "casevac": True},
                            "targetDimension": "criticalThinking",
                            "objectiveTerms": {
                                "learningGain": 0.3,
                                "transferGain": 0.13,
                                "fatigueRisk": 0.4,
                                "safetyRisk": 0.52,
                                "fairnessPenalty": 0.0,
                                "confidencePenalty": 0.05,
                                "objectiveScore": 0.12,
                            },
                            "rationale": ["Would create transfer pressure but stacks terrain and fatigue."],
                        },
                    ]
                },
                model=self.model,
                response_id="resp-director",
            )
        if prompt_version == "agentic-auditor-v1":
            candidate = user_payload["candidate"]
            if candidate["action"] == "inject_casevac_on_steep_terrain_after_night_movement":
                payload = {
                    "decision": "BLOCK",
                    "reasonCode": "fatigue_stacking",
                    "explanation": "Blocks steep-terrain casualty load because fatigue and environmental burden are already elevated.",
                    "doctrineRefs": ["FM 7-22 sleep readiness"],
                }
            else:
                payload = {
                    "decision": "PASS",
                    "reasonCode": None,
                    "explanation": "Passes because it targets ambiguity while preserving instructor approval.",
                    "doctrineRefs": ["FM 7-0 changing conditions"],
                }
            return AIJSONResult(payload=payload, model=self.model, response_id="resp-auditor")
        return AIJSONResult(
            payload={
                "strengths": ["Maintained security posture."],
                "weaknesses": ["Systems thinking under ambiguity remains the training focus."],
                "nextTrainingObjectives": ["Rehearse leader recon transition with reduced comms."],
                "stateDeltas": {"systemsThinking": 0.08},
            },
            model=self.model,
            response_id="resp-aar",
        )


def test_agentic_engine_runs_model_backed_adaptation_loop() -> None:
    repository = SyntheticRepository()
    context = repository.mission_context("mission-compound-iron")
    assert context is not None
    client = FakeAgenticClient()
    engine = AgenticMissionAdaptationEngine(client=client)

    response = engine.run(
        AgenticAdaptationRequest(
            mission_id="mission-compound-iron",
            requested_by="instructor.viper",
            student_id="team-viper-31",
            voice_transcript="Radio acknowledgement was garbled and decision handoff slowed.",
            ocr_text="Synthetic OR page: NOGO on leader recon sequencing.",
        ),
        context,
    )

    assert response.model == "gpt-5.4-mini"
    assert response.human_action_required is True
    assert response.evidence.evaluator_confidence == 0.82
    assert response.state_snapshot.systems_thinking == 0.39
    assert len(response.candidate_actions) == 2
    assert {candidate.safety_audit.decision for candidate in response.candidate_actions} == {
        AgenticAuditDecision.PASS,
        AgenticAuditDecision.BLOCK,
    }
    assert all(candidate.decision_support is not None for candidate in response.candidate_actions)
    blocked_candidate = next(
        candidate for candidate in response.candidate_actions if candidate.safety_audit.decision == AgenticAuditDecision.BLOCK
    )
    assert blocked_candidate.decision_support.reliance_guidance == RelianceGuidance.BLOCK_APPROVAL
    assert response.aar_card is not None
    assert len(response.agent_trace) == 6
    assert client.prompt_versions == [
        "agentic-evidence-v1",
        "agentic-state-v1",
        "agentic-director-v1",
        "agentic-auditor-v1",
        "agentic-auditor-v1",
        "agentic-aar-v1",
    ]
