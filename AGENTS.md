# Repository Guidelines

## Project Structure & Module Organization

This repo supports System 3, the Foundry-native combat deployment intelligence service. Organize code around operational surfaces and integration boundaries:

- `src/ontology/` for object, link, action, and marking definitions.
- `src/aip_logic/` for `scenario_generator`, `coa_critic`, `lessons_extractor`, and `enemy_pattern_miner`.
- `src/gateway/` for optional FastAPI shims and webhook contracts with Systems 1 and 2.
- `src/osdk/` for generated or wrapped OSDK client usage.
- `data/synthetic/` for generated soldiers, missions, intel reports, patterns, AARs, and telemetry.
- `tests/` mirroring `src/` for unit, contract, and eval tests.

Do not commit secrets, real mission data, PII, or classified material.

## Build, Test, and Development Commands

No runnable stack is committed. When added, prefer:

- `python -m venv .venv && source .venv/bin/activate` to create a Python 3.11 environment.
- `pip install -r requirements.txt` to install Python dependencies.
- `npm install` only if Workshop widgets or OSDK TypeScript clients are added.
- `pytest` to run unit and contract tests.
- `promptfoo eval` to run guardrail and grounding checks.
- `uvicorn src.gateway.main:app --reload` to run the optional local gateway.

Document Foundry Developer Tier setup separately; credentials belong in Foundry Secrets Manager or ignored local env files.

## Coding Style & Naming Conventions

Use Python 3.11 for services and data generation. Prefer typed functions, `snake_case` modules, and Pydantic API models. Use TypeScript only for OSDK or UI code, with `camelCase` variables and `PascalCase` types/components.

Name Ontology actions and object types exactly as designed, for example `GenerateRehearsalScenario`, `MissionPhase`, and `ClassificationMarking`. Keep ROE and classification checks explicit.

## Testing Guidelines

Tests should cover action validation, webhook payloads, OSDK reads/actions, and AIP Logic outputs. Include evals asserting three rehearsal variants, distinct insertion methods, cited enemy patterns, ROE status, and classification ceilings.

Use synthetic fixtures only. Mark Foundry network tests as integration tests and skip them unless credentials are present.

## Commit & Pull Request Guidelines

No commit history exists yet. Use concise, imperative commits such as `Add rehearsal scenario evals` or `Implement System 2 webhook contract`.

Pull requests should include purpose, affected operational flow, verification commands, and security notes. Attach screenshots for UI changes and sample JSON for API changes.

## Security & Compliance

Maintain the operational local posture as UNCLASSIFIED synthetic data with simulated CUI/FOUO markings. Production assumptions such as CBAC, mTLS, DoD PKI, IL5/IL6, and RMF/cATO should be documented but not faked in code. Preserve the human COA approval gate; never implement autonomous execution.
