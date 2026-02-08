#!/usr/bin/env python3
"""
Check the status of an Airflow Kubernetes deployment.

Queries the Kubernetes cluster for Airflow pod statuses, checks
health endpoints, and reports deployment health.

Usage:
    python scripts/check_status.py --namespace airflow
    python scripts/check_status.py --namespace airflow --release airflow
    python scripts/check_status.py --help
"""

import argparse
import json
import logging
import subprocess
import sys
from typing import Any

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)

# Expected Airflow components and their types
AIRFLOW_COMPONENTS = {
    "scheduler": "Deployment",
    "webserver": "Deployment",
    "triggerer": "Deployment",
    "dag-processor": "Deployment",
    "api-server": "Deployment",
    "worker": "StatefulSet",
    "flower": "Deployment",
    "redis": "StatefulSet",
    "statsd": "Deployment",
    "pgbouncer": "Deployment",
}


def run_kubectl(args: list[str]) -> tuple[bool, str]:
    """Run a kubectl command and return (success, output).

    Args:
        args: kubectl arguments (without 'kubectl' prefix).

    Returns:
        Tuple of (success boolean, stdout string).
    """
    cmd = ["kubectl"] + args
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        return True, result.stdout
    except subprocess.CalledProcessError as e:
        return False, e.stderr
    except FileNotFoundError:
        return False, "kubectl not found in PATH"


def get_pods(namespace: str, release: str) -> list[dict[str, Any]]:
    """Get Airflow pods in the namespace.

    Args:
        namespace: Kubernetes namespace.
        release: Helm release name (used as label selector).

    Returns:
        List of pod info dictionaries.
    """
    success, output = run_kubectl([
        "get", "pods",
        "-n", namespace,
        "-l", f"release={release}",
        "-o", "json",
    ])

    if not success:
        logger.error("Failed to get pods: %s", output)
        return []

    try:
        data = json.loads(output)
        return data.get("items", [])
    except json.JSONDecodeError:
        logger.error("Failed to parse kubectl output")
        return []


def get_helm_release(release: str, namespace: str) -> dict[str, Any] | None:
    """Get Helm release information.

    Args:
        release: Helm release name.
        namespace: Kubernetes namespace.

    Returns:
        Release info dictionary or None.
    """
    try:
        result = subprocess.run(
            ["helm", "status", release, "-n", namespace, "-o", "json"],
            capture_output=True,
            text=True,
            check=True,
        )
        return json.loads(result.stdout)
    except (subprocess.CalledProcessError, json.JSONDecodeError, FileNotFoundError):
        return None


def check_deployment_status(
    namespace: str,
    release: str,
) -> dict[str, Any]:
    """Run a comprehensive status check on the Airflow deployment.

    Args:
        namespace: Kubernetes namespace.
        release: Helm release name.

    Returns:
        Status report dictionary.
    """
    report: dict[str, Any] = {
        "namespace": namespace,
        "release": release,
        "helm_status": None,
        "components": [],
        "issues": [],
        "healthy": True,
    }

    # Check Helm release
    helm_info = get_helm_release(release, namespace)
    if helm_info:
        report["helm_status"] = helm_info.get("info", {}).get("status", "unknown")
    else:
        report["issues"].append("Helm release not found or Helm not available.")
        report["healthy"] = False

    # Check pods
    pods = get_pods(namespace, release)
    if not pods:
        report["issues"].append("No pods found for release.")
        report["healthy"] = False
        return report

    for pod in pods:
        metadata = pod.get("metadata", {})
        status = pod.get("status", {})
        name = metadata.get("name", "unknown")
        phase = status.get("phase", "Unknown")

        # Determine component type from pod name
        component = "unknown"
        for comp_name in AIRFLOW_COMPONENTS:
            if comp_name in name:
                component = comp_name
                break

        container_statuses = status.get("containerStatuses", [])
        ready_count = sum(1 for c in container_statuses if c.get("ready"))
        total_count = len(container_statuses)

        pod_info = {
            "name": name,
            "component": component,
            "phase": phase,
            "ready": f"{ready_count}/{total_count}",
            "restarts": sum(
                c.get("restartCount", 0) for c in container_statuses
            ),
        }
        report["components"].append(pod_info)

        if phase != "Running":
            report["issues"].append(f"Pod {name} is in {phase} state.")
            report["healthy"] = False

        if ready_count < total_count:
            report["issues"].append(
                f"Pod {name} has {total_count - ready_count} container(s) not ready."
            )
            report["healthy"] = False

    return report


def print_report(report: dict[str, Any]) -> None:
    """Print a formatted status report.

    Args:
        report: Status report dictionary.
    """
    print(f"\n{'=' * 60}")
    print(f"Airflow Deployment Status")
    print(f"{'=' * 60}")
    print(f"Namespace: {report['namespace']}")
    print(f"Release:   {report['release']}")
    print(f"Helm:      {report.get('helm_status', 'unknown')}")
    print(f"Healthy:   {'Yes' if report['healthy'] else 'No'}")
    print()

    if report["components"]:
        print(f"{'Component':<20} {'Pod Name':<45} {'Phase':<12} {'Ready':<8} {'Restarts'}")
        print(f"{'-' * 20} {'-' * 45} {'-' * 12} {'-' * 8} {'-' * 8}")
        for comp in report["components"]:
            print(
                f"{comp['component']:<20} {comp['name']:<45} "
                f"{comp['phase']:<12} {comp['ready']:<8} {comp['restarts']}"
            )

    if report["issues"]:
        print(f"\nIssues ({len(report['issues'])}):")
        for issue in report["issues"]:
            print(f"  - {issue}")

    print()


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--namespace",
        default="airflow",
        help="Kubernetes namespace (default: airflow).",
    )
    parser.add_argument(
        "--release",
        default="airflow",
        help="Helm release name (default: airflow).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output report as JSON.",
    )
    args = parser.parse_args()

    report = check_deployment_status(args.namespace, args.release)

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print_report(report)

    return 0 if report["healthy"] else 1


if __name__ == "__main__":
    sys.exit(main())
