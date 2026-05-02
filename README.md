# System 3: Combat Deployment Intelligence Demo

This repository contains a local, deterministic scaffold for System 3, the Foundry-native combat deployment intelligence demo. It uses synthetic UNCLASSIFIED data only and represents Foundry Ontology and AIP Logic definitions as versioned specs until live credentials are available.

## Quick Start

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python scripts/generate_synthetic.py
pytest
uvicorn src.spire_deploy.gateway.main:app --reload
```

The gateway requires `X-API-Key: demo-system3-key` and a structurally valid demo JWT, for example:

```bash
curl -H "X-API-Key: demo-system3-key" \
  -H "Authorization: Bearer header.payload.signature" \
  http://127.0.0.1:8000/v1/mission-context/mission-compound-iron
```

## Demo Posture

All fixtures are synthetic and marked at or below simulated `UNCLASSIFIED` / `CUI` ceilings. Production controls such as CBAC, mTLS, DoD PKI, IL5/IL6 deployment, and RMF/cATO are documented targets and are not faked in local code. COA approval remains a human gate.
