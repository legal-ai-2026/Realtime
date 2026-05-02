# API Contracts

## Authentication

Demo endpoints require:

- `X-API-Key: demo-system3-key`
- `Authorization: Bearer header.payload.signature`

The JWT check validates structure only. Production mTLS and identity policy are documented targets, not local simulations.

## Gateway

- `GET /v1/healthz`
- `GET /v1/mission-context/{missionId}`
- `POST /v1/mission/assignment`
- `POST /v1/coa/propose`

## Outbound Webhooks

System 1 lessons learned:

- `POST /v1/lessons-learned`
- Payload: `LessonsLearnedBatch`
- Required header: `Idempotency-Key`

System 2 deployment outcomes:

- `POST /v1/deployment-outcomes`
- Payload: `DeploymentOutcomesBatch`
- Required header: `Idempotency-Key`
