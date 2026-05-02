# Architecture

System 3 is represented locally as a FastAPI gateway, deterministic domain logic, synthetic repositories, webhook clients for Systems 1 and 2, and versioned Foundry specs.

The local flow is:

1. Load synthetic mission, soldier, ROE, terrain, enemy pattern, and intel data from `data/synthetic/`.
2. Serve mission context through `GET /v1/mission-context/{missionId}`.
3. Produce three deterministic COA drafts and rehearsal scenarios through `POST /v1/coa/propose`.
4. Extract lessons and deployment outcomes for outbound webhook delivery.
5. Keep Foundry Ontology and AIP Logic definitions in `foundry/` until Developer Tier credentials are available.

Production assumptions such as CBAC, mTLS, DoD PKI, IL5/IL6, and RMF/cATO are architecture targets. They are not mocked as false security in this local scaffold.
