import pytest

from blastwave_engine.docker import BlastRadiusError, assert_in_project
from blastwave_engine.docker.hostconfig import ScenarioLimits, build_host_config


def test_rejects_target_outside_project():
    with pytest.raises(BlastRadiusError):
        assert_in_project("ledger", "drill-abc123")


def test_allows_target_inside_project():
    assert_in_project("drill-abc123", "drill-abc123")


def test_never_allows_host_networking():
    limits = ScenarioLimits(network_name="drill-abc123")
    hc = build_host_config(limits)
    assert hc["NetworkMode"] != "host"
    assert hc["Privileged"] is False
    assert hc["CapDrop"] == ["ALL"]
    assert hc["PidsLimit"] == 256


def test_refuses_empty_network_name():
    with pytest.raises(ValueError):
        build_host_config(ScenarioLimits())
