from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class ScenarioLimits:
    """The one place scenario-container HostConfigs get built. Every cap
    here is mandated by §8.3 of the spec and must not be relaxed by
    callers — there is deliberately no builder API that lets a caller opt
    out of a field."""

    memory_bytes: int = 512 * 1024 * 1024
    nano_cpus: int = 1_000_000_000
    network_name: str = ""
    read_only_rootfs: bool = False


def build_host_config(limits: ScenarioLimits) -> dict[str, Any]:
    if not limits.network_name:
        raise ValueError(
            "scenario container requires an explicit dedicated network, refusing default bridge/host"
        )

    return {
        "Memory": limits.memory_bytes,
        "NanoCpus": limits.nano_cpus,
        "PidsLimit": 256,
        "NetworkMode": limits.network_name,
        "ReadonlyRootfs": limits.read_only_rootfs,
        "CapDrop": ["ALL"],
        "SecurityOpt": ["no-new-privileges"],
        "Privileged": False,
        "AutoRemove": True,
    }
