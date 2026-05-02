# Implementation Notes

The Python package lives in `src/spire_deploy/`.

- `domain/models.py` contains Pydantic models and enum validation.
- `domain/repository.py` loads deterministic synthetic fixtures.
- `logic/local_stubs.py` mimics Foundry AIP Logic output shapes.
- `gateway/main.py` exposes the local API.
- `cross_service/webhooks.py` implements outbound webhook delivery with idempotency keys, timeouts, and 5xx retry behavior.

Run `python scripts/generate_synthetic.py` before starting the gateway if fixture files are missing.
