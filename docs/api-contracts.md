# API Contracts

## Authentication

Operational endpoints require:

- `X-API-Key`, matching the `SYSTEM3_API_KEY` environment variable.

Production mTLS and identity policy are documented targets, not local simulations.

## Gateway

- `GET /v1/healthz`
- `GET /v1/mission-context/{missionId}`
- `POST /v1/mission/assignment`
- `POST /v1/coa/propose`

`POST /v1/coa/propose` accepts `COAProposeRequest` and returns `COAProposalResponse`:

- `missionId`
- `coas`
- `rehearsalScenarios`, empty when `includeRehearsalScenarios` is false
- `agentTrace`, with one result per planning agent, including guardrail warnings and metrics

## Outbound Webhooks

System 1 lessons learned:

- `POST /v1/lessons-learned`
- Payload: `LessonsLearnedBatch`
- Required header: `Idempotency-Key`

System 2 deployment outcomes:

- `POST /v1/deployment-outcomes`
- Payload: `DeploymentOutcomesBatch`
- Required header: `Idempotency-Key`
