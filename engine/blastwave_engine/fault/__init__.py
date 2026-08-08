from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Awaitable, Optional, TypeVar

from pydantic import BaseModel

from blastwave_engine.docker import DockerError, Runtime

T = TypeVar("T")


async def call(coro: Awaitable[T]) -> T:
    """Runs a Runtime call and converts any DockerError into a FaultError,
    so callers only ever need to catch FaultError."""
    try:
        return await coro
    except DockerError as exc:
        raise FaultDockerError(exc) from exc


class FaultError(Exception):
    """Base class for all fault-engine errors."""


class FaultDockerError(FaultError):
    def __init__(self, cause: DockerError) -> None:
        super().__init__(str(cause))
        self.cause = cause


class TargetNotFoundError(FaultError):
    def __init__(self, service: str, project: str) -> None:
        super().__init__(f"target service '{service}' not found in project '{project}'")
        self.service = service
        self.project = project


class BlastRadiusError(FaultError):
    def __init__(self, container: str, project: str) -> None:
        super().__init__(
            f"blast-radius violation: resolved container {container} does not belong to project {project}"
        )
        self.container = container
        self.project = project


class FaultDescription(BaseModel):
    kind: str
    teaches: str
    true_root_cause: str
    key_evidence: list[str]
    target_mitigation_seconds: int


@dataclass
class DrillContext:
    """Resolved target for a single fault run. inject/clear implementations
    must not act on any container outside `project` (§8.5) — resolve_target
    enforces this at resolution time and each injector re-checks at use
    time."""

    project: str
    target_service: str
    target_container_id: str


class FaultHandle(BaseModel):
    kind: str
    data: dict[str, Any] = {}


class FaultInjector(ABC):
    @abstractmethod
    async def inject(self, ctx: DrillContext) -> FaultHandle: ...

    @abstractmethod
    async def clear(self, handle: FaultHandle, ctx: DrillContext) -> None: ...

    @abstractmethod
    def describe(self) -> FaultDescription: ...


_DESCRIPTIONS: dict[str, FaultDescription] = {
    "net_latency": FaultDescription(
        kind="net_latency",
        teaches="latency propagation, downstream timeout diagnosis",
        true_root_cause="network latency injected on a downstream dependency",
        key_evidence=[
            "rate-svc call latency (histogram p99) rises",
            "ledger-api user-facing p99 rises in lockstep",
            "no error rate increase until client timeouts start",
        ],
        target_mitigation_seconds=300,
    ),
    "net_loss": FaultDescription(
        kind="net_loss",
        teaches="retries, tail latency, flaky-dependency diagnosis",
        true_root_cause="packet loss injected on a downstream dependency",
        key_evidence=[
            "elevated tail latency (p99 without p50 moving much)",
            "retry-related log lines / error kind spikes",
        ],
        target_mitigation_seconds=300,
    ),
    "cpu_pressure": FaultDescription(
        kind="cpu_pressure",
        teaches="saturation vs. latency distinction",
        true_root_cause="CPU throttling on a service container",
        key_evidence=[
            "cAdvisor container CPU throttled/usage metrics spike",
            "request latency rises without any downstream latency change",
        ],
        target_mitigation_seconds=240,
    ),
    "mem_pressure": FaultDescription(
        kind="mem_pressure",
        teaches="OOM reading, saturation vs. latency distinction",
        true_root_cause="memory limit reduced on a service container",
        key_evidence=[
            "cAdvisor container memory usage approaches the new limit",
            "OOM kill or restart events in container state",
        ],
        target_mitigation_seconds=240,
    ),
    "process_kill": FaultDescription(
        kind="process_kill",
        teaches="availability drops, restart storms, reading exit codes",
        true_root_cause="the container process was killed",
        key_evidence=[
            "container state transitions to exited with a non-zero exit code",
            "dependent service error rate spikes (connection refused)",
        ],
        target_mitigation_seconds=120,
    ),
    "dependency_fault": FaultDescription(
        kind="dependency_fault",
        teaches="change correlation, cache-stampede, dependency mapping",
        true_root_cause="a dependency the service relies on is unavailable",
        key_evidence=[
            "container state for the dependency shows exited/stopped",
            "caller logs show downstream_error/connection-refused error kinds",
        ],
        target_mitigation_seconds=180,
    ),
}


def describe_kind(kind: str) -> Optional[FaultDescription]:
    """Rubric metadata by fault kind, independent of a constructed injector.
    The drill compiler needs this without a Runtime; the injectors'
    describe() methods delegate here so there is one source of truth."""
    d = _DESCRIPTIONS.get(kind)
    return d.model_copy() if d else None


def build_injector(kind: str, params: dict[str, Any], runtime: Runtime) -> Optional[FaultInjector]:
    """Builds an injector from a drill's stored fault_params. Missing
    parameters fall back to the M2 verification defaults. Returns None for
    an unknown kind so callers can surface a clean error."""
    from blastwave_engine.fault.dependency_fault import DependencyFault
    from blastwave_engine.fault.net_latency import NetLatency
    from blastwave_engine.fault.net_loss import NetLoss
    from blastwave_engine.fault.process_kill import ProcessKill
    from blastwave_engine.fault.resource_pressure import ResourcePressure

    def u32p(key: str, default: int) -> int:
        v = params.get(key)
        return int(v) if isinstance(v, (int, float)) else default

    def i64p(key: str, default: int) -> int:
        v = params.get(key)
        return int(v) if isinstance(v, (int, float)) else default

    if kind == "net_latency":
        return NetLatency(runtime, u32p("delay_ms", 400), u32p("jitter_ms", 20))
    if kind == "net_loss":
        return NetLoss(runtime, u32p("loss_pct", 40))
    if kind == "cpu_pressure":
        return ResourcePressure.cpu(runtime, i64p("nano_cpus", 10_000_000))
    if kind == "mem_pressure":
        return ResourcePressure.memory(runtime, i64p("memory_bytes", 134_217_728))
    if kind == "process_kill":
        return ProcessKill(runtime)
    if kind == "dependency_fault":
        return DependencyFault(runtime)
    return None


async def resolve_target(runtime: Runtime, project: str, service: str) -> DrillContext:
    containers = await call(runtime.list_containers(project))
    container = next((c for c in containers if service in c.name), None)
    if container is None:
        raise TargetNotFoundError(service, project)

    return DrillContext(project=project, target_service=service, target_container_id=container.id)


async def assert_in_project(runtime: Runtime, ctx: DrillContext) -> None:
    """Hard re-check, not a convention (§8.5): every injector calls this
    immediately before acting, independent of how ctx was constructed."""
    containers = await call(runtime.list_containers(ctx.project))
    if not any(c.id == ctx.target_container_id for c in containers):
        raise BlastRadiusError(ctx.target_container_id, ctx.project)
