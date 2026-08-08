from __future__ import annotations

import math
import threading
from dataclasses import dataclass
from typing import Awaitable, TypeVar

from blastwave_engine.agent import AgentTools, BlastRadiusError, DockerWrappedError, ObservabilityWrappedError
from blastwave_engine.docker import DockerError, Runtime
from blastwave_engine.observability import LokiClient, ObservabilityError, PrometheusClient

T = TypeVar("T")


async def _docker_call(coro: Awaitable[T]) -> T:
    try:
        return await coro
    except DockerError as exc:
        raise DockerWrappedError(exc) from exc


async def _obs_call(coro: Awaitable[T]) -> T:
    try:
        return await coro
    except ObservabilityError as exc:
        raise ObservabilityWrappedError(exc) from exc


@dataclass
class ChangeEvent:
    at_unix: int
    project: str
    target_service: str


class InjectionLog:
    """§13.3 #5 backing (§14 seam): a record that *something* changed on a
    service at a time. It deliberately does not carry the fault kind or
    root cause — a real deploy feed tells you a change happened, not what
    broke — so the agent still has to diagnose the effect from telemetry."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._events: list[ChangeEvent] = []

    def record(self, project: str, target_service: str, at_unix: int) -> None:
        with self._lock:
            self._events.append(ChangeEvent(at_unix=at_unix, project=project, target_service=target_service))

    def since(self, project: str, start: int, end: int) -> list[ChangeEvent]:
        with self._lock:
            return [e for e in self._events if e.project == project and start <= e.at_unix <= end]


def topology() -> dict:
    """Static Ledger dependency map (§13.3 #6) so the agent can reason
    about how a fault on one service propagates to another."""
    return {
        "services": {
            "ledger-api": {"depends_on": ["ledger-db", "ledger-cache", "rate-svc"], "user_facing": True},
            "rate-svc": {"depends_on": [], "user_facing": False},
            "ledger-db": {"depends_on": [], "user_facing": False},
            "ledger-cache": {"depends_on": [], "user_facing": False},
        }
    }


class Tools(AgentTools):
    def __init__(
        self,
        project: str,
        runtime: Runtime,
        prometheus_url: str,
        loki_url: str,
        log: InjectionLog,
    ) -> None:
        self.project = project
        self.runtime = runtime
        self.prom = PrometheusClient(prometheus_url)
        self.loki = LokiClient(loki_url)
        self.log = log

    async def _resolve_in_project(self, container_id: str) -> None:
        containers = await _docker_call(self.runtime.list_containers(self.project))
        if not any(c.id == container_id for c in containers):
            raise BlastRadiusError(self.project)

    async def query_metrics(self, promql: str, start: int, end: int, step: str) -> dict:
        # PromQL rate divisions yield NaN on empty steps (0/0); drop them so
        # one gap doesn't turn the whole summary into NaN.
        raw = await _obs_call(self.prom.query_range(promql, start, end, step))
        values = [v for v in raw if math.isfinite(v)]
        count = len(values)
        return {
            "samples": count,
            "max": max(values) if count else None,
            "min": min(values) if count else None,
            "mean": (sum(values) / count) if count else None,
        }

    async def query_logs(self, logql: str, start: int, end: int, limit: int) -> dict:
        start_ns = start * 1_000_000_000
        end_ns = end * 1_000_000_000
        lines = await _obs_call(self.loki.query_range(logql, start_ns, end_ns, limit))
        return {"count": len(lines), "sample": lines[:8]}

    async def list_containers(self, project: str) -> dict:
        if project != self.project:
            raise BlastRadiusError(self.project)
        containers = await _docker_call(self.runtime.list_containers(self.project))
        out = []
        for c in containers:
            d = await _docker_call(self.runtime.inspect(c.id))
            out.append(
                {
                    "id": c.id,
                    "name": c.name,
                    "state": d.state,
                    "restart_count": d.restart_count,
                    "exit_code": d.exit_code,
                }
            )
        return {"containers": out}

    async def container_stats(self, container_id: str) -> dict:
        await self._resolve_in_project(container_id)
        s = await _docker_call(self.runtime.container_stats(container_id))
        details = await _docker_call(self.runtime.inspect(container_id))
        return {
            "cpu_percent": s.cpu_percent,
            "memory_bytes": s.memory_bytes,
            "memory_limit_bytes": details.memory_limit_bytes,
            "throttled_periods": s.throttled_periods,
        }

    async def what_changed(self, window_start: int, window_end: int) -> dict:
        events = self.log.since(self.project, window_start, window_end)
        return {
            "changes": [
                {"at": e.at_unix, "target_service": e.target_service, "source": "blastwave injection log"}
                for e in events
            ]
        }

    async def describe_topology(self) -> dict:
        return topology()
