# Demo Run

Generate fixtures:

```bash
python scripts/generate_synthetic.py
```

Start the gateway:

```bash
uvicorn src.spire_deploy.gateway.main:app --reload
```

Fetch mission context:

```bash
curl -H "X-API-Key: demo-system3-key" \
  -H "Authorization: Bearer header.payload.signature" \
  http://127.0.0.1:8000/v1/mission-context/mission-compound-iron
```

Propose COAs:

```bash
curl -X POST http://127.0.0.1:8000/v1/coa/propose \
  -H "X-API-Key: demo-system3-key" \
  -H "Authorization: Bearer header.payload.signature" \
  -H "Content-Type: application/json" \
  -d '{"mission_id":"mission-compound-iron","requested_by":"demo.operator","include_rehearsal_scenarios":true}'
```

Expected output includes three COA drafts, three rehearsal scenarios, distinct insertion options, cited ROE rules, and cited intel report IDs.
