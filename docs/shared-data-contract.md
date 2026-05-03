# Shared Data Contract

This contract is for the three applications that share the graph-stack infrastructure:

- Postgres with `pgvector` for canonical records, update ledgers, search, and vector retrieval.
- Redis for short-lived cache, locks, idempotency keys, and planning-run checkpoints.
- FalkorDB for relationship traversal across people, missions, units, intel, ROE, COAs, and lessons.

The frontend should pass stable object IDs, not full object payloads. Backend services resolve IDs through the shared data layer and return outputs with explicit provenance.

## Cross-Application Contract Map

This file is System 3's local copy of the shared data contract. Systems 1, 2,
and 3 may deploy separately, but they must share stable IDs, append-only
updates, and provenance locators so the frontend can pass IDs only.

| System | Responsibility | Owns | Must not own |
| --- | --- | --- | --- |
| System 1 | Ranger adversarial training agent | instructor ingest runs, observations, policy-checked scenario recommendations, recommendation decisions, recommendation outbox events | roster/person authority, System 2 trajectory profiles, System 3 lessons or COAs |
| System 2 | roster recommendation and career forecast service | scoring runs, roster recommendations, second-choice rosters, fairness audits, approvals, context chunks, accepted graph facts | soldier-of-record data, System 1 observations, System 3 deployment outcomes or final COA decisions |
| System 3 | combat deployment intelligence and COA planning service | planning runs, agent outputs, COAs, rehearsal scenarios, COA approval responses, drift findings | canonical people, units, source mission context, training observations, roster authority |

### System 1 Integration Surface

System 1's public API root is `/v1`. Other apps should treat these as the
durable integration handles:

| Handle | Meaning |
| --- | --- |
| `run_id` | System 1 ingest and processing run |
| `observation_id` | derived training/adversarial observation |
| `recommendation_id` | proposed scenario modification |
| `event_id` | audit or outbox event |

System 1 writes:

- Postgres `ranger_runs` for current run materialized state.
- Postgres `ranger_audit_events` for immutable lifecycle and decision events.
- Postgres `ranger_outbox_events` for approved/rejected recommendation events.
- Postgres `ranger_vector_documents` when its pgvector adapter is called.
- FalkorDB graph `ranger` for `Mission`, `Platoon`, `Soldier`, `Task`,
  `Observation`, and approved `Recommendation` nodes.
- Redis keys such as `ranger:run-lease:{run_id}` for short-lived leases.

Important System 1 routes for System 3 and the frontend:

| Route | Use |
| --- | --- |
| `POST /v1/ingest` | create a System 1 processing run |
| `GET /v1/runs/{run_id}` | fetch observations, recommendations, errors, and KG summary |
| `GET /v1/runs/{run_id}/audit` | fetch immutable lifecycle and instructor decision events |
| `POST /v1/recommendations/{recommendation_id}/decision` | approve or reject a recommendation |
| `GET /v1/outbox` | poll pending recommendation decision events |
| `POST /v1/outbox/{event_id}/published` | mark a consumed event as published |

System 3 may consume System 1 recommendations only after the recommendation is
`approved` or `rejected`. A `pending` recommendation is not approved training
intent, and a `blocked` recommendation is safety/policy context only.

### System 2 Integration Surface

System 2's public API root is `/v1`. Other apps should treat these as the
durable integration handles:

| Handle | Meaning |
| --- | --- |
| `run_id` | System 2 scoring or agentic recommendation run |
| `recommendation_id` | roster recommendation tied to a run |
| `assignment_id` | downstream assignment handle when one exists |
| `chunk_id` | retrievable policy/SOP/context chunk |
| `fact_id` | graph fact identifier, usually derived from subject, predicate, object, and source event |

System 2 writes:

- Postgres `system2_agent_runs` for agent run payloads and approval state.
- Postgres `system2_audit_log` for hash-chained audit records.
- Postgres `system2_context_chunks` with pgvector embeddings when supplied by
  an external embedder.
- Shared append-only `entity_update_events` for approvals, context ingest,
  graph ingest, and control changes as that contract is implemented.
- FalkorDB graph `system2` for accepted relationship facts.
- Redis keys such as `system2:agent-run:{run_id}:status` and
  `system2:agent-run:{run_id}:lock`.

Important System 2 routes for System 3 and the frontend:

| Route | Use |
| --- | --- |
| `POST /v1/score` | direct roster scoring; writes audit only |
| `POST /v1/agent-runs` | create an agentic recommendation workflow |
| `GET /v1/agent-runs/{run_id}` | fetch run, steps, recommendation, and approval |
| `POST /v1/agent-runs/{run_id}/approval` | record human approve/reject decision |
| `POST /v1/context/chunks` | ingest retrievable context chunks |
| `POST /v1/graph/facts` | ingest derived relationship facts |

System 3 may consume System 2 roster recommendations only after the agent run
has reached a terminal approved/completed state. `second_choice_roster`,
`fairness_audit`, `model_disagreement`, and source refs should be preserved as
planning context, not rewritten as System 3 facts.

### ID And Field Casing

The ID values are shared even when API field casing differs. Systems 1 and 2
mostly expose snake_case fields such as `mission_id`, `soldier_id`, and
`run_id`. System 3 exposes camelCase JSON aliases such as `missionId`,
`soldierIds`, `runId`, and `coaId`. These are representation differences only;
the underlying ID strings must match across apps.

The frontend should send IDs such as:

```json
{
  "missionId": "mission-compound-iron",
  "personId": "soldier-viper-31-actual",
  "runId": "planning-run-..."
}
```

Backends resolve the details from Postgres, FalkorDB, and pgvector.

### Cross-System Provenance Locators

Every generated output should cite retrievable locators. Use these forms when
records come from another application:

```text
postgres://ranger_runs/{run_id}#record.observations
postgres://ranger_audit_events/{event_id}
postgres://ranger_outbox_events/{event_id}
falkor://ranger/Observation/{observation_id}
falkor://ranger/Recommendation/{recommendation_id}
pgvector://observations/{document_id}

postgres://system2_agent_runs/{run_id}#recommendation
postgres://system2_audit_log/{event_id}
postgres://system2_context_chunks/{chunk_id}
falkor://system2/GraphFact/{fact_id}

postgres://planning_runs/{run_id}
postgres://agent_outputs/{output_id}
postgres://coas/{coa_id}
postgres://rehearsal_scenarios/{scenario_id}
```

If a source record has version or hash fields, include them in the agent output
alongside the locator. If the source only has an event hash or content hash,
carry that hash forward as the version reference until a first-class version
row exists.

### What System 3 Should Cite From Other Apps

| Source | When System 3 uses it | Required source refs |
| --- | --- | --- |
| System 1 observation | COA/scenario is influenced by recent training or adversarial observations | `ranger_runs` run ref, `Observation` graph ref, source `observation_id`, and any related `Task`/`task_code` |
| System 1 recommendation | COA/scenario is influenced by an instructor-approved or rejected scenario recommendation | `recommendation_id`, `ranger_runs` run ref, `ranger_audit_events` decision event, `ranger_outbox_events` event if consumed through outbox |
| System 2 roster recommendation | COA assumes a specific recommended team or second-choice team | `system2_agent_runs` run ref, selected `soldier_id`s, `slot_id`s, `recommendation_id` when present, and source hashes for candidate/role projections |
| System 2 fairness or disagreement signal | COA risk, readiness, or confidence is influenced by model disagreement or fairness audit | `system2_agent_runs` run ref, audit event hash/ref, fairness hash when available |
| System 2 context chunk | COA cites SOP, policy, or retrieval context ingested by System 2 | `system2_context_chunks` chunk ref, `chunk_id`, source/content hash, embedding model metadata if available |
| System 2 graph fact | COA uses role, skill, qualification, or policy relationships accepted through System 2 | `falkor://system2/...` graph fact ref and the source `entity_update_events` ref when implemented |

### Shared Update And Drift Pattern

Each service stores updates separately from current materialized state:

- System 1 currently uses `ranger_audit_events` and `ranger_outbox_events`; a
  dedicated update ledger is still a target requirement.
- System 2 uses `system2_audit_log` and should also write
  `entity_update_events`, `decision_snapshots`, and `drift_observations`.
- System 3 writes `app_update_events` when `DATABASE_URL` is configured and
  should add `agent_output_versions` and `drift_findings` as drift handling
  matures.

Cross-system consumers should process outbox/update events idempotently. A
consumer marks an event as published only after its own append-only update
record or drift finding has been written.

System 3 must treat changed System 1 or System 2 source hashes as drift
triggers for any affected COA, scenario, approval, or lesson. The old output
stays immutable; a new planning run is created when updated recommendations are
needed.

## System 3 Project Profile

System 3 is the combat deployment intelligence and COA planning service in this repository.

Project details for the other applications:

- App ID: `system3`
- Package: `spire_deploy`
- API service: `spire_deploy.gateway.main:app`
- API title: `System 3 Operations Gateway`
- Primary responsibility: generate, validate, store, retrieve, and review COA planning runs.
- Current canonical-read implementation: `SyntheticRepository`, backed by `data/synthetic/`.
- Current durable store: Postgres when `DATABASE_URL` is set.
- Current checkpoint/cache store: Redis when `REDIS_URL` is set, otherwise in-memory.
- Current graph/vector usage: configured and health-checkable; mission-scoped decision-context retrieval is wired into COA proposal source refs, with local synthetic retrieval until live pgvector/FalkorDB adapters are added.
- Primary stable run ID: `planning-run-{uuid}`.
- Primary derived output IDs: `coa-{missionId}-{seq}` and `scenario-{missionId}-{seq}`.
- Authentication: `X-API-Key` must match `SYSTEM3_API_KEY`.

System 3 should be treated as the owner of these derived records:

- `PlanningRun`
- `AgentOutput`
- `COA`
- `RehearsalScenario`
- `COAApprovalResponse`
- future `DriftFinding`

System 3 consumes but does not own these canonical records:

- `Person` / `Soldier`
- `Unit`
- `Mission`
- `MissionPhase`
- `ROERule`
- `IntelReport`
- `EnemyPattern`
- `EnemyEntity`
- `TerrainFeature`

Other projects should not send full mission context to System 3. They should send `missionId`, `runId`, `coaId`, or person/soldier IDs and let System 3 resolve context through the shared data layer.

## Core Rule

Every agentic output must be tied to source data.

Any generated COA, scenario, lesson, warning, score, summary, or recommendation must include:

- `runId`: planning or processing run that produced it.
- `outputId`: stable ID for the generated object.
- `sourceRefs`: IDs of source records used.
- `agentName`: agent or service that produced it.
- `producedAt`: timestamp.
- `inputVersionRefs`: versions or hashes of source records at generation time.
- `classificationMarking`: output marking.

If an output cannot cite source records, it should be treated as invalid.

## Stable IDs

Use globally stable IDs across all apps. IDs are the primary integration contract.

Recommended patterns:

| Object | ID Pattern | Example |
| --- | --- | --- |
| Person | `person-{source}-{id}` | `person-hr-12345` |
| Soldier | `soldier-{unit-or-source}-{id}` | `soldier-viper-31-actual` |
| Unit | `unit-{name-or-source-id}` | `unit-viper-31` |
| Mission | `mission-{slug}` | `mission-compound-iron` |
| Intel report | `intel-{mission-or-source}-{seq}` | `intel-compound-iron-001` |
| Enemy pattern | `pattern-{slug}` | `pattern-obstruction-belt` |
| ROE rule | `roe-{slug}` | `roe-human-approval` |
| COA | `coa-{mission-id}-{seq}` | `coa-mission-compound-iron-1` |
| Scenario | `scenario-{mission-id}-{seq}` | `scenario-mission-compound-iron-1` |
| Agent run | `planning-run-{uuid}` | `planning-run-...` |
| Update event | `update-{uuid}` | `update-...` |

Do not let each app invent a different ID for the same individual. If upstream systems have multiple IDs, store them as aliases linked to one canonical ID.

## Canonical Person Sharing

When any app needs details about an individual, it should send only the person/soldier ID to its backend.

Frontend request pattern:

```json
{
  "personId": "soldier-viper-31-actual"
}
```

Backend resolution pattern:

1. Resolve canonical person/soldier record in Postgres.
2. Expand relationships in FalkorDB.
3. Retrieve relevant notes/lessons/intel snippets through pgvector when needed.
4. Return only fields authorized for the caller and classification ceiling.

Minimum canonical person fields:

```json
{
  "personId": "soldier-viper-31-actual",
  "displayName": "SYNTHETIC Avery Stone",
  "rank": "1LT",
  "role": "Platoon Leader",
  "unitId": "unit-viper-31",
  "classificationMarking": "UNCLASSIFIED",
  "aliases": [
    {
      "sourceSystem": "system1",
      "externalId": "..."
    }
  ],
  "recordVersion": 1,
  "recordHash": "sha256:..."
}
```

## Postgres Responsibilities

Postgres is the canonical source for structured records and append-only update history.

Recommended canonical tables:

- `people`
- `person_aliases`
- `units`
- `missions`
- `mission_phases`
- `mission_assignments`
- `intel_reports`
- `enemy_patterns`
- `roe_rules`
- `terrain_features`
- `coas`
- `rehearsal_scenarios`
- `lessons_learned`
- `planning_runs`
- `agent_outputs`

Recommended append-only update tables:

- `source_record_versions`
- `coa_approval_events`
- `app_update_events`
- `agent_output_versions`
- `drift_findings`

Canonical records may be updated, but every update must also create an append-only event. Do not overwrite history.

## Separate Update Storage

All apps must write updates separately from canonical state so drift can be detected.

Required update event shape:

```json
{
  "updateId": "update-...",
  "appId": "system3",
  "actorId": "operator.id",
  "objectType": "Person",
  "objectId": "soldier-viper-31-actual",
  "operation": "Update",
  "beforeHash": "sha256:...",
  "afterHash": "sha256:...",
  "changedFields": ["role", "unitId"],
  "sourceRefs": ["mission-compound-iron"],
  "reason": "Assignment changed during planning",
  "occurredAt": "2026-05-03T00:00:00Z"
}
```

Rules:

- Every app writes to `app_update_events`.
- Canonical table updates must reference the event that caused them.
- Agent outputs must reference the source record versions used.
- Manual human approvals must be update events.
- Replay of events should explain how a record reached its current state.

## FalkorDB Responsibilities

FalkorDB stores relationships, not canonical object payloads.

Recommended node labels:

- `Person`
- `Soldier`
- `Unit`
- `Mission`
- `MissionPhase`
- `IntelReport`
- `EnemyPattern`
- `EnemyEntity`
- `ROERule`
- `TerrainFeature`
- `COA`
- `RehearsalScenario`
- `LessonLearned`
- `AgentRun`
- `AgentOutput`

Recommended relationship types:

- `ASSIGNED_TO`
- `MEMBER_OF`
- `PART_OF_MISSION`
- `MISSION_USES_ROE`
- `MISSION_REFERENCES_INTEL`
- `MISSION_HAS_TERRAIN`
- `PATTERN_CITES_INTEL`
- `PATTERN_INVOLVES_ENEMY`
- `COA_CITES_ROE`
- `COA_CITES_INTEL`
- `COA_BASED_ON_SCENARIO`
- `SCENARIO_CITES_PATTERN`
- `AGENT_USED_SOURCE`
- `AGENT_PRODUCED_OUTPUT`
- `LESSON_DERIVED_FROM`

Graph nodes should store:

- stable ID
- object type
- classification marking
- current canonical version

Large descriptions and full payloads stay in Postgres/object storage, not in graph nodes.

## pgvector Responsibilities

pgvector stores embeddings for retrieval, not authority.

Recommended vector rows:

```json
{
  "embeddingId": "embedding-...",
  "objectType": "IntelReport",
  "objectId": "intel-compound-iron-001",
  "recordVersion": 3,
  "fieldName": "summary",
  "textHash": "sha256:...",
  "classificationMarking": "CUI",
  "embeddingModel": "text-embedding-model",
  "createdAt": "2026-05-03T00:00:00Z"
}
```

Rules:

- Embeddings must include `objectId` and `recordVersion`.
- If source text changes, write a new embedding row.
- Do not reuse embeddings across versions without recording that choice.
- Retrieval results must flow into `sourceRefs` for agent outputs.

## Redis Responsibilities

Redis is not canonical.

Use Redis for:

- planning-run checkpoints
- cache entries
- distributed locks
- rate limits
- idempotency keys
- short-lived workflow state

Every important decision, approval, and update must be persisted to Postgres update tables when `DATABASE_URL` is configured. Redis loss must not destroy the audit trail when Postgres is available.

## System 3 Data Changes

System 3 is the COA planning and rehearsal agent service. It reads canonical mission context and produces derived planning outputs. It must not directly mutate canonical person, unit, intel, ROE, terrain, or enemy-pattern records except through explicit update events.

Current implementation state:

- Reads mission context from `data/synthetic/` through `SyntheticRepository`.
- Persists planning runs, agent outputs, COAs, rehearsal scenarios, COA approval events, and app update events to Postgres when `DATABASE_URL` is configured.
- Uses Redis as a best-effort cache/checkpoint when both `DATABASE_URL` and `REDIS_URL` are configured.
- Stores planning runs and ledgers in Redis when only `REDIS_URL` is configured.
- Falls back to in-memory planning-run and ledger storage when neither Postgres nor Redis is configured.
- Exposes infrastructure health for Postgres, Redis, and FalkorDB.
- Ingests field evidence into normalized observations, observable-proxy
  mission-state estimates, and three scenario-inject alternatives.
- Requires explicit human approval before a scenario-inject recommendation
  becomes an approved inject.
- Accepts upstream `sourceRefs` in `POST /v1/coa/propose` and carries them
  into generated COAs, rehearsal scenarios, proposal responses, and agent
  trace entries.
- Does not yet persist graph relationships or embeddings to FalkorDB/pgvector.

Target shared-infra behavior:

- Read canonical objects from Postgres by stable IDs.
- Expand relationship context through FalkorDB.
- Retrieve relevant textual context through pgvector.
- Persist planning runs, agent outputs, approval decisions, and future drift findings to Postgres append-only tables.
- Use Redis only as a checkpoint/cache for active runs.

### System 3 API Surface

System 3 exposes these routes to other applications:

| Route | Purpose | Caller Sends IDs Only |
| --- | --- | --- |
| `GET /v1/healthz` | service health | no |
| `GET /v1/healthz/infrastructure` | redacted datastore reachability | no |
| `GET /v1/mission-context/{missionId}` | resolved mission context projection | yes, `missionId` |
| `POST /v1/mission/assignment` | local assignment update | yes, `missionId`, `soldierIds` |
| `POST /v1/evidence/ingest` | ingest field evidence and update mission/training state | yes, `missionId` |
| `GET /v1/mission-state/{missionId}` | fetch latest mission-state estimate | yes, `missionId` |
| `POST /v1/scenario-injects/{recommendationId}/approval` | approve or reject a scenario-inject recommendation | yes, `recommendationId` |
| `POST /v1/lessons-learned/capture` | capture a lesson from an approved inject and AAR note | yes, `missionId`, `approvedInjectId` |
| `POST /v1/coa/propose` | create a planning run | yes, `missionId` |
| `GET /v1/coa/proposals/{runId}` | fetch stored planning run | yes, `runId` |
| `GET /v1/coa/proposals/{runId}/approval-events` | fetch COA approval ledger for a run | yes, `runId` |
| `POST /v1/coa/proposals/{runId}/approval` | approve or reject a COA | yes, `runId`, `coaId` |
| `GET /v1/update-events` | fetch update ledger entries by object filter | yes, `objectType`, `objectId` |

### System 3 Request Payloads

Field evidence ingest request:

```json
{
  "missionId": "mission-compound-iron",
  "reportedBy": "instructor.id",
  "sourceType": "InstructorObservation",
  "evidenceText": "Radio acknowledgement was garbled and delayed handoff slowed movement.",
  "sourceRefs": []
}
```

Scenario-inject approval request:

```json
{
  "recommendationId": "scenario-rec-...",
  "reviewedBy": "commander.id",
  "decision": "Approve",
  "justification": "Approved bounded inject for communications discipline."
}
```

Lesson capture request:

```json
{
  "missionId": "mission-compound-iron",
  "approvedInjectId": "inject-...",
  "recordedBy": "instructor.id",
  "aarNote": "Team recovered comms discipline after confirmation checks."
}
```

COA proposal request:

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

Mission assignment request:

```json
{
  "missionId": "mission-compound-iron",
  "soldierIds": ["soldier-viper-31-actual"],
  "requestedBy": "operator.id",
  "justification": "Assignment changed during planning."
}
```

COA approval request:

```json
{
  "coaId": "coa-mission-compound-iron-1",
  "reviewedBy": "commander.id",
  "decision": "Approve",
  "justification": "Approved after review."
}
```

### System 3 Response Payloads

COA proposal response:

```json
{
  "runId": "planning-run-...",
  "missionId": "mission-compound-iron",
  "producedAt": "2026-05-03T00:00:00Z",
  "coas": [
    {
      "coaId": "coa-mission-compound-iron-1",
      "missionId": "mission-compound-iron",
      "title": "COA 1: GroundConvoy",
      "insertionOption": "GroundConvoy",
      "summary": "...",
      "keyDecisionMoments": ["...", "...", "..."],
      "citedRoeRuleIds": ["roe-positive-id", "roe-human-approval"],
      "citedIntelReportIds": ["intel-compound-iron-001"],
      "riskScore": 0.37,
      "roeStatus": "NeedsReview",
      "state": "Proposed",
      "classificationMarking": "CUI",
      "sourceRefs": [
        {
          "sourceSystem": "system3",
          "objectType": "Mission",
          "objectId": "mission-compound-iron",
          "locator": "synthetic://system3/Mission/mission-compound-iron",
          "role": "coa_mission"
        }
      ]
    }
  ],
  "rehearsalScenarios": [
    {
      "scenarioId": "scenario-mission-compound-iron-1",
      "missionId": "mission-compound-iron",
      "title": "Convoy breach rehearsal",
      "insertionOption": "GroundConvoy",
      "narrative": "...",
      "keyDecisionMoments": ["...", "...", "..."],
      "citedPatternIds": ["pattern-obstruction-belt"],
      "citedRoeRuleIds": ["roe-positive-id", "roe-human-approval"],
      "classificationMarking": "CUI",
      "sourceRefs": [
        {
          "sourceSystem": "system3",
          "objectType": "EnemyPattern",
          "objectId": "pattern-obstruction-belt",
          "locator": "synthetic://system3/EnemyPattern/pattern-obstruction-belt",
          "role": "selected_enemy_pattern"
        }
      ]
    }
  ],
  "sourceRefs": [
    {
      "sourceSystem": "system1",
      "objectType": "Recommendation",
      "objectId": "rec-1",
      "locator": "postgres://ranger_runs/run-1#record.recommendations[0]",
      "role": "upstream_recommendation"
    }
  ],
  "agentTrace": [
    {
      "agentName": "MissionContextAgent",
      "status": "Succeeded",
      "summary": "Loaded mission context from operational repository.",
      "inputRefs": [],
      "outputRefs": [
        {
          "sourceType": "Mission",
          "sourceId": "mission-compound-iron"
        }
      ],
      "sourceRefs": [
        {
          "sourceSystem": "system3",
          "objectType": "Mission",
          "objectId": "mission-compound-iron",
          "locator": "synthetic://system3/Mission/mission-compound-iron",
          "role": "mission_context"
        }
      ],
      "warnings": [],
      "metrics": {
        "assignedSoldiers": 3,
        "intelReports": 2
      }
    }
  ]
}
```

Approval response:

```json
{
  "runId": "planning-run-...",
  "coa": {
    "coaId": "coa-mission-compound-iron-1",
    "state": "Approved"
  },
  "reviewedBy": "commander.id",
  "decision": "Approve",
  "justification": "Approved after review."
}
```

Approval event response:

```json
[
  {
    "eventId": "approval-...",
    "runId": "planning-run-...",
    "coaId": "coa-mission-compound-iron-1",
    "reviewedBy": "commander.id",
    "decision": "Approve",
    "justification": "Approved after review.",
    "sourceRefs": [],
    "occurredAt": "2026-05-03T00:00:00Z",
    "payload": {
      "beforeState": "Proposed",
      "afterState": "Approved",
      "missionId": "mission-compound-iron"
    }
  }
]
```

Update event response:

```json
[
  {
    "updateId": "update-...",
    "appId": "system3",
    "actorId": "commander.id",
    "objectType": "COA",
    "objectId": "coa-mission-compound-iron-1",
    "operation": "Approve",
    "sourceRefs": [],
    "reason": "Approved after review.",
    "occurredAt": "2026-05-03T00:00:00Z",
    "payload": {
      "runId": "planning-run-...",
      "beforeState": "Proposed",
      "afterState": "Approved"
    }
  }
]
```

Infrastructure health response:

```json
[
  {
    "backend": "postgres",
    "configured": true,
    "reachable": true,
    "host": "postgres-host",
    "port": 5432,
    "detail": "reachable",
    "usesPgvector": true,
    "metadata": {
      "database": "graphmem"
    }
  }
]
```

Infrastructure health responses must not contain passwords or full credential-bearing URLs.

### System 3 Agent Trace Contract

Every `agentTrace` entry currently contains:

- `agentName`
- `status`
- `summary`
- `inputRefs`
- `outputRefs`
- `sourceRefs`
- `warnings`
- `metrics`

Current agent names:

- `MissionContextAgent`
- `EnemyPatternMinerAgent`
- `ScenarioGeneratorAgent`
- `COACriticAgent`
- `PlanningGuardAgent`

Current trace references use:

```json
{
  "sourceType": "Mission",
  "sourceId": "mission-compound-iron",
  "note": null
}
```

Important implementation detail: current `agentTrace` IDs are object-level references only. Persisted `sourceRefs` carry the durable locators and optional `recordVersion`, `recordHash`, and `fieldPath` values needed for drift checks.
The implemented `sourceRefs` field already carries `locator`, optional
`recordVersion`, `recordHash`, `sourceHash`, and `fieldPath`; local synthetic
records currently use `synthetic://system3/...` locators until the canonical
mission context moves out of synthetic fixtures.

### System 3 Redis Keys

When `REDIS_URL` is configured, System 3 stores planning-run checkpoints under:

```text
system3:planning-run:{runId}
```

Current TTL:

```text
86400 seconds
```

Redis value:

- serialized `PlanningState`
- includes context, selected patterns, scenarios, COAs, and agent trace

Redis is only a checkpoint/cache. Other projects should not treat this Redis key as canonical. Durable consumers should use the API and, when `DATABASE_URL` is configured, Postgres `planning_runs` / `agent_outputs`.

### System 3 Current Recommendation Logic

Current logic is deterministic and reproducible:

- `POST /v1/evidence/ingest` normalizes field evidence into observations.
- Mission-state estimates use observable proxy metrics only:
  - `FatigueLoad`
  - `CommunicationDegradation`
  - `SituationalConfusion`
  - `LeadershipStress`
  - `TempoLoss`
  - `SafetyMarginRisk`
- Scenario-inject recommendations always include:
  - `RecommendedChange`
  - `SaferFallback`
  - `HoldCurrentState`
- Scenario-inject approval is blocked if any policy check failed.
- `EnemyPatternMinerAgent` sorts mission-linked enemy patterns by confidence.
- `ScenarioGeneratorAgent` creates three insertion variants:
  - `GroundConvoy`
  - `AirAssault`
  - `DismountedPatrol`
- `COACriticAgent` creates one COA per scenario.
- `riskScore` is deterministic by scenario index.
- `roeStatus` is derived from keywords in the COA summary.
- `PlanningGuardAgent` blocks invalid outputs before response persistence.

Current guardrail checks:

- COA/scenario classification must not exceed mission ceiling.
- COAs cannot be pre-approved before human review.
- COAs must cite mission ROE.
- COAs must cite only mission-context intel.
- Scenarios must cite enemy patterns.
- Scenarios must cite mission ROE.

Other projects can validate System 3 recommendations by checking:

- `agentTrace` has all five agents in order.
- every COA has non-empty `citedRoeRuleIds`.
- every COA has non-empty `citedIntelReportIds`.
- every scenario has non-empty `citedPatternIds`.
- `PlanningGuardAgent.status` is `Succeeded`.
- generated outputs include allowed `classificationMarking`.

### System 3 Read Set

For `POST /v1/coa/propose`, System 3 reads:

- `Mission` by `missionId`
- linked `Unit`
- linked `Soldier` records
- linked `MissionPhase` records
- linked `ROERule` records
- linked `IntelReport` records
- linked `EnemyPattern` records
- linked `TerrainFeature` records

The frontend sends only:

```json
{
  "missionId": "mission-compound-iron",
  "requestedBy": "operator.id",
  "includeRehearsalScenarios": true
}
```

The backend resolves all operational context from shared storage.

### System 3 Derived Outputs

System 3 creates derived objects:

- `FieldEvidence`
- `Observation`
- `MissionStateEstimate`
- `ScenarioInjectRecommendation`
- `ScenarioInject`
- `PlanningRun`
- `AgentOutput`
- `COA`
- `RehearsalScenario`
- `COAApprovalResponse`
- future `DriftFinding`

These are derived from source records and must include provenance. They are not replacements for canonical mission or person records.

### Endpoint Data Effects

| Endpoint | Reads | Writes Now | Target Persistent Writes |
| --- | --- | --- | --- |
| `GET /v1/mission-context/{missionId}` | mission context by ID | none | none |
| `POST /v1/mission/assignment` | mission and soldier IDs | in-memory mission assignment only | `app_update_events`, `mission_assignments`, FalkorDB `ASSIGNED_TO` edge version |
| `POST /v1/evidence/ingest` | mission context and field evidence | in-memory evidence response, latest state, recommendations, plus `app_update_events` state update | `field_evidence`, `observations`, `mission_state_estimates`, `scenario_inject_recommendations`, graph evidence/state links |
| `GET /v1/mission-state/{missionId}` | latest in-memory mission-state estimate | none | none |
| `POST /v1/scenario-injects/{recommendationId}/approval` | stored recommendation and policy checks | in-memory approved inject or rejection plus `app_update_events` | `scenario_injects`, approval action log, graph inject/recommendation links |
| `POST /v1/lessons-learned/capture` | approved inject and AAR note | in-memory lesson response plus `app_update_events` | `lessons_learned`, graph lesson/inject links |
| `POST /v1/coa/propose` | mission context, ROE, intel, patterns, terrain | Postgres planning run / agent outputs / COAs / scenarios when configured; otherwise Redis or memory checkpoint | graph edges and output version rows |
| `GET /v1/coa/proposals/{runId}` | stored planning run | none | none |
| `GET /v1/coa/proposals/{runId}/approval-events` | stored approval ledger by run ID | none | none |
| `POST /v1/coa/proposals/{runId}/approval` | stored planning run and COA | updates stored COA state and writes `coa_approval_events` plus `app_update_events` when Postgres is configured; otherwise writes the same ledgers to Redis or memory | `agent_output_versions` |
| `GET /v1/update-events` | stored update ledger filtered by object type or ID | none | none |
| `GET /v1/healthz/infrastructure` | env config and TCP reachability | none | none |

### Planning Run Write Shape

When System 3 generates COAs, it should persist a planning run:

```json
{
  "runId": "planning-run-...",
  "appId": "system3",
  "missionId": "mission-compound-iron",
  "requestedBy": "operator.id",
  "producedAt": "2026-05-03T00:00:00Z",
  "status": "Proposed",
  "sourceRefs": [
    {
      "objectType": "Mission",
      "objectId": "mission-compound-iron",
      "recordVersion": 2,
      "recordHash": "sha256:..."
    },
    {
      "objectType": "ROERule",
      "objectId": "roe-human-approval",
      "recordVersion": 1,
      "recordHash": "sha256:..."
    },
    {
      "objectType": "IntelReport",
      "objectId": "intel-compound-iron-001",
      "recordVersion": 4,
      "recordHash": "sha256:..."
    }
  ],
  "outputRefs": [
    {
      "objectType": "COA",
      "objectId": "coa-mission-compound-iron-1"
    },
    {
      "objectType": "RehearsalScenario",
      "objectId": "scenario-mission-compound-iron-1"
    }
  ],
  "classificationMarking": "CUI"
}
```

### Agent Step Data Effects

`MissionContextAgent`:

- Reads mission-linked source records.
- Produces no domain object.
- Emits `AgentOutput` describing the loaded context.
- Must cite mission, unit, soldiers, intel, ROE, patterns, and terrain used.

`EnemyPatternMinerAgent`:

- Reads mission-linked `IntelReport` and `EnemyPattern` records.
- Produces selected/ranked pattern references.
- Must cite input intel reports and output pattern IDs.

`ScenarioGeneratorAgent`:

- Reads mission, selected enemy patterns, and ROE rules.
- Produces `RehearsalScenario` objects.
- Must write graph edges:
  - `SCENARIO_CITES_PATTERN`
  - `MISSION_USES_ROE`
  - `AGENT_PRODUCED_OUTPUT`

`COACriticAgent`:

- Reads rehearsal scenarios, intel reports, and ROE rules.
- Produces `COA` objects with `riskScore`, `roeStatus`, and citations.
- Must write graph edges:
  - `COA_BASED_ON_SCENARIO`
  - `COA_CITES_ROE`
  - `COA_CITES_INTEL`
  - `AGENT_PRODUCED_OUTPUT`

`PlanningGuardAgent`:

- Reads generated COAs and scenarios.
- Produces guardrail validation output.
- Does not approve execution.
- If validation fails, writes a failed `AgentOutput` and prevents valid proposal persistence.

### Approval Data Effects

Human approval changes a derived COA state, not source mission context.

Approval request:

```json
{
  "runId": "planning-run-...",
  "coaId": "coa-mission-compound-iron-1",
  "reviewedBy": "commander.id",
  "decision": "Approve",
  "justification": "Approved after review."
}
```

Required update event:

```json
{
  "updateId": "update-...",
  "appId": "system3",
  "actorId": "commander.id",
  "objectType": "COA",
  "objectId": "coa-mission-compound-iron-1",
  "operation": "Approve",
  "beforeHash": "sha256:...",
  "afterHash": "sha256:...",
  "changedFields": ["state"],
  "sourceRefs": ["planning-run-..."],
  "reason": "Approved after review.",
  "occurredAt": "2026-05-03T00:00:00Z"
}
```

Rules:

- `roeStatus=Violation` cannot be approved.
- Approval must store `reviewedBy`, `decision`, and `justification`.
- Approval must preserve the prior COA version.
- Approval must create a new COA/output version row.
- If source mission, ROE, or intel records drift after approval, approval status should become `ApprovalOutdated` or `NeedsReview`, not silently remain trusted.

### Assignment Data Effects

System 3 currently supports assignment updates for local operation. In shared infrastructure, assignment changes must be treated as canonical mission assignment changes.

Required behavior:

- Verify every soldier ID exists.
- Write an append-only update event.
- Write a new mission assignment version.
- Update FalkorDB `ASSIGNED_TO` / `PART_OF_MISSION` edges with version metadata.
- Mark any existing planning runs for that mission as drift candidates.

Assignment update event example:

```json
{
  "updateId": "update-...",
  "appId": "system3",
  "actorId": "operator.id",
  "objectType": "MissionAssignment",
  "objectId": "mission-compound-iron",
  "operation": "ReplaceAssignedSoldiers",
  "beforeHash": "sha256:...",
  "afterHash": "sha256:...",
  "changedFields": ["assignedSoldierIds"],
  "sourceRefs": [
    "mission-compound-iron",
    "soldier-viper-31-actual"
  ],
  "reason": "Assignment changed during planning",
  "occurredAt": "2026-05-03T00:00:00Z"
}
```

### System 3 Drift Triggers

System 3 outputs should be checked for drift when any of these source records change:

- mission objective
- mission classification ceiling
- mission phases
- mission assignments
- ROE rules
- cited intel reports
- selected enemy patterns
- terrain features used by a scenario
- graph relationships connecting the mission to source data
- embeddings for cited intel/pattern/lesson text

Affected outputs:

- COAs
- rehearsal scenarios
- approval decisions
- lessons learned extracted from the run
- downstream deployment outcome payloads

Required drift response:

1. Preserve the original run.
2. Write a `drift_findings` row.
3. Mark affected outputs as `NeedsReview`.
4. Generate a new planning run if updated recommendations are needed.
5. Do not mutate the old agent output to appear current.

## Agent Output Provenance

Every app producing agentic output should follow this shape:

```json
{
  "runId": "planning-run-...",
  "agentName": "COACriticAgent",
  "outputType": "COA",
  "outputId": "coa-mission-compound-iron-1",
  "summary": "Use GroundConvoy for objective...",
  "sourceRefs": [
    {
      "objectType": "Mission",
      "objectId": "mission-compound-iron",
      "recordVersion": 2,
      "fieldPath": "$.objective"
    },
    {
      "objectType": "ROERule",
      "objectId": "roe-human-approval",
      "recordVersion": 1,
      "fieldPath": "$.text"
    },
    {
      "objectType": "IntelReport",
      "objectId": "intel-compound-iron-001",
      "recordVersion": 4,
      "fieldPath": "$.summary"
    }
  ],
  "outputHash": "sha256:...",
  "classificationMarking": "CUI",
  "producedAt": "2026-05-03T00:00:00Z"
}
```

Validation rule:

- `agentTrace[*].inputRefs` and `agentTrace[*].outputRefs` are not enough by themselves.
- Persisted outputs must also include source record versions or hashes so drift can be detected later.

## Drift Detection

Drift exists when an output was generated from one version of data but the current canonical data has changed.

Detect drift by comparing:

- output `inputVersionRefs`
- current canonical `recordVersion`
- current canonical `recordHash`
- current graph edges
- current embedding `textHash`

Drift finding shape:

```json
{
  "driftId": "drift-...",
  "runId": "planning-run-...",
  "outputId": "coa-mission-compound-iron-1",
  "sourceObjectId": "intel-compound-iron-001",
  "expectedVersion": 4,
  "currentVersion": 5,
  "driftType": "SourceRecordChanged",
  "severity": "NeedsReview",
  "detectedAt": "2026-05-03T00:00:00Z"
}
```

Recommended drift types:

- `SourceRecordChanged`
- `SourceRecordDeleted`
- `RelationshipChanged`
- `EmbeddingStale`
- `ClassificationChanged`
- `ApprovalOutdated`

Recommended action:

- mark affected COAs/scenarios as `NeedsReview`
- notify the owning app
- preserve the old output for audit
- generate a new run instead of mutating the old one

## Frontend Contract

The frontend should not assemble operational context. It should pass IDs and display returned projections.

Examples:

Fetch person context:

```json
{
  "personId": "soldier-viper-31-actual"
}
```

Generate COAs:

```json
{
  "missionId": "mission-compound-iron",
  "requestedBy": "operator.id",
  "includeRehearsalScenarios": true
}
```

Approve COA:

```json
{
  "runId": "planning-run-...",
  "coaId": "coa-mission-compound-iron-1",
  "reviewedBy": "commander.id",
  "decision": "Approve",
  "justification": "Approved after review."
}
```

Frontend display should include:

- current object version
- output `runId`
- source citation count
- drift status
- approval status
- classification marking

## Cross-App Requirements

All three apps should follow these requirements:

1. Use the same stable ID for the same object.
2. Keep canonical structured records in Postgres.
3. Keep relationships in FalkorDB.
4. Keep embeddings versioned in pgvector.
5. Keep short-lived state in Redis only.
6. Write every update to an append-only update table.
7. Tie every agent output to source record IDs and versions.
8. Never mutate old agent outputs to hide drift.
9. Create a new run when source data changes materially.
10. Make the frontend pass IDs, not assembled context payloads.
