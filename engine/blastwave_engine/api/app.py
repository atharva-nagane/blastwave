from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Awaitable, Callable, Optional

from fastapi import FastAPI
from fastapi.responses import PlainTextResponse

from blastwave_engine.agent.tools import InjectionLog
from blastwave_engine.api.routes import analytics, drills, incidents, investigate, sessions
from blastwave_engine.api.state import AppState
from blastwave_engine.compiler.seed import load as load_seed_drills
from blastwave_engine.config import Config
from blastwave_engine.db import connect as connect_db
from blastwave_engine.docker import DockerRuntime
from blastwave_engine.live import LiveIncidents
from blastwave_engine.runner import Runner

logger = logging.getLogger(__name__)

StateFactory = Callable[[], Awaitable[AppState]]


async def build_default_state(config: Optional[Config] = None) -> AppState:
    """Real startup wiring: config -> db -> seed drills -> docker runtime ->
    runner (+ reap orphans) -> injection log -> live incidents."""
    cfg = config or Config.load()
    db = await connect_db(cfg.database_url)

    seeded = await load_seed_drills(db)
    logger.info("loaded %d seed drills", seeded)

    runtime = await DockerRuntime.connect(cfg.docker_socket)
    runner = Runner(db, runtime, "demo")
    try:
        reaped = await runner.reap_orphans()
        if reaped:
            logger.warning("reaped %d orphaned drill sandboxes", reaped)
    except Exception as exc:  # startup must not crash on a reaper failure
        logger.error("orphan reaper failed: %s", exc)

    injection_log = InjectionLog()
    live = LiveIncidents(db, runtime, injection_log)

    return AppState(db=db, config=cfg, runtime=runtime, runner=runner, live=live, injection_log=injection_log)


def create_app(state_factory: Optional[StateFactory] = None) -> FastAPI:
    """state_factory lets tests substitute a stub Runtime + in-memory DB
    without needing a live Docker daemon; production uses
    build_default_state via the default factory."""
    factory = state_factory or build_default_state

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.blastwave = await factory()
        yield
        state = app.state.blastwave
        await state.db.close()
        if hasattr(state.runtime, "close"):
            await state.runtime.close()

    app = FastAPI(title="blastwave-engine", lifespan=lifespan)

    @app.get("/health")
    async def health() -> PlainTextResponse:
        return PlainTextResponse("ok")

    app.include_router(incidents.router)
    app.include_router(investigate.router)
    app.include_router(drills.router)
    app.include_router(sessions.router)
    app.include_router(analytics.router)

    return app
