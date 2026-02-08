"""
Helm chart values configuration and validation.

Manages the creation, merging, and validation of Helm values files
for the Apache Airflow Helm chart deployment.
"""

import copy
import json
import logging
from pathlib import Path
from typing import Any, Optional

import yaml

logger = logging.getLogger(__name__)

# Supported executor types in the Airflow Helm chart
VALID_EXECUTORS = frozenset({
    "LocalExecutor",
    "CeleryExecutor",
    "KubernetesExecutor",
    "CeleryKubernetesExecutor",
})

# Components enabled per executor type
EXECUTOR_COMPONENTS = {
    "LocalExecutor": {
        "redis": False,
        "workers": False,
        "flower": False,
    },
    "CeleryExecutor": {
        "redis": True,
        "workers": True,
        "flower": True,
    },
    "KubernetesExecutor": {
        "redis": False,
        "workers": False,
        "flower": False,
    },
    "CeleryKubernetesExecutor": {
        "redis": True,
        "workers": True,
        "flower": True,
    },
}


def load_values(path: Path) -> dict[str, Any]:
    """Load a Helm values YAML file.

    Args:
        path: Path to the values YAML file.

    Returns:
        Dictionary of values.

    Raises:
        FileNotFoundError: If the file does not exist.
        yaml.YAMLError: If the file contains invalid YAML.
    """
    if not path.exists():
        raise FileNotFoundError(f"Values file not found: {path}")

    with open(path) as f:
        values = yaml.safe_load(f)

    if values is None:
        return {}

    logger.info("Loaded values from %s", path)
    return values


def merge_values(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Deep-merge two values dictionaries (override wins on conflicts).

    Recursively merges nested dictionaries. For non-dict values, the
    override value replaces the base value entirely.

    Args:
        base: Base values dictionary.
        override: Override values dictionary (takes precedence).

    Returns:
        Merged dictionary.

    Example:
        >>> base = {"a": {"b": 1, "c": 2}, "d": 3}
        >>> override = {"a": {"b": 10}, "e": 5}
        >>> merge_values(base, override)
        {'a': {'b': 10, 'c': 2}, 'd': 3, 'e': 5}
    """
    result = copy.deepcopy(base)

    for key, value in override.items():
        if (
            key in result
            and isinstance(result[key], dict)
            and isinstance(value, dict)
        ):
            result[key] = merge_values(result[key], value)
        else:
            result[key] = copy.deepcopy(value)

    return result


def save_values(values: dict[str, Any], path: Path) -> None:
    """Save values to a YAML file.

    Args:
        values: Values dictionary to save.
        path: Output path for the YAML file.
    """
    path.parent.mkdir(parents=True, exist_ok=True)

    with open(path, "w") as f:
        yaml.dump(values, f, default_flow_style=False, sort_keys=False)

    logger.info("Values saved to %s", path)


def validate_values(values: dict[str, Any]) -> list[str]:
    """Validate Helm values for common configuration issues.

    Checks for executor consistency, required fields, and potential
    misconfigurations that would cause deployment failures.

    Args:
        values: Helm values dictionary to validate.

    Returns:
        List of issue descriptions. Empty list means valid.
    """
    issues: list[str] = []

    # Check executor type
    executor = values.get("executor", "CeleryExecutor")
    if executor not in VALID_EXECUTORS:
        issues.append(
            f"Invalid executor '{executor}'. "
            f"Must be one of: {', '.join(sorted(VALID_EXECUTORS))}"
        )

    # Check executor-component consistency
    if executor in EXECUTOR_COMPONENTS:
        expected = EXECUTOR_COMPONENTS[executor]

        redis_config = values.get("redis", {})
        if redis_config.get("enabled") and not expected["redis"]:
            issues.append(
                f"Redis is enabled but {executor} does not require it. "
                "Consider disabling Redis to save resources."
            )

        if not redis_config.get("enabled", True) and expected["redis"]:
            issues.append(
                f"Redis is disabled but {executor} requires it. "
                "Enable Redis or switch to an external broker."
            )

    # Check DAG distribution
    dags = values.get("dags", {})
    git_sync = dags.get("gitSync", {})
    persistence = dags.get("persistence", {})

    if git_sync.get("enabled") and persistence.get("enabled"):
        issues.append(
            "Both gitSync and persistence are enabled for DAGs. "
            "Choose one distribution method."
        )

    if git_sync.get("enabled") and not git_sync.get("repo"):
        issues.append("gitSync is enabled but no repository URL is configured.")

    # Check database configuration
    pg_enabled = values.get("postgresql", {}).get("enabled", True)
    metadata_secret = values.get("data", {}).get("metadataSecretName")
    metadata_conn = values.get("data", {}).get("metadataConnection", {})

    if not pg_enabled and not metadata_secret and not metadata_conn.get("host"):
        issues.append(
            "PostgreSQL subchart is disabled but no external database "
            "connection is configured. Set data.metadataSecretName or "
            "data.metadataConnection."
        )

    # Check Fernet key
    secret = values.get("secret", {})
    if not secret.get("fernetKey") and not secret.get("fernetKeySecretName"):
        issues.append(
            "No Fernet key configured. Set secret.fernetKey or use an "
            "existing secret via secret.fernetKeySecretName. "
            "Without this, connection passwords cannot be encrypted."
        )

    # Check webserver secret
    webserver = values.get("webserver", {})
    if not secret.get("webserverSecretKey") and not secret.get(
        "webserverSecretKeySecretName"
    ):
        issues.append(
            "No webserver secret key configured. This is required "
            "for session security."
        )

    return issues


def validate_values_against_schema(
    values: dict[str, Any],
    schema_path: Path,
) -> list[str]:
    """Validate values against the official JSON Schema.

    Uses the values.schema.json from the Helm chart for comprehensive
    validation of all configuration parameters.

    Args:
        values: Values dictionary to validate.
        schema_path: Path to the values.schema.json file.

    Returns:
        List of validation error messages.
    """
    try:
        import jsonschema
    except ImportError:
        logger.warning("jsonschema not installed; skipping schema validation")
        return ["jsonschema package is required for schema validation"]

    if not schema_path.exists():
        return [f"Schema file not found: {schema_path}"]

    with open(schema_path) as f:
        schema = json.load(f)

    validator = jsonschema.Draft7Validator(schema)
    errors = []

    for error in validator.iter_errors(values):
        path = ".".join(str(p) for p in error.absolute_path)
        location = f" at '{path}'" if path else ""
        errors.append(f"Schema validation error{location}: {error.message}")

    return errors


def get_executor_info(executor: str) -> dict[str, Any]:
    """Get information about an executor type and its requirements.

    Args:
        executor: Executor name (e.g., 'CeleryExecutor').

    Returns:
        Dictionary with executor details including required components,
        description, and recommended use cases.
    """
    info = {
        "LocalExecutor": {
            "description": "Runs tasks in parallel using local processes.",
            "use_case": "Small to medium deployments with moderate parallelism.",
            "requires_redis": False,
            "requires_workers": False,
            "supports_scaling": False,
            "components": EXECUTOR_COMPONENTS["LocalExecutor"],
        },
        "CeleryExecutor": {
            "description": "Distributed task execution via Celery workers.",
            "use_case": "Production deployments needing horizontal scaling.",
            "requires_redis": True,
            "requires_workers": True,
            "supports_scaling": True,
            "components": EXECUTOR_COMPONENTS["CeleryExecutor"],
        },
        "KubernetesExecutor": {
            "description": "Launches each task in a dedicated Kubernetes pod.",
            "use_case": "Maximum isolation, dynamic scaling, heterogeneous tasks.",
            "requires_redis": False,
            "requires_workers": False,
            "supports_scaling": True,
            "components": EXECUTOR_COMPONENTS["KubernetesExecutor"],
        },
        "CeleryKubernetesExecutor": {
            "description": "Hybrid: Celery for regular tasks, Kubernetes for isolated tasks.",
            "use_case": "Mixed workloads needing both throughput and isolation.",
            "requires_redis": True,
            "requires_workers": True,
            "supports_scaling": True,
            "components": EXECUTOR_COMPONENTS["CeleryKubernetesExecutor"],
        },
    }

    return info.get(executor, {"description": "Unknown executor", "components": {}})
