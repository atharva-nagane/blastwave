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


class NetLoss(FaultInjector):
    """§9.2 fault 2 — packet loss via the same NET_ADMIN sidecar pattern as
    NetLatency."""

    def __init__(self, runtime: Runtime, loss_pct: int) -> None:
        self.runtime = runtime
        self.loss_pct = loss_pct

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
                        "loss",
                        f"{self.loss_pct}%",
                    ],
                    network_mode=f"container:{ctx.target_container_id}",
                    cap_add=["NET_ADMIN"],
                )
            )
        )

        return FaultHandle(kind="net_loss", data={"loss_pct": self.loss_pct})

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
        return describe_kind("net_loss")
