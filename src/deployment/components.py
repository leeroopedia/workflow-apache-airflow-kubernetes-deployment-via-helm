"""
Component deployment and scaling configuration.

Manages Kubernetes resource configuration for all Airflow components:
scheduler, webserver, API server, workers, triggerer, dag-processor,
and supporting infrastructure (Redis, PgBouncer, StatsD).
"""

import logging
from dataclasses import dataclass, field
from typing import Any, Optional

logger = logging.getLogger(__name__)


@dataclass
class ResourceRequirements:
    """Kubernetes resource requests and limits.

    Attributes:
        cpu_request: CPU request (e.g., '250m', '1').
        memory_request: Memory request (e.g., '512Mi', '2Gi').
        cpu_limit: CPU limit.
        memory_limit: Memory limit.
    """

    cpu_request: str = "250m"
    memory_request: str = "512Mi"
    cpu_limit: str = "500m"
    memory_limit: str = "1Gi"

    def to_values_dict(self) -> dict[str, Any]:
        """Convert to Kubernetes resource specification format."""
        return {
            "requests": {
                "cpu": self.cpu_request,
                "memory": self.memory_request,
            },
            "limits": {
                "cpu": self.cpu_limit,
                "memory": self.memory_limit,
            },
        }


@dataclass
class HPAConfig:
    """Horizontal Pod Autoscaler configuration.

    Attributes:
        enabled: Whether to enable HPA.
        min_replicas: Minimum number of replicas.
        max_replicas: Maximum number of replicas.
        target_cpu_utilization: Target CPU utilization percentage.
    """

    enabled: bool = False
    min_replicas: int = 1
    max_replicas: int = 5
    target_cpu_utilization: int = 80


@dataclass
class ComponentConfig:
    """Configuration for a single Airflow component.

    Attributes:
        replicas: Number of replicas.
        resources: Kubernetes resource requirements.
        hpa: Horizontal pod autoscaler config.
        pdb_enabled: Whether to enable PodDisruptionBudget.
        pdb_min_available: Minimum available pods in PDB.
    """

    replicas: int = 1
    resources: ResourceRequirements = field(default_factory=ResourceRequirements)
    hpa: Optional[HPAConfig] = None
    pdb_enabled: bool = False
    pdb_min_available: int = 1


# Pre-configured component profiles for different deployment sizes
DEPLOYMENT_PROFILES = {
    "small": {
        "description": "Single-node deployment for development/testing.",
        "scheduler": ComponentConfig(
            replicas=1,
            resources=ResourceRequirements("250m", "512Mi", "500m", "1Gi"),
        ),
        "webserver": ComponentConfig(
            replicas=1,
            resources=ResourceRequirements("250m", "512Mi", "500m", "1Gi"),
        ),
        "workers": ComponentConfig(
            replicas=1,
            resources=ResourceRequirements("500m", "1Gi", "1", "2Gi"),
        ),
        "triggerer": ComponentConfig(
            replicas=1,
            resources=ResourceRequirements("100m", "256Mi", "250m", "512Mi"),
        ),
    },
    "medium": {
        "description": "Multi-replica deployment for staging/small production.",
        "scheduler": ComponentConfig(
            replicas=2,
            resources=ResourceRequirements("500m", "1Gi", "1", "2Gi"),
            pdb_enabled=True,
        ),
        "webserver": ComponentConfig(
            replicas=2,
            resources=ResourceRequirements("500m", "1Gi", "1", "2Gi"),
            pdb_enabled=True,
        ),
        "workers": ComponentConfig(
            replicas=3,
            resources=ResourceRequirements("1", "2Gi", "2", "4Gi"),
            hpa=HPAConfig(enabled=True, min_replicas=2, max_replicas=8),
        ),
        "triggerer": ComponentConfig(
            replicas=2,
            resources=ResourceRequirements("250m", "512Mi", "500m", "1Gi"),
        ),
    },
    "large": {
        "description": "High-availability production deployment.",
        "scheduler": ComponentConfig(
            replicas=3,
            resources=ResourceRequirements("1", "2Gi", "2", "4Gi"),
            pdb_enabled=True,
            pdb_min_available=2,
        ),
        "webserver": ComponentConfig(
            replicas=3,
            resources=ResourceRequirements("1", "2Gi", "2", "4Gi"),
            pdb_enabled=True,
            pdb_min_available=2,
        ),
        "workers": ComponentConfig(
            replicas=5,
            resources=ResourceRequirements("2", "4Gi", "4", "8Gi"),
            hpa=HPAConfig(enabled=True, min_replicas=3, max_replicas=20),
        ),
        "triggerer": ComponentConfig(
            replicas=3,
            resources=ResourceRequirements("500m", "1Gi", "1", "2Gi"),
            pdb_enabled=True,
        ),
    },
}


def generate_component_values(
    component_name: str,
    config: ComponentConfig,
) -> dict[str, Any]:
    """Generate Helm values for a single component.

    Args:
        component_name: Name of the component (scheduler, webserver, etc.).
        config: Component configuration.

    Returns:
        Dictionary of Helm values for the component.
    """
    values: dict[str, Any] = {
        "replicas": config.replicas,
        "resources": config.resources.to_values_dict(),
    }

    if config.pdb_enabled:
        values["podDisruptionBudget"] = {
            "enabled": True,
            "minAvailable": config.pdb_min_available,
        }

    if config.hpa and config.hpa.enabled:
        values["hpa"] = {
            "enabled": True,
            "minReplicaCount": config.hpa.min_replicas,
            "maxReplicaCount": config.hpa.max_replicas,
            "metrics": [
                {
                    "type": "Resource",
                    "resource": {
                        "name": "cpu",
                        "target": {
                            "type": "Utilization",
                            "averageUtilization": config.hpa.target_cpu_utilization,
                        },
                    },
                }
            ],
        }

    return {component_name: values}


def generate_deployment_values(
    profile: str = "small",
    executor: str = "CeleryExecutor",
) -> dict[str, Any]:
    """Generate complete deployment values for all components.

    Args:
        profile: Deployment profile name ('small', 'medium', 'large').
        executor: Executor type to configure for.

    Returns:
        Dictionary of Helm values for all components.

    Raises:
        ValueError: If the profile name is not recognized.
    """
    if profile not in DEPLOYMENT_PROFILES:
        raise ValueError(
            f"Unknown profile '{profile}'. "
            f"Available: {', '.join(DEPLOYMENT_PROFILES.keys())}"
        )

    profile_config = DEPLOYMENT_PROFILES[profile]
    values: dict[str, Any] = {}

    # Core components (always deployed)
    for component in ("scheduler", "webserver", "triggerer"):
        if component in profile_config:
            component_values = generate_component_values(
                component, profile_config[component]
            )
            values.update(component_values)

    # Workers (only for Celery-based executors)
    if executor in ("CeleryExecutor", "CeleryKubernetesExecutor"):
        if "workers" in profile_config:
            values.update(
                generate_component_values("workers", profile_config["workers"])
            )
    else:
        values["workers"] = {"replicas": 0}

    return values


def estimate_resource_totals(
    profile: str = "small",
    executor: str = "CeleryExecutor",
) -> dict[str, str]:
    """Estimate total cluster resources needed for a deployment profile.

    Args:
        profile: Deployment profile name.
        executor: Executor type.

    Returns:
        Dictionary with estimated CPU and memory totals.
    """
    if profile not in DEPLOYMENT_PROFILES:
        return {"error": f"Unknown profile: {profile}"}

    profile_config = DEPLOYMENT_PROFILES[profile]
    total_cpu_millicores = 0
    total_memory_mi = 0

    components = ["scheduler", "webserver", "triggerer"]
    if executor in ("CeleryExecutor", "CeleryKubernetesExecutor"):
        components.append("workers")

    for component in components:
        if component not in profile_config:
            continue
        cfg = profile_config[component]
        replicas = cfg.replicas

        # Parse CPU request
        cpu = cfg.resources.cpu_request
        if cpu.endswith("m"):
            cpu_m = int(cpu[:-1])
        else:
            cpu_m = int(float(cpu) * 1000)

        # Parse memory request
        mem = cfg.resources.memory_request
        if mem.endswith("Gi"):
            mem_mi = int(float(mem[:-2]) * 1024)
        elif mem.endswith("Mi"):
            mem_mi = int(mem[:-2])
        else:
            mem_mi = 0

        total_cpu_millicores += cpu_m * replicas
        total_memory_mi += mem_mi * replicas

    return {
        "profile": profile,
        "executor": executor,
        "total_cpu_request": f"{total_cpu_millicores}m",
        "total_memory_request": f"{total_memory_mi}Mi",
        "total_cpu_cores": f"{total_cpu_millicores / 1000:.1f}",
        "total_memory_gi": f"{total_memory_mi / 1024:.1f}Gi",
    }
