#!/usr/bin/env python3
"""
Deploy Apache Airflow to Kubernetes via Helm.

Orchestrates the full deployment workflow: validates configuration,
generates merged values, and runs Helm install/upgrade.

Usage:
    python scripts/deploy.py --values config/templates/values-production.yaml
    python scripts/deploy.py --values my-values.yaml --release airflow --namespace airflow
    python scripts/deploy.py --dry-run --values my-values.yaml
    python scripts/deploy.py --help
"""

import argparse
import logging
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.helm.values_manager import load_values, merge_values, save_values, validate_values

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)

CHART_REPO_NAME = "apache-airflow"
CHART_REPO_URL = "https://airflow.apache.org"
CHART_NAME = "apache-airflow/airflow"
DEFAULT_CHART_VERSION = "1.19.0"


def add_helm_repo() -> bool:
    """Add the Apache Airflow Helm repository."""
    logger.info("Adding Helm repository: %s", CHART_REPO_URL)
    try:
        subprocess.run(
            ["helm", "repo", "add", CHART_REPO_NAME, CHART_REPO_URL],
            capture_output=True,
            text=True,
            check=True,
        )
        subprocess.run(
            ["helm", "repo", "update"],
            capture_output=True,
            text=True,
            check=True,
        )
        return True
    except subprocess.CalledProcessError as e:
        logger.error("Failed to add Helm repo: %s", e.stderr)
        return False
    except FileNotFoundError:
        logger.error("Helm is not installed or not in PATH.")
        return False


def create_namespace(namespace: str) -> bool:
    """Create Kubernetes namespace if it doesn't exist."""
    logger.info("Ensuring namespace exists: %s", namespace)
    try:
        subprocess.run(
            ["kubectl", "create", "namespace", namespace, "--dry-run=client", "-o", "yaml"],
            capture_output=True,
            text=True,
            check=True,
        )
        result = subprocess.run(
            ["kubectl", "get", "namespace", namespace],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            subprocess.run(
                ["kubectl", "create", "namespace", namespace],
                capture_output=True,
                text=True,
                check=True,
            )
            logger.info("Created namespace: %s", namespace)
        else:
            logger.info("Namespace already exists: %s", namespace)
        return True
    except subprocess.CalledProcessError as e:
        logger.error("Failed to create namespace: %s", e.stderr)
        return False
    except FileNotFoundError:
        logger.error("kubectl is not installed or not in PATH.")
        return False


def helm_deploy(
    release: str,
    namespace: str,
    values_file: Path,
    chart_version: str = DEFAULT_CHART_VERSION,
    dry_run: bool = False,
    upgrade: bool = True,
) -> bool:
    """Run Helm install or upgrade.

    Args:
        release: Helm release name.
        namespace: Kubernetes namespace.
        values_file: Path to the merged values file.
        chart_version: Helm chart version.
        dry_run: If True, perform a dry run without deploying.
        upgrade: If True, use upgrade --install (idempotent).

    Returns:
        True if deployment succeeded.
    """
    cmd = ["helm"]

    if upgrade:
        cmd.extend(["upgrade", "--install"])
    else:
        cmd.append("install")

    cmd.extend([
        release,
        CHART_NAME,
        "--namespace", namespace,
        "--version", chart_version,
        "-f", str(values_file),
        "--timeout", "10m",
    ])

    if dry_run:
        cmd.append("--dry-run")
        logger.info("Running Helm dry-run...")
    else:
        logger.info("Deploying Airflow via Helm...")

    logger.debug("Helm command: %s", " ".join(cmd))

    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        logger.info("Helm command succeeded.")
        if dry_run:
            logger.info("Dry-run output:\n%s", result.stdout[:2000])
        return True
    except subprocess.CalledProcessError as e:
        logger.error("Helm command failed: %s", e.stderr)
        return False
    except FileNotFoundError:
        logger.error("Helm is not installed or not in PATH.")
        return False


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--values",
        type=Path,
        required=True,
        nargs="+",
        help="Path(s) to values YAML files (merged in order).",
    )
    parser.add_argument(
        "--release",
        default="airflow",
        help="Helm release name (default: airflow).",
    )
    parser.add_argument(
        "--namespace",
        default="airflow",
        help="Kubernetes namespace (default: airflow).",
    )
    parser.add_argument(
        "--chart-version",
        default=DEFAULT_CHART_VERSION,
        help=f"Helm chart version (default: {DEFAULT_CHART_VERSION}).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Perform a dry run without deploying.",
    )
    parser.add_argument(
        "--skip-validation",
        action="store_true",
        help="Skip values validation before deploying.",
    )
    args = parser.parse_args()

    # Load and merge values files
    merged_values: dict = {}
    for values_path in args.values:
        logger.info("Loading values from: %s", values_path)
        try:
            values = load_values(values_path)
            merged_values = merge_values(merged_values, values)
        except FileNotFoundError:
            logger.error("Values file not found: %s", values_path)
            return 1

    # Validate
    if not args.skip_validation:
        issues = validate_values(merged_values)
        if issues:
            logger.warning("Configuration issues found:")
            for issue in issues:
                logger.warning("  - %s", issue)
            logger.warning("Use --skip-validation to skip these checks.")

    # Save merged values to a temporary file
    merged_path = Path("/tmp/airflow-merged-values.yaml")
    save_values(merged_values, merged_path)
    logger.info("Merged values saved to: %s", merged_path)

    # Add Helm repo
    if not add_helm_repo():
        return 1

    # Create namespace
    if not args.dry_run:
        if not create_namespace(args.namespace):
            return 1

    # Deploy
    success = helm_deploy(
        release=args.release,
        namespace=args.namespace,
        values_file=merged_path,
        chart_version=args.chart_version,
        dry_run=args.dry_run,
    )

    if success:
        logger.info("Deployment complete.")
        if not args.dry_run:
            logger.info(
                "Check status: kubectl get pods -n %s", args.namespace
            )
            logger.info(
                "Access webserver: kubectl port-forward svc/%s-webserver 8080:8080 -n %s",
                args.release,
                args.namespace,
            )
    else:
        logger.error("Deployment failed.")

    return 0 if success else 1


if __name__ == "__main__":
    sys.exit(main())
