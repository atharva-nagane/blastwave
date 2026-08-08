"""§6.2 live plane. An operator injects a fault into the running demo
stack and an incident opens; the agent (§13) investigates it and the
compiler (§10) can turn it into a drill. This is the *only* path allowed
to touch the live `ledger` project (§8.5) — the drill runner never can."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel

from blastwave_engine import fault as fault_mod
from blastwave_engine.agent.tools import InjectionLog
from blastwave_engine.compiler import default_fault_params
from blastwave_engine.db import SqlitePool
from blastwave_engine.docker import Runtime
from blastwave_engine.fault import FaultError, describe_kind

LIVE_PROJECT = "ledger"


class LiveError(Exception):
    pass


class UnknownFaultKindError(LiveError):
    def __init__(self, fault_kind: str) -> None:
        super().__init__(f"unknown fault kind '{fault_kind}'")
        self.fault_kind = fault_kind


class NotActiveError(LiveError):
    def __init__(self, incident_id: str) -> None:
        super().__init__(f"incident {incident_id} not found or already resolved")
        self.incident_id = incident_id


@dataclass
class _ActiveInjection:
    fault_kind: str
    fault_params: dict[str, Any]
    target_service: str
    handle: Any  # fault.FaultHandle


class InjectedIncident(BaseModel):
    incident_id: str
    fault_kind: str
    target_service: str
    started_at: str


class LiveIncidents:
    def __init__(self, pool: SqlitePool, runtime: Runtime, log: InjectionLog) -> None:
        self.pool = pool
        self.runtime = runtime
        self.log = log
        self._active: dict[str, _ActiveInjection] = {}

    async def inject(self, fault_kind: str, alert_name: str) -> InjectedIncident:
        desc = describe_kind(fault_kind)
        if desc is None:
            raise UnknownFaultKindError(fault_kind)
        params = default_fault_params(fault_kind)
        target_service = params.get("target_service") or "rate-svc"

        injector = fault_mod.build_injector(fault_kind, params, self.runtime)
        if injector is None:
            raise UnknownFaultKindError(fault_kind)
        ctx = await fault_mod.resolve_target(self.runtime, LIVE_PROJECT, target_service)

        started = datetime.now(timezone.utc)
        self.log.record(LIVE_PROJECT, target_service, int(started.timestamp()))
        handle = await injector.inject(ctx)

        incident_id = str(uuid.uuid4())
        async with self.pool.acquire_cm() as conn:
            await conn.execute(
                "insert into incidents (id, title, started_at, alert_name, source, fault_kind) "
                "values (?, ?, ?, ?, 'injected', ?)",
                (incident_id, f"Live: {desc.true_root_cause}", started.isoformat(), alert_name, fault_kind),
            )
            await conn.commit()

        self._active[incident_id] = _ActiveInjection(
            fault_kind=fault_kind, fault_params=params, target_service=target_service, handle=handle
        )

        return InjectedIncident(
            incident_id=incident_id,
            fault_kind=fault_kind,
            target_service=target_service,
            started_at=started.isoformat(),
        )

    async def resolve(self, incident_id: str) -> None:
        injection = self._active.pop(incident_id, None)
        if injection is None:
            raise NotActiveError(incident_id)

        injector = fault_mod.build_injector(injection.fault_kind, injection.fault_params, self.runtime)
        if injector is not None:
            try:
                ctx = await fault_mod.resolve_target(self.runtime, LIVE_PROJECT, injection.target_service)
                await injector.clear(injection.handle, ctx)
            except FaultError:
                pass

        async with self.pool.acquire_cm() as conn:
            await conn.execute(
                "update incidents set ended_at = ? where id = ?",
                (datetime.now(timezone.utc).isoformat(), incident_id),
            )
            await conn.commit()
