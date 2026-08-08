from __future__ import annotations

from dataclasses import dataclass

from starlette.requests import Request

from blastwave_engine.agent.tools import InjectionLog
from blastwave_engine.config import Config
from blastwave_engine.db import SqlitePool
from blastwave_engine.docker import Runtime
from blastwave_engine.live import LiveIncidents
from blastwave_engine.runner import Runner


@dataclass
class AppState:
    db: SqlitePool
    config: Config
    runtime: Runtime
    runner: Runner
    live: LiveIncidents
    injection_log: InjectionLog


def get_state(request: Request) -> AppState:
    return request.app.state.blastwave
