# Frontend Integration Guide

This guide is for a frontend that consumes the System 3 Operations Gateway. The frontend should act as a mission/training-state console: it sends stable IDs and field evidence, displays grounded state estimates and recommendations, and routes consequential changes through human approval.

System 3 is not a chatbot and does not infer soldier thoughts. It estimates mission and human-performance state from observable proxies and always exposes evidence, uncertainty, policy checks, and approval state.

## Runtime Contract

Local API service:

```text
uvicorn spire_deploy.gateway.main:app --reload
```

Default local URL:

```text
http://127.0.0.1:8000
```

Served operator console:

```text
http://127.0.0.1:8000/app
```

Required header for operational endpoints:

```http
X-API-Key: <SYSTEM3_API_KEY>
```

Public endpoint:

```http
GET /v1/healthz
GET /
GET /app
```

Protected endpoints:

```http
GET  /v1/healthz/infrastructure
GET  /v1/foundry/status
GET  /v1/missions
GET  /v1/mission-context/{missionId}
POST /v1/mission/assignment
POST /v1/evidence/ingest
GET  /v1/evidence/{evidenceId}
GET  /v1/evidence/{evidenceId}/ingest
GET  /v1/mission-state/{missionId}
GET  /v1/missions/{missionId}/dashboard
GET  /v1/missions/{missionId}/observations
GET  /v1/missions/{missionId}/state-estimates
GET  /v1/missions/{missionId}/recommendations
GET  /v1/missions/{missionId}/decision-context
GET  /v1/scenario-injects/{injectId}
GET  /v1/missions/{missionId}/scenario-injects
POST /v1/scenario-injects/{recommendationId}/approval
POST /v1/lessons-learned/capture
GET  /v1/lessons/{lessonId}
GET  /v1/missions/{missionId}/lessons
POST /v1/agentic/adapt
POST /v1/coa/propose
GET  /v1/coa/proposals/{runId}
GET  /v1/coa/proposals/{runId}/approval-events
POST /v1/coa/proposals/{runId}/approval
POST /v1/decision-outcomes/capture
GET  /v1/update-events
```

API JSON uses `camelCase`. Python source models use `snake_case`, but frontend payloads and responses use aliases like `missionId`, `stateEstimate`, `sourceRefs`, and `classificationMarking`.

## Frontend Responsibilities

The frontend should:

- Send IDs, not assembled operational context. For example send `missionId`, `runId`, `coaId`, `recommendationId`, and `approvedInjectId`.
- Display source references, evidence bundles, uncertainty, confidence, policy checks, and classification markings near generated outputs.
- Display decision-frame, utility, value-of-information, and reliance-guidance fields near COAs and scenario-inject recommendations.
- Preserve the human approval gate for COAs and scenario injects.
- Offer approve, reject, and defer/hold-current-state style workflows rather than one-click automation.
- Never label latent state as a soldier thought or intent. Use labels like `fatigue load`, `communication degradation`, `situational confusion`, and `leadership stress`.
- Treat Redis/in-memory state as local/demo state. When `DATABASE_URL` is configured, Postgres is the durable backend for planning runs, mission-state evidence, recommendations, injects, lessons, and ledgers.

## Recommended Screens

### Mission Dashboard

Load:

```http
GET /v1/missions/{missionId}/dashboard
GET /v1/mission-context/{missionId}
GET /v1/mission-state/{missionId}
GET /v1/missions/{missionId}/team-calibration
```

Use `GET /v1/missions/{missionId}/dashboard` as the main route loader when possible. It returns mission context plus the latest state, observations, state history, recommendations, approved injects, lessons, and latest team calibration in one payload.

Use `GET /v1/missions/{missionId}/decision-context` when a screen needs retrieved snippets and source references that influenced COA generation.

Use `GET /v1/missions` before loading the dashboard to populate the mission selector.

Show:

- mission name, objective, phase, area of operations, classification ceiling
- assigned soldiers by ID/name/rank/role
- ROE rules and intel report summaries
- latest mission-state metric cards
- latest team calibration pressure guidance when present
- active recommendation cards
- audit/update drawer fed by `GET /v1/update-events`

If no mission state exists yet, `GET /v1/mission-state/{missionId}` returns `404`; show an empty state prompting evidence ingest.

### Team Calibration Panel

Capture instructor observations about team-level calibration:

```http
POST /v1/team-calibration/capture
```

Request:

```json
{
  "missionId": "mission-compound-iron",
  "teamId": "team-viper-31",
  "recordedBy": "instructor.viper",
  "observationSummary": "Radio acknowledgement was garbled but the team recovered with confirmation checks.",
  "sourceRefs": [],
  "classificationMarking": "UNCLASSIFIED"
}
```

Render the response as team-level instructor support only. The important fields are `latestSnapshot.metrics`, `latestSnapshot.pressureGuidance`, and `latestSnapshot.recommendedNextObservation`. Do not use this response for personnel ranking or pass/fail assessment.

### Evidence Ingest Panel

Submit typed field evidence:

```http
POST /v1/evidence/ingest
```

Request:

```json
{
  "missionId": "mission-compound-iron",
  "reportedBy": "instructor.viper",
  "sourceType": "InstructorObservation",
  "evidenceText": "Radio acknowledgement was garbled and delayed decision handoff slowed movement.",
  "sourceRefs": [],
  "classificationMarking": "UNCLASSIFIED"
}
```

Response:

```json
{
  "evidenceId": "evidence-...",
  "missionId": "mission-compound-iron",
  "observations": [],
  "stateEstimate": {
    "stateEstimateId": "state-estimate-...",
    "missionId": "mission-compound-iron",
    "producedAt": "2026-05-03T00:00:00Z",
    "metrics": [],
    "sourceRefs": [],
    "classificationMarking": "UNCLASSIFIED"
  },
  "recommendations": []
}
```

The frontend should immediately update:

- observation list
- state metric panel
- recommendation cards
- update ledger drawer

Read back persisted evidence and the immutable ingest response with:

```http
GET /v1/evidence/{evidenceId}
GET /v1/evidence/{evidenceId}/ingest
```

`GET /v1/evidence/{evidenceId}` returns the raw submitted `FieldEvidence` record. `GET /v1/evidence/{evidenceId}/ingest` returns the original closed-loop output from ingest, so it remains stable even if a recommendation is later approved or rejected.

Mission-scoped lists:

```http
GET /v1/missions/{missionId}/observations?limit=100
GET /v1/missions/{missionId}/state-estimates?limit=100
GET /v1/missions/{missionId}/recommendations?limit=100
```

Use these to hydrate tabs or route-level cache after refresh. `recommendations` is the current recommendation state, so approved/rejected items may differ from the immutable ingest response.

### Mission-State Panel

State estimates include metrics like:

```json
{
  "dimension": "CommunicationDegradation",
  "score": 0.55,
  "confidence": 0.62,
  "rationale": "CommunicationDegradation score 0.55 from observable proxies: Communications, Leadership.",
  "sourceRefs": []
}
```

Display:

- `score` as the current burden/risk level
- `confidence` separately from score
- `rationale` as explanation text
- source refs in an expandable evidence drawer

Suggested UI labels:

```text
Fatigue load
Communication degradation
Situational confusion
Leadership stress
Tempo loss
Safety margin risk
```

Avoid labels like:

```text
What the soldier is thinking
Intent inferred
Mindset detected
```

### Scenario-Inject Recommendation Cards

Each evidence ingest returns three recommendation alternatives:

- `RecommendedChange`
- `SaferFallback`
- `HoldCurrentState`

Each card should show:

- title
- recommendation kind
- scenario family
- training objective
- summary
- expected learning value
- safety risk
- confidence
- state
- policy checks
- evidence bundle
- decision frame
- utility and net utility
- decision support with reliance guidance, calibration band, warnings, and value of information
- classification marking

Recommendation approval:

```http
POST /v1/scenario-injects/{recommendationId}/approval
```

Approve request:

```json
{
  "recommendationId": "scenario-rec-...",
  "reviewedBy": "commander.viper",
  "decision": "Approve",
  "justification": "Approved bounded communications inject."
}
```

If `decisionSupport.relianceGuidance` is `BlockApproval`, the approval endpoint rejects the request. `PreferFallback` and `CollectMoreEvidence` should be visible to the reviewer but are not automatic blocks.

Reject request:

```json
{
  "recommendationId": "scenario-rec-...",
  "reviewedBy": "commander.viper",
  "decision": "Reject",
  "justification": "Not appropriate for current safety posture."
}
```

Defer request:

```json
{
  "recommendationId": "scenario-rec-...",
  "reviewedBy": "commander.viper",
  "decision": "Defer",
  "justification": "Collect another observation window before changing the scenario."
}
```

Approval response:

```json
{
  "injectId": "inject-...",
  "recommendation": {
    "recommendationId": "scenario-rec-...",
    "state": "Approved"
  },
  "reviewedBy": "commander.viper",
  "decision": "Approve",
  "justification": "Approved bounded communications inject."
}
```

If approval succeeds, store `injectId`; it is required for lesson capture. Reject and defer responses return `injectId: null` and keep the review attached to the recommendation object.

If policy checks fail, the backend returns `400`. The frontend should keep the card in `Proposed` state and show the failed policy checks.

Read approved injects with:

```http
GET /v1/scenario-injects/{injectId}
GET /v1/missions/{missionId}/scenario-injects?limit=100
```

Treat `injectId` as the durable execution/approval object ID and `recommendationId` as the draft option that produced it. The approved-inject read endpoints return `ScenarioInjectRecord`:

```json
{
  "injectId": "inject-...",
  "recommendation": {
    "recommendationId": "scenario-rec-...",
    "state": "Approved"
  }
}
```

### Agentic Adaptation Panel

Enable the panel only when the gateway is configured with `OPENAI_API_KEY`. The frontend should never collect or transmit the OpenAI key; the gateway owns model credentials.

```http
POST /v1/agentic/adapt
```

Request:

```json
{
  "missionId": "mission-compound-iron",
  "requestedBy": "instructor.viper",
  "studentId": "team-viper-31",
  "voiceTranscript": "Radio acknowledgement was garbled and delayed decision handoff slowed movement.",
  "ocrText": "Synthetic OR page: NOGO on leader recon sequencing.",
  "instructorNotes": "Generate instructor decision support only.",
  "missionMetadata": {
    "trainingMode": true
  },
  "sourceRefs": []
}
```

Display:

- extracted evidence and missing fields
- latent state estimates and confidence
- candidate action objective terms
- persisted `draftedRecommendations` for the normal scenario-inject review path
- `PASS`, `WARN`, or `BLOCK` safety audit decisions
- AAR preview
- agent trace with prompt versions and model ID

Do not render an execute button from this response. The output is a draft adaptation recommendation and still requires the normal instructor approval flow.

### Decision Outcomes

After a COA or scenario inject is exercised, capture realized performance with:

```http
POST /v1/decision-outcomes/capture
```

Use this for calibration and after-action review. It records outcome evidence in the update ledger; it does not mutate the original COA or recommendation.

### Lesson Capture

After an approved scenario inject and AAR note:

```http
POST /v1/lessons-learned/capture
```

Request:

```json
{
  "missionId": "mission-compound-iron",
  "approvedInjectId": "inject-...",
  "recordedBy": "instructor.viper",
  "aarNote": "Team recovered comms discipline after explicit confirmation checks.",
  "classificationMarking": "UNCLASSIFIED"
}
```

Response:

```json
{
  "lesson": {
    "lessonId": "lesson-mission-compound-iron-...",
    "missionId": "mission-compound-iron",
    "category": "Communications",
    "severity": "Medium",
    "observation": "Team recovered comms discipline after explicit confirmation checks.",
    "recommendation": "Next rehearsal should account for CommunicationsLoss effects observed during approved inject inject-....",
    "sourceEventId": "inject-...",
    "classificationMarking": "UNCLASSIFIED"
  },
  "sourceRefs": []
}
```

Read captured lessons with:

```http
GET /v1/lessons/{lessonId}
GET /v1/missions/{missionId}/lessons?limit=100
```

### COA Planning

COA proposal:

```http
POST /v1/coa/propose
```

Request:

```json
{
  "missionId": "mission-compound-iron",
  "requestedBy": "operator.id",
  "includeRehearsalScenarios": true,
  "sourceRefs": []
}
```

Response includes:

- `runId`
- `missionId`
- `producedAt`
- `coas`
- `rehearsalScenarios`
- `sourceRefs`
- `agentTrace`

The frontend should persist `runId` in route state or URL state. Fetch stored full proposal:

```http
GET /v1/coa/proposals/{runId}
```

COA approval:

```http
POST /v1/coa/proposals/{runId}/approval
```

Request:

```json
{
  "coaId": "coa-mission-compound-iron-1",
  "reviewedBy": "commander.id",
  "decision": "Approve",
  "justification": "Approved after human review."
}
```

Approval is blocked for `roeStatus=Violation`.

### Audit And Update Ledgers

COA approval ledger:

```http
GET /v1/coa/proposals/{runId}/approval-events?limit=100
```

Generic update ledger:

```http
GET /v1/update-events?objectType=ScenarioInject&objectId=inject-...&limit=100
GET /v1/update-events?objectType=MissionStateEstimate&objectId=state-estimate-...&limit=100
GET /v1/update-events?objectType=LessonLearned&objectId=lesson-...&limit=100
```

Use update events to populate an audit drawer. Each event contains:

- `updateId`
- `appId`
- `actorId`
- `objectType`
- `objectId`
- `operation`
- `sourceRefs`
- `reason`
- `occurredAt`
- `payload`

## TypeScript Shapes

Use these as frontend starter types. Keep them close to the OpenAPI schema generated by FastAPI.

```ts
export type ClassificationMarking = "UNCLASSIFIED" | "CUI" | "FOUO";
export type ApprovalDecision = "Approve" | "Reject";
export type ScenarioInjectApprovalDecision = ApprovalDecision | "Defer";
export type RecommendationKind = "RecommendedChange" | "SaferFallback" | "HoldCurrentState";
export type ScenarioInjectState = "Proposed" | "Approved" | "Rejected" | "Deferred";
export type AgenticAuditDecision = "PASS" | "WARN" | "BLOCK";
export type ScalarValue = string | number | boolean | null;

export interface SourceRef {
  sourceSystem: string;
  objectType: string;
  objectId: string;
  locator: string;
  role?: string | null;
  recordVersion?: number | null;
  recordHash?: string | null;
  sourceHash?: string | null;
  fieldPath?: string | null;
}

export interface PolicyCheck {
  name: string;
  passed: boolean;
  detail: string;
}

export interface FieldEvidenceInput {
  missionId: string;
  reportedBy: string;
  evidenceText: string;
  sourceType:
    | "VoiceNote"
    | "SITREP"
    | "AARNote"
    | "Checklist"
    | "Telemetry"
    | "Weather"
    | "InstructorObservation";
  observedAt?: string;
  sourceRefs?: SourceRef[];
  classificationMarking?: ClassificationMarking;
}

export interface FieldEvidence {
  evidenceId: string;
  missionId: string;
  reportedBy: string;
  evidenceText: string;
  sourceType:
    | "VoiceNote"
    | "SITREP"
    | "AARNote"
    | "Checklist"
    | "Telemetry"
    | "Weather"
    | "InstructorObservation";
  observedAt: string;
  sourceRefs: SourceRef[];
  classificationMarking: ClassificationMarking;
}

export interface Observation {
  observationId: string;
  missionId: string;
  observationType:
    | "Communications"
    | "Navigation"
    | "Fatigue"
    | "Leadership"
    | "Tempo"
    | "Safety"
    | "Weather"
    | "TaskPerformance";
  summary: string;
  confidence: number;
  sourceRefs: SourceRef[];
  classificationMarking: ClassificationMarking;
}

export interface StateMetric {
  dimension:
    | "FatigueLoad"
    | "CommunicationDegradation"
    | "SituationalConfusion"
    | "LeadershipStress"
    | "TempoLoss"
    | "SafetyMarginRisk";
  score: number;
  confidence: number;
  rationale: string;
  sourceRefs: SourceRef[];
}

export interface MissionStateEstimate {
  stateEstimateId: string;
  missionId: string;
  producedAt: string;
  metrics: StateMetric[];
  sourceRefs: SourceRef[];
  classificationMarking: ClassificationMarking;
}

export interface EvidenceBundle {
  observationIds: string[];
  stateEstimateId: string;
  sourceRefs: SourceRef[];
  uncertainty: number;
  policyChecks: PolicyCheck[];
}

export interface ScenarioInjectRecommendation {
  recommendationId: string;
  missionId: string;
  title: string;
  scenarioFamily: string;
  recommendationKind: RecommendationKind;
  trainingObjective: string;
  summary: string;
  expectedLearningValue: number;
  safetyRisk: number;
  confidence: number;
  state: ScenarioInjectState;
  evidenceBundle: EvidenceBundle;
  sourceRefs: SourceRef[];
  classificationMarking: ClassificationMarking;
}

export interface EvidenceIngestResponse {
  evidenceId: string;
  missionId: string;
  observations: Observation[];
  stateEstimate: MissionStateEstimate;
  recommendations: ScenarioInjectRecommendation[];
}

export interface ScenarioInjectApprovalRequest {
  recommendationId: string;
  reviewedBy: string;
  decision: ScenarioInjectApprovalDecision;
  justification: string;
}

export interface ScenarioInjectApprovalResponse {
  injectId?: string | null;
  recommendation: ScenarioInjectRecommendation;
  reviewedBy: string;
  decision: ScenarioInjectApprovalDecision;
  justification: string;
}

export interface ScenarioInjectRecord {
  injectId: string;
  recommendation: ScenarioInjectRecommendation;
}

export interface LessonLearned {
  lessonId: string;
  missionId: string;
  category: "Communications" | "Logistics" | "Intelligence" | "Maneuver" | "Medical";
  severity: "Low" | "Medium" | "High";
  observation: string;
  recommendation: string;
  sourceEventId: string;
  classificationMarking: ClassificationMarking;
}

export interface LessonCaptureResponse {
  lesson: LessonLearned;
  sourceRefs: SourceRef[];
}

export type TeamCalibrationDimension =
  | "CommunicationDiscipline"
  | "LeaderHandoff"
  | "TempoManagement"
  | "InformationSynthesis"
  | "RoleClarity"
  | "SafetyDiscipline"
  | "RecoveryAfterFriction";

export type TeamCalibrationGuidance =
  | "IncreaseAfterReview"
  | "HoldCurrentPressure"
  | "ReducePressure"
  | "CollectMoreEvidence";

export interface TeamCalibrationCaptureRequest {
  missionId: string;
  teamId: string;
  recordedBy: string;
  observationSummary: string;
  sourceRefs?: SourceRef[];
  classificationMarking?: ClassificationMarking;
}

export interface TeamCalibrationSignal {
  signalId: string;
  missionId: string;
  teamId: string;
  dimension: TeamCalibrationDimension;
  score: number;
  confidence: number;
  summary: string;
  observedAt: string;
  sourceRefs: SourceRef[];
  classificationMarking: ClassificationMarking;
}

export interface TeamCalibrationSnapshot {
  snapshotId: string;
  missionId: string;
  teamId: string;
  metrics: Array<{
    dimension: TeamCalibrationDimension;
    score: number;
    confidence: number;
    signalCount: number;
    trend: "Improving" | "Stable" | "Degrading" | "InsufficientEvidence";
    rationale: string;
  }>;
  pressureGuidance: TeamCalibrationGuidance;
  recommendedNextObservation: string;
  sourceRefs: SourceRef[];
  classificationMarking: ClassificationMarking;
}

export interface TeamCalibrationReport {
  missionId: string;
  teamId: string;
  latestSnapshot?: TeamCalibrationSnapshot | null;
  signals: TeamCalibrationSignal[];
  sourceRefs: SourceRef[];
}

export interface MissionDashboardResponse {
  missionContext: unknown;
  latestState?: MissionStateEstimate | null;
  observations: Observation[];
  stateHistory: MissionStateEstimate[];
  recommendations: ScenarioInjectRecommendation[];
  approvedInjects: ScenarioInjectRecord[];
  lessons: LessonCaptureResponse[];
  latestTeamCalibration?: TeamCalibrationSnapshot | null;
}

export interface AgenticAdaptationRequest {
  missionId: string;
  requestedBy: string;
  studentId?: string | null;
  voiceTranscript?: string | null;
  ocrText?: string | null;
  instructorNotes?: string | null;
  missionMetadata?: Record<string, ScalarValue>;
  sourceRefs?: SourceRef[];
}

export interface AgenticSafetyAudit {
  decision: AgenticAuditDecision;
  reasonCode?: string | null;
  explanation: string;
  doctrineRefs: string[];
}

export interface AgenticCandidateAction {
  candidateId: string;
  action: string;
  parameters: Record<string, ScalarValue>;
  targetDimension: string;
  objectiveTerms: {
    learningGain: number;
    transferGain: number;
    fatigueRisk: number;
    safetyRisk: number;
    fairnessPenalty: number;
    confidencePenalty: number;
    objectiveScore: number;
  };
  rationale: string[];
  evidenceRefs: SourceRef[];
  safetyAudit: AgenticSafetyAudit;
}

export interface AgenticAdaptationResponse {
  adaptationId: string;
  missionId: string;
  producedAt: string;
  model: string;
  evidence: unknown;
  stateSnapshot: unknown;
  candidateActions: AgenticCandidateAction[];
  aarCard?: unknown | null;
  humanActionRequired: boolean;
  sourceRefs: SourceRef[];
  agentTrace: unknown[];
}
```

## Fetch Wrapper

```ts
const API_BASE_URL = import.meta.env.VITE_SYSTEM3_API_URL ?? "http://127.0.0.1:8000";
const API_KEY = import.meta.env.VITE_SYSTEM3_API_KEY;

export async function system3Fetch<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      "X-API-Key": API_KEY,
      ...(options.headers ?? {}),
    },
  });

  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.detail ?? `System 3 request failed: ${response.status}`);
  }

  return response.json() as Promise<T>;
}
```

Example ingest call:

```ts
export function ingestEvidence(input: FieldEvidenceInput) {
  return system3Fetch<EvidenceIngestResponse>("/v1/evidence/ingest", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function getMissionDashboard(missionId: string) {
  return system3Fetch<MissionDashboardResponse>(`/v1/missions/${missionId}/dashboard`);
}

export function captureTeamCalibration(input: TeamCalibrationCaptureRequest) {
  return system3Fetch<TeamCalibrationReport>("/v1/team-calibration/capture", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function getTeamCalibration(missionId: string, teamId: string) {
  const query = new URLSearchParams({ teamId });
  return system3Fetch<TeamCalibrationReport>(`/v1/missions/${missionId}/team-calibration?${query}`);
}

export function listMissions() {
  return system3Fetch<unknown[]>("/v1/missions");
}

export function getEvidence(evidenceId: string) {
  return system3Fetch<FieldEvidence>(`/v1/evidence/${evidenceId}`);
}

export function getEvidenceIngest(evidenceId: string) {
  return system3Fetch<EvidenceIngestResponse>(`/v1/evidence/${evidenceId}/ingest`);
}

export function listMissionRecommendations(missionId: string) {
  return system3Fetch<ScenarioInjectRecommendation[]>(`/v1/missions/${missionId}/recommendations`);
}

export function runAgenticAdaptation(input: AgenticAdaptationRequest) {
  return system3Fetch<AgenticAdaptationResponse>("/v1/agentic/adapt", {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

Example approval call:

```ts
export function approveScenarioInject(input: ScenarioInjectApprovalRequest) {
  return system3Fetch<ScenarioInjectApprovalResponse>(
    `/v1/scenario-injects/${input.recommendationId}/approval`,
    {
      method: "POST",
      body: JSON.stringify(input),
    },
  );
}

export function getScenarioInject(injectId: string) {
  return system3Fetch<ScenarioInjectRecord>(`/v1/scenario-injects/${injectId}`);
}

export function listMissionScenarioInjects(missionId: string) {
  return system3Fetch<ScenarioInjectRecord[]>(`/v1/missions/${missionId}/scenario-injects`);
}

export function listMissionLessons(missionId: string) {
  return system3Fetch<LessonCaptureResponse[]>(`/v1/missions/${missionId}/lessons`);
}
```

## Error Handling

Expected frontend behavior:

- `401`: prompt operator to configure or refresh API key.
- `404 mission not found`: show mission selector or missing mission state.
- `404 mission state not found`: show empty state and evidence-ingest prompt.
- `404 field evidence not found`: remove stale evidence route state and refetch dashboard.
- `404 recommendation not found`: refresh recommendations; the item may be stale.
- `404 scenario inject not found`: refetch mission injects; the approval object may not exist.
- `404 lesson not found`: refetch mission lessons; the route may point at stale local state.
- `400 recommendation ID mismatch`: frontend routing/state bug; keep modal open and reload item.
- `400 scenario inject has failed policy checks`: show failed checks and disable approve.
- `400 ROE violations cannot be approved`: show COA as blocked for approval.

FastAPI error shape is usually:

```json
{
  "detail": "mission not found"
}
```

## State Management Guidance

Recommended client-side caches:

- `missionContextById`
- `missionDashboardByMissionId`
- `evidenceById`
- `evidenceIngestById`
- `latestMissionStateByMissionId`
- `recommendationsByMissionId`
- `approvedInjectsByMissionId`
- `lessonsByMissionId`
- `coaProposalByRunId`
- `updateEventsByObject`

Invalidate/refetch:

- after `POST /v1/evidence/ingest`, refresh dashboard, latest mission state, recommendations, and update events
- after scenario-inject approval, refresh dashboard, recommendations, approved injects, and update events for `ScenarioInject`
- after lesson capture, refresh dashboard, lessons, and update events for `LessonLearned`
- after COA approval, refetch proposal and approval events

Avoid relying on array position for durable identity. Use:

- `evidenceId`
- `observationId`
- `stateEstimateId`
- `recommendationId`
- `injectId`
- `runId`
- `coaId`
- `lessonId`

## Demo Flow

1. Load `GET /v1/missions/mission-compound-iron/dashboard`.
2. If `latestState` is null, show an evidence-ingest prompt.
3. Submit field evidence with `POST /v1/evidence/ingest`.
4. Refetch the dashboard and show observations, state metrics, and three recommendation cards.
5. Open evidence drawer for the recommended change.
6. Approve one scenario inject with `POST /v1/scenario-injects/{recommendationId}/approval`.
7. Show update event for the created `ScenarioInject`.
8. Capture an AAR note with `POST /v1/lessons-learned/capture`.
9. Refetch dashboard, show the `LessonLearned` event, and show source refs.
10. Optionally generate COAs with `POST /v1/coa/propose` and approve through the COA review flow.

## Security And Compliance Notes

- Do not store real secrets in frontend source.
- For local demos, use `.env.local` or equivalent frontend env files ignored by git.
- Production auth should move beyond static API keys; local code currently documents mTLS/identity controls as target posture only.
- Always display `classificationMarking` on mission, evidence-derived state, recommendations, COAs, and lessons.
- Do not show sensitive source refs to users who are not allowed to see them once access control is added.
- Treat generated recommendations as decision support. The frontend should visually keep the human reviewer in control.
