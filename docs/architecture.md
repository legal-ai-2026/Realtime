# Architecture

System 3 is represented locally as an operational FastAPI service, deterministic planning agents, synthetic repositories, webhook clients for Systems 1 and 2, and versioned Foundry specs.

The operational local flow is:

1. Load synthetic mission, soldier, ROE, terrain, enemy pattern, and intel data from `data/synthetic/`.
2. Require `X-API-Key` using the `SYSTEM3_API_KEY` environment variable.
3. Serve mission context through `GET /v1/mission-context/{missionId}`.
4. Ingest field evidence through `POST /v1/evidence/ingest`, normalize observations, update mission state, and generate three scenario-inject alternatives.
5. Keep raw evidence, inferred state, generated options, approved injects, and lessons as separate records.
6. Hydrate the served operator console through `GET /v1/missions/{missionId}/dashboard` and the mission-scoped read endpoints.
7. Retrieve mission-scoped decision context through `GET /v1/missions/{missionId}/decision-context` and attach retrieved source refs to COA proposals.
8. Run the planning agent workflow through `POST /v1/coa/propose`.
9. Produce three deterministic COA drafts, rehearsal scenarios, a `runId`, and an auditable agent trace.
10. Attach decision frames, utility estimates, uncertainty, value-of-information guidance, and reliance guidance to COAs and scenario-inject recommendations.
11. Store planning and mission-state records in local stores for lookup and human review.
12. Persist model-backed adaptation candidates as proposed scenario-inject recommendations so LLM output enters the same approval lifecycle.
13. Apply human approval or rejection through scenario-inject and COA approval endpoints.
14. Capture team-level calibration signals through `POST /v1/team-calibration/capture` and expose the latest pressure guidance through `GET /v1/missions/{missionId}/team-calibration`.
15. Capture postdecision outcomes through `POST /v1/decision-outcomes/capture` for calibration feedback.
16. Extract lessons and deployment outcomes for outbound webhook delivery.
17. Keep Foundry Ontology and AIP Logic definitions in `foundry/` until Developer Tier credentials are available.

The planning workflow currently uses five local deterministic agents:

- `MissionContextAgent` loads and links mission context from the repository.
- `EnemyPatternMinerAgent` selects mission-relevant enemy patterns by confidence.
- `ScenarioGeneratorAgent` creates distinct rehearsal scenarios.
- `COACriticAgent` scores COAs, cites ROE/intel, and preserves the human approval gate.
- `PlanningGuardAgent` validates classification ceilings, required citations, and approval state before results leave the workflow.

Decision support is explicit but bounded. Generated COAs, scenario-inject recommendations, and model-backed adaptation candidates carry typed decision-quality metadata: the decision being framed, the utility tradeoff, uncertainty, calibration band, value of collecting more information, and reliance guidance. `BlockApproval` guidance is enforced by approval endpoints; softer guidance is recorded in update ledgers for reviewer accountability.

Team-level calibration is a separate instructor-support loop. It aggregates observable team signals such as communication discipline, leader handoff, tempo management, role clarity, safety discipline, and recovery after friction. The output is pressure guidance for training control, not personnel scoring or formal assessment.

Live Foundry access is isolated behind the OSDK gateway in `src/spire_deploy/osdk/`. Local tests use synthetic repositories; a generated enrollment-specific OSDK package is loaded only when `FOUNDRY_URL` and `FOUNDRY_OSDK_MODULE` are configured.

Production assumptions such as CBAC, mTLS, DoD PKI, IL5/IL6, and RMF/cATO are architecture targets. They are not mocked as false security in local code.

Cross-application data sharing requirements for Postgres, Redis, FalkorDB, and pgvector are defined in [shared-data-contract.md](shared-data-contract.md).
