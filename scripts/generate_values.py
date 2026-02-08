#!/usr/bin/env python3
"""
Generate Helm values for Airflow Kubernetes deployment.

Interactively or programmatically generates a complete values.yaml
file based on deployment profile, executor type, and configuration choices.

Usage:
    python scripts/generate_values.py --profile medium --executor CeleryExecutor --output my-values.yaml
    python scripts/generate_values.py --profile small --executor LocalExecutor
    python scripts/generate_values.py --help
"""

import argparse
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.dags.distribution import (
    DagDistributionConfig,
    DagStrategy,
    GitSyncConfig,
    generate_dag_values,
)
from src.database.config import (
    BackendConfig,
    generate_backend_values,
    generate_fernet_key,
    generate_webserver_secret,
)
from src.deployment.components import (
    DEPLOYMENT_PROFILES,
    estimate_resource_totals,
    generate_deployment_values,
)
from src.hardening.security import (
    HardeningConfig,
    SecretConfig,
    generate_hardening_values,
)
from src.helm.values_manager import merge_values, save_values, validate_values
from src.monitoring.observability import MonitoringConfig, generate_monitoring_values

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--profile",
        choices=list(DEPLOYMENT_PROFILES.keys()),
        default="small",
        help="Deployment size profile (default: small).",
    )
    parser.add_argument(
        "--executor",
        choices=[
            "LocalExecutor",
            "CeleryExecutor",
            "KubernetesExecutor",
            "CeleryKubernetesExecutor",
        ],
        default="CeleryExecutor",
        help="Airflow executor type (default: CeleryExecutor).",
    )
    parser.add_argument(
        "--dag-strategy",
        choices=["git_sync", "persistent_volume", "embedded_image"],
        default="git_sync",
        help="DAG distribution strategy (default: git_sync).",
    )
    parser.add_argument(
        "--dag-repo",
        default="",
        help="Git repository URL for DAGs (when using git_sync).",
    )
    parser.add_argument(
        "--enable-monitoring",
        action="store_true",
        default=True,
        help="Enable StatsD monitoring (default: True).",
    )
    parser.add_argument(
        "--enable-network-policies",
        action="store_true",
        default=False,
        help="Enable Kubernetes NetworkPolicies.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Output path for generated values file. Prints to stdout if not set.",
    )
    args = parser.parse_args()

    logger.info(
        "Generating values: profile=%s, executor=%s, dags=%s",
        args.profile,
        args.executor,
        args.dag_strategy,
    )

    # Generate secrets
    fernet_key = generate_fernet_key()
    webserver_secret = generate_webserver_secret()

    # Base values
    base_values = {
        "executor": args.executor,
        "defaultAirflowRepository": "apache/airflow",
        "defaultAirflowTag": "3.1.7",
        "airflowVersion": "3.1.7",
    }

    # Component deployment values
    component_values = generate_deployment_values(
        profile=args.profile,
        executor=args.executor,
    )

    # Database/backend values
    backend_config = BackendConfig(
        use_subchart_postgres=True,
        use_subchart_redis=args.executor
        in ("CeleryExecutor", "CeleryKubernetesExecutor"),
    )
    backend_values = generate_backend_values(backend_config, args.executor)

    # DAG distribution values
    dag_config = DagDistributionConfig(
        strategy=DagStrategy(args.dag_strategy),
        git_sync=GitSyncConfig(repo=args.dag_repo) if args.dag_repo else GitSyncConfig(),
    )
    dag_values = generate_dag_values(dag_config)

    # Monitoring values
    monitoring_config = MonitoringConfig(
        statsd=monitoring_config_statsd(args.enable_monitoring),
    )
    monitoring_values = generate_monitoring_values(monitoring_config)

    # Hardening values
    hardening_config = HardeningConfig(
        secrets=SecretConfig(
            fernet_key=fernet_key,
            webserver_secret_key=webserver_secret,
        ),
        network_policies=__import__(
            "src.hardening.security", fromlist=["NetworkPolicyConfig"]
        ).NetworkPolicyConfig(enabled=args.enable_network_policies),
    )
    hardening_values = generate_hardening_values(hardening_config)

    # Merge all values
    final_values = base_values
    for layer in [
        component_values,
        backend_values,
        dag_values,
        monitoring_values,
        hardening_values,
    ]:
        final_values = merge_values(final_values, layer)

    # Validate
    issues = validate_values(final_values)
    if issues:
        for issue in issues:
            logger.warning("  - %s", issue)

    # Resource estimates
    estimates = estimate_resource_totals(args.profile, args.executor)
    logger.info(
        "Estimated resources: %s CPU, %s memory",
        estimates.get("total_cpu_cores", "?"),
        estimates.get("total_memory_gi", "?"),
    )

    # Output
    if args.output:
        save_values(final_values, args.output)
        logger.info("Values written to: %s", args.output)
    else:
        import yaml

        print(yaml.dump(final_values, default_flow_style=False, sort_keys=False))

    return 0


def monitoring_config_statsd(enabled: bool):
    """Create StatsD config helper."""
    from src.monitoring.observability import StatsdConfig

    return StatsdConfig(enabled=enabled)


if __name__ == "__main__":
    sys.exit(main())
