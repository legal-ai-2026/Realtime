# Shared Data Contract

This contract is for the three applications that share the graph-stack infrastructure:

- Postgres with `pgvector` for canonical records, update ledgers, search, and vector retrieval.
- Redis for short-lived cache, locks, idempotency keys, and planning-run checkpoints.
- FalkorDB for relationship traversal across people, missions, units, intel, ROE, COAs, and lessons.

The frontend should pass stable object IDs, not full object payloads. Backend services resolve IDs through the shared data layer and return outputs with explicit provenance.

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

Every important decision, approval, and update must be persisted to Postgres update tables. Redis loss must not destroy the audit trail once Postgres persistence is added.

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
