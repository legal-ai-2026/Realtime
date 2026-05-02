# System 3: Combat Deployment Intelligence

This repository contains an operational local implementation of System 3, the Foundry-native combat deployment intelligence service. It uses synthetic UNCLASSIFIED data only and represents Foundry Ontology and AIP Logic definitions as versioned specs until live credentials are available.

## Quick Start

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -e .
python scripts/generate_synthetic.py
pytest
export SYSTEM3_API_KEY=local-system3-key
uvicorn spire_deploy.gateway.main:app --reload
```

The gateway requires `X-API-Key` to match the `SYSTEM3_API_KEY` environment variable:

```bash
curl -H "X-API-Key: local-system3-key" \
  http://127.0.0.1:8000/v1/mission-context/mission-compound-iron
```

## Kubernetes Infrastructure

The main System 3 application is not deployed in Kubernetes. The cluster is used only for supporting infrastructure that the externally running application can connect to.

Planned cluster services:

- Postgres with the `pgvector` extension enabled for operational state and vector search.
- Redis for cache, short-lived locks, rate limits, idempotency keys, and optional queue state.
- FalkorDB for relationship-heavy mission, intel, ROE, COA, lesson, and enemy-pattern context.

Recommended Kubernetes resources:

- `Namespace`, for example `system3-infra`.
- `Secret` objects for database passwords and service credentials.
- `StatefulSet` or operator-managed Postgres with persistent storage.
- `StatefulSet` or Helm/operator-managed Redis.
- `StatefulSet` for FalkorDB with persistent storage.
- `Service` objects for internal datastore access.
- `NetworkPolicy` objects restricting datastore access to approved clients.
- Backup `CronJob` resources for persistent stores.
- Optional Prometheus exporters and dashboards for datastore health.

The external app should receive connection settings through environment variables later:

```bash
DATABASE_URL=postgresql://system3:...@postgres-host:5432/system3
REDIS_URL=redis://:...@redis-host:6379/0
FALKORDB_URL=redis://:...@falkordb-host:6379/0
PGVECTOR_ENABLED=true
```

Prefer private connectivity from the app to the cluster, such as VPN, VPC peering, private load balancers, Tailscale, or WireGuard. If public endpoints are unavoidable, require TLS, strong credentials, IP allowlists, and firewall rules. Do not expose unauthenticated Redis or FalkorDB endpoints.

Detailed manifests and run commands are documented in [docs/k8s-infra.md](docs/k8s-infra.md).

## Operational Posture

All fixtures are synthetic and marked at or below simulated `UNCLASSIFIED` / `CUI` ceilings. Production controls such as CBAC, mTLS, DoD PKI, IL5/IL6 deployment, and RMF/cATO are documented targets and are not faked in local code. COA approval remains a human gate.
