from __future__ import annotations

import os
import tomllib
from pathlib import Path
from typing import Optional

from pydantic import BaseModel


def _default_agent_max_steps() -> int:
    return 8


class Config(BaseModel):
    database_url: str
    prometheus_url: str
    loki_url: str
    docker_socket: Optional[str] = None
    operator_token: str
    internal_token: str
    llm_api_key: Optional[str] = None
    llm_api_url: Optional[str] = None
    llm_model: Optional[str] = None
    agent_max_steps: int = _default_agent_max_steps()

    @classmethod
    def load(cls, toml_path: str | Path = "blastwave.toml") -> "Config":
        """An optional TOML file merged with BLASTWAVE_-prefixed env vars,
        env taking precedence."""
        values: dict = {}

        path = Path(toml_path)
        if path.is_file():
            with path.open("rb") as f:
                values.update(tomllib.load(f))

        for field_name in cls.model_fields:
            env_name = f"BLASTWAVE_{field_name.upper()}"
            if env_name in os.environ:
                values[field_name] = os.environ[env_name]

        if "agent_max_steps" in values:
            values["agent_max_steps"] = int(values["agent_max_steps"])

        return cls.model_validate(values)
