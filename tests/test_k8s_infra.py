from __future__ import annotations

from pathlib import Path

INFRA_DIR = Path("k8s/infra")


def test_k8s_infra_manifests_define_only_supporting_services() -> None:
    combined = "\n".join(path.read_text(encoding="utf-8") for path in INFRA_DIR.glob("*.yaml"))
    assert "spire_deploy.gateway" not in combined
    assert "uvicorn" not in combined
    assert "kind: Deployment" not in combined
    assert "kind: StatefulSet" in combined
    assert "postgres-pgvector" in combined
    assert "redis" in combined
    assert "falkordb" in combined


def test_kustomization_excludes_example_secret_and_network_policy() -> None:
    kustomization = (INFRA_DIR / "kustomization.yaml").read_text(encoding="utf-8")
    assert "secrets.example.yaml" not in kustomization
    assert "network-policy.example.yaml" not in kustomization
    assert "postgres-pgvector.yaml" in kustomization
    assert "redis.yaml" in kustomization
    assert "falkordb.yaml" in kustomization


def test_postgres_manifest_enables_pgvector_extension() -> None:
    manifest = (INFRA_DIR / "postgres-pgvector.yaml").read_text(encoding="utf-8")
    assert "pgvector/pgvector:" in manifest
    assert "CREATE EXTENSION IF NOT EXISTS vector;" in manifest
