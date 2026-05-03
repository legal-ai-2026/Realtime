# API Contracts

## Authentication

Operational endpoints require:

- `X-API-Key`, matching the `SYSTEM3_API_KEY` environment variable.

Production mTLS and identity policy are documented targets, not local simulations.

## Gateway

- `GET /v1/healthz`
- `GET /v1/healthz/infrastructure`
- `GET /v1/mission-context/{missionId}`
- `POST /v1/mission/assignment`
- `POST /v1/coa/propose`
- `GET /v1/coa/proposals/{runId}`
- `POST /v1/coa/proposals/{runId}/approval`

`POST /v1/coa/propose` accepts `COAProposeRequest` and returns `COAProposalResponse`:

- `runId`
- `missionId`
- `producedAt`
- `coas`
- `rehearsalScenarios`, empty when `includeRehearsalScenarios` is false
- `agentTrace`, with one result per planning agent, including guardrail warnings and metrics

`GET /v1/coa/proposals/{runId}` returns the stored full `COAProposalResponse`.

`POST /v1/coa/proposals/{runId}/approval` accepts `COAApprovalRequest`:

- `coaId`
- `reviewedBy`
- `decision`, either `Approve` or `Reject`
- `justification`

It returns `COAApprovalResponse` and updates the stored COA state. COAs with `roeStatus=Violation` cannot be approved.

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
