"""Tests for deployment component configuration."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.deployment.components import (
    ComponentConfig,
    ResourceRequirements,
    estimate_resource_totals,
    generate_component_values,
    generate_deployment_values,
)


def test_resource_requirements_to_values():
    res = ResourceRequirements("500m", "1Gi", "1", "2Gi")
    values = res.to_values_dict()
    assert values["requests"]["cpu"] == "500m"
    assert values["requests"]["memory"] == "1Gi"
    assert values["limits"]["cpu"] == "1"
    assert values["limits"]["memory"] == "2Gi"


def test_generate_component_values():
    config = ComponentConfig(
        replicas=3,
        resources=ResourceRequirements("1", "2Gi", "2", "4Gi"),
        pdb_enabled=True,
        pdb_min_available=2,
    )
    values = generate_component_values("scheduler", config)
    assert values["scheduler"]["replicas"] == 3
    assert values["scheduler"]["podDisruptionBudget"]["enabled"] is True
    assert values["scheduler"]["podDisruptionBudget"]["minAvailable"] == 2


def test_generate_deployment_small():
    values = generate_deployment_values("small", "CeleryExecutor")
    assert "scheduler" in values
    assert "webserver" in values
    assert "workers" in values
    assert values["scheduler"]["replicas"] == 1


def test_generate_deployment_local_executor():
    values = generate_deployment_values("small", "LocalExecutor")
    assert values["workers"]["replicas"] == 0


def test_generate_deployment_invalid_profile():
    try:
        generate_deployment_values("nonexistent", "LocalExecutor")
        assert False, "Should have raised ValueError"
    except ValueError:
        pass


def test_estimate_resources():
    estimates = estimate_resource_totals("small", "CeleryExecutor")
    assert "total_cpu_cores" in estimates
    assert "total_memory_gi" in estimates
    assert float(estimates["total_cpu_cores"]) > 0


if __name__ == "__main__":
    test_resource_requirements_to_values()
    test_generate_component_values()
    test_generate_deployment_small()
    test_generate_deployment_local_executor()
    test_generate_deployment_invalid_profile()
    test_estimate_resources()
    print("All tests passed.")
