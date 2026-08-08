from enum import Enum, auto

from blastwave_engine.docker import Runtime
from blastwave_engine.fault import (
    DrillContext,
    FaultDescription,
    FaultHandle,
    FaultInjector,
    assert_in_project,
    call,
    describe_kind,
)


class PressureKind(Enum):
    CPU = auto()
    MEMORY = auto()


class ResourcePressure(FaultInjector):
    """§9.2 fault 3 — CPU or memory saturation via the Docker Engine API's
    container-update endpoint, applied live to a running container (no
    sidecar needed; this is a normal Docker Engine API call, not an
    elevated-capability operation)."""

    def __init__(self, runtime: Runtime, kind: PressureKind, nano_cpus: int = 0, memory_bytes: int = 0) -> None:
        self.runtime = runtime
        self.kind = kind
        self.nano_cpus = nano_cpus
        self.memory_bytes = memory_bytes

    @classmethod
    def cpu(cls, runtime: Runtime, nano_cpus: int) -> "ResourcePressure":
        return cls(runtime, PressureKind.CPU, nano_cpus=nano_cpus)

    @classmethod
    def memory(cls, runtime: Runtime, memory_bytes: int) -> "ResourcePressure":
        return cls(runtime, PressureKind.MEMORY, memory_bytes=memory_bytes)

    async def inject(self, ctx: DrillContext) -> FaultHandle:
        await assert_in_project(self.runtime, ctx)

        if self.kind is PressureKind.CPU:
            host_config = {"NanoCpus": self.nano_cpus}
        else:
            host_config = {"Memory": self.memory_bytes, "MemorySwap": -1}

        await call(self.runtime.update_container(ctx.target_container_id, host_config))

        kind = "cpu_pressure" if self.kind is PressureKind.CPU else "mem_pressure"
        return FaultHandle(kind=kind, data={"nano_cpus": self.nano_cpus, "memory_bytes": self.memory_bytes})

    async def clear(self, handle: FaultHandle, ctx: DrillContext) -> None:
        await assert_in_project(self.runtime, ctx)

        # 0 tells the Docker Engine API to remove the constraint. This assumes
        # the target had no pre-existing limit, true for every demo-stack
        # service; a drill sandbox with its own baseline limits would need to
        # restore that baseline instead of 0.
        if self.kind is PressureKind.CPU:
            host_config = {"NanoCpus": 0}
        else:
            host_config = {"Memory": 0, "MemorySwap": -1}

        await call(self.runtime.update_container(ctx.target_container_id, host_config))

    def describe(self) -> FaultDescription:
        kind = "cpu_pressure" if self.kind is PressureKind.CPU else "mem_pressure"
        return describe_kind(kind)
