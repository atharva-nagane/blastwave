from blastwave_engine.docker.compose import Compose, ComposeError, list_drill_projects
from blastwave_engine.docker.hostconfig import ScenarioLimits, build_host_config
from blastwave_engine.docker.runtime import (
    BlastRadiusError,
    ContainerDetails,
    ContainerInfo,
    ContainerStats,
    DaemonError,
    DockerError,
    DockerRuntime,
    NotFoundError,
    Runtime,
    SidecarSpec,
)

__all__ = [
    "Compose",
    "ComposeError",
    "list_drill_projects",
    "ScenarioLimits",
    "build_host_config",
    "BlastRadiusError",
    "ContainerDetails",
    "ContainerInfo",
    "ContainerStats",
    "DaemonError",
    "DockerError",
    "DockerRuntime",
    "NotFoundError",
    "Runtime",
    "SidecarSpec",
    "assert_in_project",
]


def assert_in_project(container_project_label: str, active_project: str) -> None:
    """§8.5: the fault engine must refuse any target outside the active
    drill project. This is the single check both the fault engine and the
    sandbox orchestrator call before touching a container."""
    if container_project_label != active_project:
        raise BlastRadiusError(container_project_label, active_project)
