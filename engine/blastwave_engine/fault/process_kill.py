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


class ProcessKill(FaultInjector):
    """§9.2 fault 4 — SIGKILLs the target container. clear restarts it so a
    live-mode target (the shared `ledger` project) isn't left down."""

    def __init__(self, runtime: Runtime) -> None:
        self.runtime = runtime

    async def inject(self, ctx: DrillContext) -> FaultHandle:
        await assert_in_project(self.runtime, ctx)
        await call(self.runtime.kill_container(ctx.target_container_id))
        return FaultHandle(kind="process_kill", data={})

    async def clear(self, handle: FaultHandle, ctx: DrillContext) -> None:
        await assert_in_project(self.runtime, ctx)
        await call(self.runtime.start_container(ctx.target_container_id))

    def describe(self) -> FaultDescription:
        return describe_kind("process_kill")
