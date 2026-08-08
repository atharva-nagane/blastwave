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


class DependencyFault(FaultInjector):
    """§9.2 fault 5 — stops a dependency container (rate-svc or
    ledger-cache) gracefully, simulating a dependency outage rather than a
    crash. clear starts it back up."""

    def __init__(self, runtime: Runtime) -> None:
        self.runtime = runtime

    async def inject(self, ctx: DrillContext) -> FaultHandle:
        await assert_in_project(self.runtime, ctx)
        await call(self.runtime.stop_container(ctx.target_container_id))
        return FaultHandle(kind="dependency_fault", data={})

    async def clear(self, handle: FaultHandle, ctx: DrillContext) -> None:
        await assert_in_project(self.runtime, ctx)
        await call(self.runtime.start_container(ctx.target_container_id))

    def describe(self) -> FaultDescription:
        return describe_kind("dependency_fault")
