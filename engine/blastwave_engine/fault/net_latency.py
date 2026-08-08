from blastwave_engine.docker import Runtime, SidecarSpec
from blastwave_engine.fault import (
    DrillContext,
    FaultDescription,
    FaultHandle,
    FaultInjector,
    assert_in_project,
    call,
    describe_kind,
)

NETEM_IMAGE = "nicolaka/netshoot:latest"
NETEM_INTERFACE = "eth0"


class NetLatency(FaultInjector):
    """§9.2 fault 1 — adds latency inside the target's network namespace via
    a NET_ADMIN-scoped ephemeral sidecar (§8.4). The application container
    itself never receives elevated capability."""

    def __init__(self, runtime: Runtime, delay_ms: int, jitter_ms: int) -> None:
        self.runtime = runtime
        self.delay_ms = delay_ms
        self.jitter_ms = jitter_ms

    async def inject(self, ctx: DrillContext) -> FaultHandle:
        await assert_in_project(self.runtime, ctx)

        await call(
            self.runtime.run_sidecar(
                SidecarSpec(
                    image=NETEM_IMAGE,
                    cmd=[
                        "tc",
                        "qdisc",
                        "add",
                        "dev",
                        NETEM_INTERFACE,
                        "root",
                        "netem",
                        "delay",
                        f"{self.delay_ms}ms",
                        f"{self.jitter_ms}ms",
                    ],
                    network_mode=f"container:{ctx.target_container_id}",
                    cap_add=["NET_ADMIN"],
                )
            )
        )

        return FaultHandle(kind="net_latency", data={"delay_ms": self.delay_ms, "jitter_ms": self.jitter_ms})

    async def clear(self, handle: FaultHandle, ctx: DrillContext) -> None:
        await assert_in_project(self.runtime, ctx)

        await call(
            self.runtime.run_sidecar(
                SidecarSpec(
                    image=NETEM_IMAGE,
                    cmd=["tc", "qdisc", "del", "dev", NETEM_INTERFACE, "root", "netem"],
                    network_mode=f"container:{ctx.target_container_id}",
                    cap_add=["NET_ADMIN"],
                )
            )
        )

    def describe(self) -> FaultDescription:
        return describe_kind("net_latency")
