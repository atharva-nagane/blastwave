import os

import pytest

from blastwave_engine.config import Config


def test_load_from_env_only(tmp_path, monkeypatch):
    monkeypatch.setenv("BLASTWAVE_DATABASE_URL", "sqlite::memory:")
    monkeypatch.setenv("BLASTWAVE_PROMETHEUS_URL", "http://localhost:9090")
    monkeypatch.setenv("BLASTWAVE_LOKI_URL", "http://localhost:3100")
    monkeypatch.setenv("BLASTWAVE_OPERATOR_TOKEN", "op-token")
    monkeypatch.setenv("BLASTWAVE_INTERNAL_TOKEN", "internal-token")

    config = Config.load(toml_path=tmp_path / "missing.toml")

    assert config.database_url == "sqlite::memory:"
    assert config.operator_token == "op-token"
    assert config.internal_token == "internal-token"
    assert config.docker_socket is None
    assert config.llm_api_key is None
    assert config.agent_max_steps == 8


def test_env_overrides_toml_file(tmp_path, monkeypatch):
    toml_file = tmp_path / "blastwave.toml"
    toml_file.write_text(
        'database_url = "sqlite://from-toml.db"\n'
        'prometheus_url = "http://toml:9090"\n'
        'loki_url = "http://toml:3100"\n'
        "agent_max_steps = 3\n",
        encoding="utf-8",
    )

    monkeypatch.setenv("BLASTWAVE_OPERATOR_TOKEN", "op-token")
    monkeypatch.setenv("BLASTWAVE_INTERNAL_TOKEN", "internal-token")
    monkeypatch.setenv("BLASTWAVE_PROMETHEUS_URL", "http://env:9090")

    config = Config.load(toml_path=toml_file)

    assert config.database_url == "sqlite://from-toml.db"
    assert config.prometheus_url == "http://env:9090"
    assert config.agent_max_steps == 3


def test_missing_required_field_raises(tmp_path, monkeypatch):
    for key in list(os.environ):
        if key.startswith("BLASTWAVE_"):
            monkeypatch.delenv(key, raising=False)

    with pytest.raises(Exception):
        Config.load(toml_path=tmp_path / "missing.toml")
