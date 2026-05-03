# Architecture

System 3 is represented locally as an operational FastAPI service, deterministic planning agents, synthetic repositories, webhook clients for Systems 1 and 2, and versioned Foundry specs.

The operational local flow is:

1. Load synthetic mission, soldier, ROE, terrain, enemy pattern, and intel data from `data/synthetic/`.
2. Require `X-API-Key` using the `SYSTEM3_API_KEY` environment variable.
3. Serve mission context through `GET /v1/mission-context/{missionId}`.
4. Run the planning agent workflow through `POST /v1/coa/propose`.
5. Produce three deterministic COA drafts, rehearsal scenarios, a `runId`, and an auditable agent trace.
6. Store the planning run in the local run store for lookup and human review.
7. Apply human approval or rejection through the COA approval endpoint.
8. Extract lessons and deployment outcomes for outbound webhook delivery.
9. Keep Foundry Ontology and AIP Logic definitions in `foundry/` until Developer Tier credentials are available.

The planning workflow currently uses five local deterministic agents:

- `MissionContextAgent` loads and links mission context from the repository.
- `EnemyPatternMinerAgent` selects mission-relevant enemy patterns by confidence.
- `ScenarioGeneratorAgent` creates distinct rehearsal scenarios.
- `COACriticAgent` scores COAs, cites ROE/intel, and preserves the human approval gate.
- `PlanningGuardAgent` validates classification ceilings, required citations, and approval state before results leave the workflow.

Production assumptions such as CBAC, mTLS, DoD PKI, IL5/IL6, and RMF/cATO are architecture targets. They are not mocked as false security in local code.

Cross-application data sharing requirements for Postgres, Redis, FalkorDB, and pgvector are defined in [shared-data-contract.md](shared-data-contract.md).
