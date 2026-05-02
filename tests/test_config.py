from __future__ import annotations

import pytest

from spire_deploy.config import load_settings


def test_load_settings_defaults_to_no_external_backends() -> None:
    settings = load_settings({})
    assert settings.system3_api_key is None
    assert settings.configured_backends == set()
    assert settings.pgvector_enabled is False


def test_load_settings_reads_datastore_urls_and_pgvector_flag() -> None:
    settings = load_settings(
        {
            "SYSTEM3_API_KEY": "local-key",
            "DATABASE_URL": "postgresql://system3:pass@postgres:5432/system3",
            "REDIS_URL": "redis://:pass@redis:6379/0",
            "FALKORDB_URL": "rediss://:pass@falkordb:6379/0",
            "PGVECTOR_ENABLED": "true",
        }
    )
    assert settings.require_api_key() == "local-key"
    assert settings.configured_backends == {"postgres", "redis", "falkordb", "pgvector"}


def test_load_settings_rejects_invalid_backend_urls() -> None:
    with pytest.raises(ValueError, match="DATABASE_URL"):
        load_settings({"DATABASE_URL": "mysql://system3:pass@mysql:3306/system3"})


def test_load_settings_rejects_invalid_boolean() -> None:
    with pytest.raises(ValueError, match="PGVECTOR_ENABLED"):
        load_settings({"PGVECTOR_ENABLED": "sometimes"})
