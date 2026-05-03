# System 3: Combat Deployment Intelligence

This repository contains an operational local implementation of System 3, the Foundry-native combat deployment intelligence service. It uses synthetic UNCLASSIFIED data only and represents Foundry Ontology and AIP Logic definitions as versioned specs until live credentials are available.

## Quick Start

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -e .
python scripts/generate_synthetic.py
pytest
export SYSTEM3_API_KEY=local-system3-key
export OPENAI_API_KEY=sk-...
export OPENAI_MODEL=gpt-5.4-mini
uvicorn spire_deploy.gateway.main:app --reload
```

The operator console is served by the gateway:

```text
http://127.0.0.1:8000/app
```

The gateway requires `X-API-Key` to match the `SYSTEM3_API_KEY` environment variable:

```bash
curl -H "X-API-Key: local-system3-key" \
  http://127.0.0.1:8000/v1/mission-context/mission-compound-iron
```

## External Infrastructure

System 3 does not provision shared infrastructure in this repository. The application can connect to externally managed Postgres with `pgvector`, Redis, and FalkorDB when these environment variables are provided:

```bash
DATABASE_URL=postgresql://system3:...@postgres-host:5432/system3
REDIS_URL=redis://:...@redis-host:6379/0
FALKORDB_URL=redis://:...@falkordb-host:6379/0
PGVECTOR_ENABLED=true
FOUNDRY_URL=https://<your-enrollment>.palantirfoundry.com
FOUNDRY_OSDK_MODULE=<generated_python_osdk_package>
FOUNDRY_CLIENT_ID=<developer-console-client-id>
FOUNDRY_CLIENT_SECRET=<developer-console-client-secret>
FOUNDRY_WRITE_MODE=disabled
```

Keep real values in your deployment environment, secret manager, or an ignored local env file such as `.env.graph-stack`. Use [.env.example](.env.example) for the expected shape. Without `DATABASE_URL`, planning runs use Redis when `REDIS_URL` is configured and otherwise fall back to in-memory storage.
When `DATABASE_URL` is configured, planning runs, generated agent outputs, COAs, rehearsal scenarios, mission-state evidence, state estimates, recommendations, approved injects, lessons, approval events, and update events are persisted in Postgres. If both `DATABASE_URL` and `REDIS_URL` are configured, Postgres is the durable store and Redis is used as a best-effort cache/checkpoint for planning runs.
Set `FOUNDRY_WRITE_MODE=best_effort` to mirror supported local actions into the generated Foundry OSDK action client without blocking local responses. Set it to `required` only after the generated OSDK package and Foundry credentials are installed in the runtime image; failed Foundry action calls then return a 502.

For frontend integration, use [docs/frontend-integration.md](docs/frontend-integration.md). For cross-application data sharing, stable IDs, provenance, and drift tracking, use [docs/shared-data-contract.md](docs/shared-data-contract.md).
For live Foundry OSDK setup, use [docs/foundry-setup.md](docs/foundry-setup.md). The gateway exposes `GET /v1/foundry/status` to confirm whether the generated OSDK module and credentials are configured.

## Agentic Planning

System 3 now has two connected local workflows plus one model-backed adaptation workflow.

The mission/training-state loop keeps raw evidence, inferred state, generated options, approved scenario injects, and lessons learned separate:

- `POST /v1/evidence/ingest` normalizes field evidence into observations.
- The state estimator updates observable-proxy metrics such as fatigue load, communication degradation, situational confusion, leadership stress, tempo loss, and safety-margin risk.
- The recommendation generator returns a recommended change, a safer fallback, and a hold-current-state option, each with an evidence bundle and policy checks.
- Each recommendation includes decision-science metadata: a decision frame, utility score, uncertainty, value-of-information guidance, and reliance guidance.
- `POST /v1/scenario-injects/{recommendationId}/approval` is the human approval boundary for scenario injects.
- `POST /v1/lessons-learned/capture` records the post-action lesson from an approved inject and AAR note.
- `POST /v1/team-calibration/capture` records observable team-level calibration signals such as comms discipline, leader handoff, tempo, role clarity, safety discipline, and recovery after friction.
- `GET /v1/missions/{missionId}/team-calibration` returns the latest team calibration report and pressure guidance for instructor review.
- Frontends can hydrate the whole loop through `GET /v1/missions/{missionId}/dashboard` or fetch specific evidence, observations, state history, recommendations, injects, and lessons through mission-scoped read endpoints.

COA proposal runs through an explicit local agent workflow:

- `MissionContextAgent` loads mission context.
- `EnemyPatternMinerAgent` selects relevant enemy patterns.
- `ScenarioGeneratorAgent` creates rehearsal variants.
- `COACriticAgent` scores COAs and assigns ROE status.
- `PlanningGuardAgent` validates classification ceilings, required citations, and the human approval gate.

`POST /v1/coa/propose` returns a typed COA proposal response with `runId`, `coas`, optional `rehearsalScenarios`, `sourceRefs`, and `agentTrace` so callers can inspect the exact records behind each output. Callers from System 1 or System 2 can pass upstream `sourceRefs` instead of full external records; System 3 carries those refs onto every generated COA and rehearsal scenario. Stored runs can be fetched with `GET /v1/coa/proposals/{runId}` and reviewed through `POST /v1/coa/proposals/{runId}/approval`. Approval and update ledgers are available through `GET /v1/coa/proposals/{runId}/approval-events` and `GET /v1/update-events`. `GET /v1/healthz/infrastructure` reports configured datastore reachability without returning passwords.

COAs also include decision frames, utility estimates, uncertainty, value-of-information guidance, and reliance guidance. `BlockApproval` guidance is enforced by approval endpoints; other reliance guidance is logged with reviewer decisions.

The model-backed adaptation path is enabled by `OPENAI_API_KEY`:

- `POST /v1/agentic/adapt` runs five AI agents: evidence ingest, cognitive state estimator, scenario director, safety/doctrine auditor, and AAR agent.
- The endpoint returns typed extracted evidence, latent cognitive/readiness state, up to three candidate scenario changes, persisted draft scenario recommendations, safety audit decisions, an AAR preview card, and an agent trace with prompt versions and model IDs.
- The endpoint drafts recommendations only. It does not create approved scenario injects or bypass the existing human approval path.

Postdecision calibration feedback can be captured through `POST /v1/decision-outcomes/capture`. The endpoint records realized benefit, realized harm, and calibration labels in the update ledger for later evaluation.
Team-level calibration is intentionally separate from personnel assessment. It records team behaviors and pressure guidance only; it does not rank soldiers, create pass/fail judgments, or infer mental state.

## Operational Posture

All fixtures are synthetic and marked at or below simulated `UNCLASSIFIED` / `CUI` ceilings. Production controls such as CBAC, mTLS, DoD PKI, IL5/IL6 deployment, and RMF/cATO are documented targets and are not faked in local code. COA approval remains a human gate.
