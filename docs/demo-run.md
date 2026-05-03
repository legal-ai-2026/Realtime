# Operational Run

Generate fixtures:

```bash
python scripts/generate_synthetic.py
```

Start the gateway:

```bash
export SYSTEM3_API_KEY=local-system3-key
uvicorn spire_deploy.gateway.main:app --reload
```

Fetch mission context:

```bash
curl -H "X-API-Key: local-system3-key" \
  http://127.0.0.1:8000/v1/mission-context/mission-compound-iron
```

Propose COAs:

```bash
curl -X POST http://127.0.0.1:8000/v1/coa/propose \
  -H "X-API-Key: local-system3-key" \
  -H "Content-Type: application/json" \
  -d '{"mission_id":"mission-compound-iron","requested_by":"system3.operator","include_rehearsal_scenarios":true}'
```

Expected output includes three COA drafts, three rehearsal scenarios, distinct insertion options, cited ROE rules, cited intel report IDs, and an `agentTrace` for the planning workflow.
