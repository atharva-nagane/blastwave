import pytest

from blastwave_engine.docker import ContainerInfo
from blastwave_engine.fault import (
    DrillContext,
    TargetNotFoundError,
    assert_in_project,
    build_injector,
    describe_kind,
    resolve_target,
)
from blastwave_engine.fault.dependency_fault import DependencyFault
from blastwave_engine.fault.net_latency import NetLatency
from blastwave_engine.fault.net_loss import NetLoss
from blastwave_engine.fault.process_kill import ProcessKill
from blastwave_engine.fault.resource_pressure import ResourcePressure

ALL_KINDS = [
    "net_latency",
    "net_loss",
    "cpu_pressure",
    "mem_pressure",
    "process_kill",
    "dependency_fault",
]


class StubRuntime:
    def __init__(self, containers: list[ContainerInfo]) -> None:
        self.containers = containers

    async def list_containers(self, project: str) -> list[ContainerInfo]:
        return self.containers


@pytest.mark.parametrize("kind", ALL_KINDS)
def test_describe_kind_known(kind: str):
    d = describe_kind(kind)
    assert d is not None
    assert d.kind == kind
    assert d.target_mitigation_seconds > 0
    assert len(d.key_evidence) >= 1


def test_describe_kind_unknown_returns_none():
    assert describe_kind("nonexistent") is None


@pytest.mark.parametrize(
    "kind,expected_type",
    [
        ("net_latency", NetLatency),
        ("net_loss", NetLoss),
        ("cpu_pressure", ResourcePressure),
        ("mem_pressure", ResourcePressure),
        ("process_kill", ProcessKill),
        ("dependency_fault", DependencyFault),
    ],
)
def test_build_injector_known_kinds(kind, expected_type):
    injector = build_injector(kind, {}, runtime=None)
    assert isinstance(injector, expected_type)
    assert injector.describe().kind == kind


def test_build_injector_unknown_kind_returns_none():
    assert build_injector("nonexistent", {}, runtime=None) is None


def test_build_injector_applies_defaults_and_overrides():
    injector = build_injector("net_latency", {"delay_ms": 999}, runtime=None)
    assert injector.delay_ms == 999
    assert injector.jitter_ms == 20  # default, not overridden


@pytest.mark.asyncio
async def test_resolve_target_finds_matching_container():
    runtime = StubRuntime([ContainerInfo(id="abc123", name="ledger-rate-svc-1", state="running")])
    ctx = await resolve_target(runtime, "ledger", "rate-svc")
    assert ctx == DrillContext(project="ledger", target_service="rate-svc", target_container_id="abc123")


@pytest.mark.asyncio
async def test_resolve_target_raises_when_missing():
    runtime = StubRuntime([])
    with pytest.raises(TargetNotFoundError):
        await resolve_target(runtime, "ledger", "rate-svc")


@pytest.mark.asyncio
async def test_assert_in_project_passes_when_present():
    runtime = StubRuntime([ContainerInfo(id="abc123", name="x", state="running")])
    ctx = DrillContext(project="ledger", target_service="rate-svc", target_container_id="abc123")
    await assert_in_project(runtime, ctx)


@pytest.mark.asyncio
async def test_assert_in_project_raises_when_absent():
    from blastwave_engine.fault import BlastRadiusError

    runtime = StubRuntime([])
    ctx = DrillContext(project="ledger", target_service="rate-svc", target_container_id="abc123")
    with pytest.raises(BlastRadiusError):
        await assert_in_project(runtime, ctx)
