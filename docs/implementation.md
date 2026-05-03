# Implementation Notes

The Python package lives in `src/spire_deploy/`.

- `agents/contracts.py` contains shared planning state, evidence references, agent result models, and typed COA proposal responses.
- `agents/agentic.py` implements the model-backed evidence extractor, cognitive state estimator, scenario director, safety auditor, and AAR agent orchestration.
- `agents/openai_client.py` wraps the OpenAI Responses API for strict JSON agent calls without storing API keys.
- `agents/local.py` implements deterministic local planning and guardrail agents.
- `agents/orchestrator.py` runs the COA planning workflow in order.
- `agents/store.py` defines the planning run storage boundary with in-memory, Redis, and Postgres implementations. Postgres persists planning runs, agent outputs, COAs, rehearsal scenarios, approval events, and update events when `DATABASE_URL` is configured.
- `domain/models.py` contains Pydantic models and enum validation.
- `domain/repository.py` loads deterministic synthetic fixtures.
- `infra/health.py` checks configured external datastore reachability without exposing credentials.
- `logic/decision_support.py` contains deterministic decision-science helpers for decision framing, utility scoring, uncertainty, value of information, and reliance guidance.
- `logic/local_stubs.py` contains deterministic logic helpers used by local agents and tests.
- `logic/mission_state.py` implements the evidence-to-state loop and storage boundary: field evidence normalization, observable-proxy state estimation, scenario-inject recommendation alternatives, immutable ingest snapshots, approved-inject records, and lesson capture. When `DATABASE_URL` is configured, these mission-state records are persisted in Postgres.
- `gateway/main.py` exposes the local API, including `POST /v1/agentic/adapt` for OpenAI-backed training adaptation.
- `gateway/auth.py` enforces the local service API key from `SYSTEM3_API_KEY`.
- `frontend/` contains the dependency-free operator console served by the gateway at `/` and `/app`.
- `cross_service/webhooks.py` implements outbound webhook delivery with idempotency keys, timeouts, and 5xx retry behavior.
- `config.py` reads optional external infrastructure connection settings from environment variables and can produce redacted diagnostics.

Run `python scripts/generate_synthetic.py` before starting the gateway if fixture files are missing. Start the service with `SYSTEM3_API_KEY` set. To enable model-backed adaptation, also set `OPENAI_API_KEY`; `OPENAI_MODEL` defaults to `gpt-5.4-mini`.

Decision-quality metadata is generated in-process and stored inside existing JSON payloads. It is not a validated operational prediction: it is reviewer-facing support that makes objectives, uncertainty, utility tradeoffs, and reliance guidance explicit while preserving the human approval gate.
