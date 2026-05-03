# API Contracts

Frontend implementation guidance lives in [frontend-integration.md](frontend-integration.md).

## Authentication

Operational endpoints require:

- `X-API-Key`, matching the `SYSTEM3_API_KEY` environment variable.

Production mTLS and identity policy are documented targets, not local simulations.

## Gateway

- `GET /` and `GET /app`, public operator console routes
- `GET /v1/healthz`
- `GET /v1/healthz/infrastructure`
- `GET /v1/foundry/status`
- `GET /v1/missions`
- `GET /v1/mission-context/{missionId}`
- `POST /v1/mission/assignment`
- `POST /v1/evidence/ingest`
- `GET /v1/evidence/{evidenceId}`
- `GET /v1/evidence/{evidenceId}/ingest`
- `GET /v1/mission-state/{missionId}`
- `GET /v1/missions/{missionId}/dashboard`
- `GET /v1/missions/{missionId}/observations`
- `GET /v1/missions/{missionId}/state-estimates`
- `GET /v1/missions/{missionId}/recommendations`
- `GET /v1/missions/{missionId}/decision-context`
- `POST /v1/team-calibration/capture`
- `GET /v1/missions/{missionId}/team-calibration`
- `GET /v1/scenario-injects/{injectId}`
- `GET /v1/missions/{missionId}/scenario-injects`
- `POST /v1/scenario-injects/{recommendationId}/approval`
- `POST /v1/lessons-learned/capture`
- `GET /v1/lessons/{lessonId}`
- `GET /v1/missions/{missionId}/lessons`
- `POST /v1/agentic/adapt`
- `POST /v1/coa/propose`
- `GET /v1/coa/proposals/{runId}`
- `GET /v1/coa/proposals/{runId}/approval-events`
- `POST /v1/coa/proposals/{runId}/approval`
- `POST /v1/decision-outcomes/capture`
- `GET /v1/update-events`

`GET /v1/foundry/status` reports whether the generated Foundry OSDK module and credentials are configured and importable. It also returns the configured Foundry write mode and supported action API names. It never returns tokens, client secrets, or full credential material.

`POST /v1/evidence/ingest` accepts `FieldEvidenceInput` and returns the closed-loop mission/training-state response:

- `evidenceId`
- normalized `observations`
- `stateEstimate` with latent proxy scores such as fatigue load, communication degradation, and situational confusion
- three `recommendations`:
  - `RecommendedChange`
  - `SaferFallback`
  - `HoldCurrentState`

The state estimate uses observable evidence only. It does not model or claim direct knowledge of a soldier's thoughts. Every generated recommendation includes an `evidenceBundle` with observation IDs, source refs, uncertainty, and policy checks.

Each generated recommendation also includes decision-quality metadata:

- `decisionFrame`: decision point, actor, objectives, constraints, stakeholders, reversibility, and error-cost notes
- `utility`: expected benefit, expected harm, confidence/safety/policy penalties, net utility, and rationale
- `decisionSupport`: uncertainty, calibration band, reliance guidance, value of information, and warnings

`GET /v1/mission-state/{missionId}` returns the latest stored `MissionStateEstimate` for a mission.

Mission-state read endpoints:

- `GET /v1/missions` returns the synthetic mission catalog for selectors and route discovery.
- `GET /v1/evidence/{evidenceId}` returns the durable `FieldEvidence` record.
- `GET /v1/evidence/{evidenceId}/ingest` returns the immutable ingest response originally produced for that evidence.
- `GET /v1/missions/{missionId}/dashboard` returns mission context, latest state, observations, state history, recommendations, approved injects, lessons, and latest team calibration in one frontend-ready payload.
- `GET /v1/missions/{missionId}/observations?limit=100` returns normalized observations.
- `GET /v1/missions/{missionId}/state-estimates?limit=100` returns state-estimate history.
- `GET /v1/missions/{missionId}/recommendations?limit=100` returns current recommendation state.
- `GET /v1/scenario-injects/{injectId}` returns an approved scenario-inject record with `injectId` and its approved recommendation payload.
- `GET /v1/missions/{missionId}/scenario-injects?limit=100` returns approved scenario-inject records for a mission.
- `GET /v1/lessons/{lessonId}` returns one captured lesson response.
- `GET /v1/missions/{missionId}/lessons?limit=100` returns mission lessons.

`POST /v1/team-calibration/capture` accepts `TeamCalibrationCaptureRequest`:

- `missionId`
- `teamId`
- `recordedBy`
- `observationSummary`
- `observedAt`, optional
- `sourceRefs`, optional
- `classificationMarking`

It returns `TeamCalibrationReport` with:

- `signals`, observable team-level calibration signals
- `latestSnapshot`, aggregate metrics by calibration dimension
- `latestSnapshot.pressureGuidance`, one of `IncreaseAfterReview`, `HoldCurrentPressure`, `ReducePressure`, or `CollectMoreEvidence`
- `latestSnapshot.recommendedNextObservation`

`GET /v1/missions/{missionId}/team-calibration?teamId=team-viper-31&limit=100` returns the latest stored team calibration report. Team calibration is instructor support only: it does not create personnel rankings, pass/fail judgments, or claims about thoughts or intent.

`POST /v1/scenario-injects/{recommendationId}/approval` accepts `ScenarioInjectApprovalRequest`:

- `recommendationId`
- `reviewedBy`
- `decision`, one of `Approve`, `Reject`, or `Defer`
- `justification`

Approval creates a scenario inject only when all policy checks passed. Rejection records the recommendation as rejected. Deferral records the recommendation as deferred without creating an inject. All review paths write `PlanningUpdateEvent` entries.
Approval is also blocked when `decisionSupport.relianceGuidance` is `BlockApproval`. Softer guidance such as `PreferFallback` or `CollectMoreEvidence` is recorded in the update-event payload for reviewer accountability.

`POST /v1/lessons-learned/capture` accepts `LessonCaptureRequest` and writes a lesson from an approved scenario inject plus an AAR note. The response includes the `LessonLearned` object and source refs back to the approved inject and evidence bundle.

When `DATABASE_URL` is configured, field evidence, ingest snapshots, observations, state estimates, recommendations, approved injects, lessons, and team calibration records are persisted in Postgres. Without it, mission-state records remain in memory for local demos and tests.

`POST /v1/agentic/adapt` accepts `AgenticAdaptationRequest` and requires `OPENAI_API_KEY` in the gateway environment:

- `missionId`
- `requestedBy`
- `studentId`, optional
- `voiceTranscript`, optional
- `ocrText`, optional
- `instructorNotes`, optional
- `missionMetadata`, optional scalar map
- `sourceRefs`, optional provenance refs

At least one of `voiceTranscript`, `ocrText`, or `instructorNotes` must be present. The response includes model-backed:

- `evidence`, extracted from the supplied transcript/OCR/notes
- `stateSnapshot`, with task mastery, sensemaking, critical thinking, systems thinking, fatigue load, overload risk, confidence, and rationale
- `candidateActions`, each with objective terms and a safety audit decision of `PASS`, `WARN`, or `BLOCK`
- `candidateActions[*].decisionSupport`, with uncertainty, calibration band, reliance guidance, value of information, and warnings
- `draftedRecommendations`, persisted scenario-inject recommendations derived from candidate actions for the existing human approval path
- `aarCard`, a draft instructor-facing AAR summary
- `agentTrace`, with agent names, prompt versions, response IDs, and model IDs

This endpoint drafts adaptation options only. It does not approve scenario injects; use `POST /v1/scenario-injects/{recommendationId}/approval` for the human approval boundary.
The endpoint now also persists each candidate action as a proposed `ScenarioInjectRecommendation` so model-backed adaptation uses the same durable review lifecycle as deterministic recommendations. Candidates blocked by the safety/doctrine auditor are persisted with failed policy checks and cannot be approved.

`POST /v1/coa/propose` accepts `COAProposeRequest` and returns `COAProposalResponse`:

- request fields:
  - `missionId`
  - `requestedBy`
  - `includeRehearsalScenarios`
  - `sourceRefs`, optional upstream System 1/System 2 provenance records
- `runId`
- `missionId`
- `producedAt`
- `coas`
- `rehearsalScenarios`, empty when `includeRehearsalScenarios` is false
- `sourceRefs`, aggregated from local mission context and any upstream refs
- `agentTrace`, with one result per planning agent, including guardrail warnings and metrics

Each returned COA includes `decisionFrame`, `utility`, and `decisionSupport` fields using the same shape as scenario-inject recommendations. `decisionSupport.relianceGuidance=BlockApproval` blocks COA approval; `PreferFallback` and `CollectMoreEvidence` remain reviewable but are captured in approval and update ledgers.

Each COA and rehearsal scenario includes `sourceRefs`. When another project
influences the run, callers should pass refs instead of full external records:

```json
{
  "missionId": "mission-compound-iron",
  "requestedBy": "operator.id",
  "includeRehearsalScenarios": true,
  "sourceRefs": [
    {
      "sourceSystem": "system1",
      "objectType": "Recommendation",
      "objectId": "rec-1",
      "locator": "postgres://ranger_runs/run-1#record.recommendations[0]",
      "role": "upstream_recommendation"
    },
    {
      "sourceSystem": "system2",
      "objectType": "AgentRun",
      "objectId": "system2-run-1",
      "locator": "postgres://system2_agent_runs/system2-run-1#recommendation",
      "role": "roster_recommendation",
      "sourceHash": "sha256:..."
    }
  ]
}
```

`GET /v1/coa/proposals/{runId}` returns the stored full `COAProposalResponse`.

`POST /v1/coa/proposals/{runId}/approval` accepts `COAApprovalRequest`:

- `coaId`
- `reviewedBy`
- `decision`, either `Approve` or `Reject`
- `justification`

It returns `COAApprovalResponse` and updates the stored COA state. COAs with `roeStatus=Violation` cannot be approved.

Approval review writes two append-only ledger records:

- `COAApprovalEvent`, scoped to the planning run and COA.
- `PlanningUpdateEvent`, scoped to the updated object.

Read them with:

```http
GET /v1/coa/proposals/{runId}/approval-events?limit=100
GET /v1/update-events?objectType=COA&objectId=coa-mission-compound-iron-1&limit=100
```

When `DATABASE_URL` is configured these ledgers are persisted in Postgres. When only `REDIS_URL` is configured they are checkpointed in Redis with the planning run TTL. With neither configured they remain in memory for local tests.

`GET /v1/missions/{missionId}/decision-context?limit=10` returns mission-scoped retrieved context chunks from the configured retrieval path. Locally this is backed by synthetic mission context; when pgvector or FalkorDB are configured, the response flags `usesVectorIndex` and `usesGraphContext` so callers can see which live context systems are available.

`POST /v1/decision-outcomes/capture` records postdecision calibration feedback:

- `missionId`
- `objectType`, one of `COA`, `ScenarioInject`, `ScenarioInjectRecommendation`, or `AgenticAdaptation`
- `objectId`
- `recordedBy`
- `outcomeSummary`
- `realizedBenefit`
- `realizedHarm`
- `calibration`, one of `WellCalibrated`, `Overestimated`, `Underestimated`, or `Inconclusive`

The endpoint returns a `DecisionOutcomeRecord` and appends a `PlanningUpdateEvent` for audit and future calibration analysis.

`GET /v1/healthz/infrastructure` returns safe reachability checks for configured Postgres, Redis, and FalkorDB endpoints. Passwords and full credential-bearing URLs are never returned.

## Outbound Webhooks

System 1 lessons learned:

- `POST /v1/lessons-learned`
- Payload: `LessonsLearnedBatch`
- Required header: `Idempotency-Key`

System 2 deployment outcomes:

- `POST /v1/deployment-outcomes`
- Payload: `DeploymentOutcomesBatch`
- Required header: `Idempotency-Key`
