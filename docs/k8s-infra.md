# Kubernetes Infrastructure

The Kubernetes cluster hosts only supporting datastores. The System 3 application runs outside the cluster and connects to these services through private networking, port-forwarding, or controlled private load balancers.

## Scope

Included:

- Postgres with the `pgvector` extension.
- Redis.
- FalkorDB server.
- Cluster-internal services and persistent volume claims.
- Example secret and network policy manifests.

Not included:

- System 3 application deployment.
- Public ingress for the application.
- Automatically generated passwords.
- Production backup, restore, or secret-manager automation.

## Prerequisites

- `kubectl` configured for the target cluster.
- A default storage class, or edits to add `storageClassName` to each `volumeClaimTemplates` entry.
- A secret named `system3-infra-secrets` in the `system3-infra` namespace.

## Create Secrets

Create the namespace first:

```bash
kubectl apply -f k8s/infra/namespace.yaml
```

Create the datastore secret with values from your password manager or secret-management workflow:

```bash
kubectl -n system3-infra create secret generic system3-infra-secrets \
  --from-literal=postgres-user=system3 \
  --from-literal=postgres-password='<postgres-password>' \
  --from-literal=redis-password='<redis-password>' \
  --from-literal=falkordb-password='<falkordb-password>'
```

The file `k8s/infra/secrets.example.yaml` documents the required keys. It is intentionally excluded from `kustomization.yaml`.

## Apply Infrastructure

Render first:

```bash
kubectl kustomize k8s/infra
```

Apply the datastore manifests:

```bash
kubectl apply -k k8s/infra
```

Check rollout and storage:

```bash
kubectl -n system3-infra get pods,svc,pvc
kubectl -n system3-infra rollout status statefulset/postgres-pgvector
kubectl -n system3-infra rollout status statefulset/redis
kubectl -n system3-infra rollout status statefulset/falkordb
```

## Verify pgvector

After Postgres starts, verify that the `vector` extension exists in the `system3` database:

```bash
kubectl -n system3-infra exec statefulset/postgres-pgvector -- \
  sh -c 'PGPASSWORD="$POSTGRES_PASSWORD" psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "\dx vector"'
```

## Connect From The External App

For local development, port-forward each service:

```bash
kubectl -n system3-infra port-forward svc/postgres-pgvector 5432:5432
kubectl -n system3-infra port-forward svc/redis 6379:6379
kubectl -n system3-infra port-forward svc/falkordb 6380:6379
```

Then configure the external app:

```bash
DATABASE_URL=postgresql://system3:<postgres-password>@127.0.0.1:5432/system3
REDIS_URL=redis://:<redis-password>@127.0.0.1:6379/0
FALKORDB_URL=redis://:<falkordb-password>@127.0.0.1:6380/0
PGVECTOR_ENABLED=true
```

For non-local operation, prefer private connectivity from the external app to the cluster. Use private load balancers, VPN, VPC peering, Tailscale, WireGuard, or an equivalent controlled network path. Do not expose unauthenticated Redis or FalkorDB endpoints.

## Optional Network Policy

`k8s/infra/network-policy.example.yaml` is not applied by default because the main app is outside the cluster and access patterns vary by environment. Apply an adapted policy only after confirming how the external application reaches the datastore services.
