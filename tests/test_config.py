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
            "OPENAI_API_KEY": "openai-key",
            "OPENAI_MODEL": "gpt-5.4-mini",
            "OPENAI_BASE_URL": "https://api.openai.com/v1",
            "FOUNDRY_URL": "https://example.palantirfoundry.com",
            "FOUNDRY_OSDK_MODULE": "system3_osdk",
            "FOUNDRY_CLIENT_ID": "foundry-client",
            "FOUNDRY_CLIENT_SECRET": "foundry-secret",
            "FOUNDRY_WRITE_MODE": "best_effort",
            "DATABASE_URL": "postgresql://system3:pass@postgres:5432/system3",
            "PGVECTOR_CONNECTION_STRING": "postgresql+psycopg://system3:pass@postgres:5432/system3",
            "REDIS_URL": "redis://:pass@redis:6379/0",
            "FALKORDB_URL": "rediss://:pass@falkordb:6379/0",
            "FALKORDB_BROWSER_URL": "http://falkordb:3000",
            "PGVECTOR_ENABLED": "true",
            "POSTGRES_HOST": "postgres",
            "POSTGRES_PORT": "5432",
            "POSTGRES_DB": "system3",
            "POSTGRES_USER": "system3",
            "POSTGRES_PASSWORD": "pass",
            "REDIS_HOST": "redis",
            "REDIS_PORT": "6379",
            "REDIS_PASSWORD": "pass",
            "FALKORDB_HOST": "falkordb",
            "FALKORDB_PORT": "6379",
            "FALKORDB_PASSWORD": "pass",
        }
    )
    assert settings.require_api_key() == "local-key"
    assert settings.openai_api_key == "openai-key"
    assert settings.openai_model == "gpt-5.4-mini"
    assert settings.openai_base_url == "https://api.openai.com/v1"
    assert settings.foundry_url == "https://example.palantirfoundry.com"
    assert settings.foundry_osdk_module == "system3_osdk"
    assert settings.foundry_write_mode == "best_effort"
    assert settings.configured_backends == {"postgres", "redis", "falkordb", "pgvector", "foundry"}
    assert settings.postgres_port == 5432
    assert settings.redis_port == 6379
    assert settings.falkordb_browser_url == "http://falkordb:3000"


def test_load_settings_implies_pgvector_when_connection_string_is_present() -> None:
    settings = load_settings(
        {
            "PGVECTOR_CONNECTION_STRING": "postgresql+psycopg://system3:pass@postgres:5432/system3",
        }
    )

    assert settings.pgvector_enabled is True
    assert "pgvector" in settings.configured_backends


def test_redacted_summary_hides_url_passwords() -> None:
    settings = load_settings(
        {
            "DATABASE_URL": "postgresql://system3:secret@postgres:5432/system3",
            "REDIS_URL": "redis://:secret@redis:6379/0",
            "FALKORDB_URL": "redis://:secret@falkordb:6379",
            "FOUNDRY_URL": "https://example.palantirfoundry.com",
            "FOUNDRY_OSDK_MODULE": "system3_osdk",
            "FOUNDRY_TOKEN": "foundry-token",
        }
    )

    summary = settings.redacted_summary()

    assert summary["database_url"] == "postgresql://system3:***@postgres:5432/system3"
    assert summary["redis_url"] == "redis://***@redis:6379/0"
    assert summary["falkordb_url"] == "redis://***@falkordb:6379"
    assert summary["openai_configured"] is False
    assert summary["foundry_url"] == "https://example.palantirfoundry.com"
    assert summary["foundry_token_configured"] is True
    assert summary["foundry_write_mode"] == "disabled"


def test_load_settings_rejects_invalid_backend_urls() -> None:
    with pytest.raises(ValueError, match="DATABASE_URL"):
        load_settings({"DATABASE_URL": "mysql://system3:pass@mysql:3306/system3"})


def test_load_settings_rejects_invalid_boolean() -> None:
    with pytest.raises(ValueError, match="PGVECTOR_ENABLED"):
        load_settings({"PGVECTOR_ENABLED": "sometimes"})


def test_load_settings_rejects_invalid_foundry_write_mode() -> None:
    with pytest.raises(ValueError, match="FOUNDRY_WRITE_MODE"):
        load_settings({"FOUNDRY_WRITE_MODE": "always"})


def test_load_settings_rejects_invalid_port() -> None:
    with pytest.raises(ValueError, match="REDIS_PORT"):
        load_settings({"REDIS_PORT": "not-a-port"})
