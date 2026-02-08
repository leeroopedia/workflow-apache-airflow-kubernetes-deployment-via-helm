"""
DAG distribution strategy configuration.

Manages the three primary methods of distributing DAG files to Airflow
components in Kubernetes: git-sync sidecars, persistent volume claims,
and embedding DAGs directly in the Docker image.
"""

import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional

logger = logging.getLogger(__name__)


class DagStrategy(str, Enum):
    """DAG distribution strategies supported by the Airflow Helm chart."""

    GIT_SYNC = "git_sync"
    PERSISTENT_VOLUME = "persistent_volume"
    EMBEDDED_IMAGE = "embedded_image"


@dataclass
class GitSyncConfig:
    """Configuration for git-sync sidecar DAG distribution.

    Git-sync runs as a sidecar container in every pod that needs DAGs,
    continuously pulling from a Git repository.

    Attributes:
        repo: Git repository URL.
        branch: Branch to sync from.
        sub_path: Subdirectory within the repo containing DAGs.
        wait_seconds: Seconds between sync attempts.
        image: Git-sync container image.
        ssh_key_secret: Kubernetes secret name for SSH key auth.
        username: Username for HTTP auth.
        password_secret: Kubernetes secret name for HTTP auth password.
        known_hosts: SSH known hosts content for verification.
    """

    repo: str = ""
    branch: str = "main"
    sub_path: str = ""
    wait_seconds: int = 60
    image: str = "registry.k8s.io/git-sync/git-sync:v4.4.2"
    ssh_key_secret: Optional[str] = None
    username: Optional[str] = None
    password_secret: Optional[str] = None
    known_hosts: Optional[str] = None


@dataclass
class PersistentVolumeConfig:
    """Configuration for PVC-based DAG distribution.

    DAGs are stored in a persistent volume that is mounted by all
    Airflow component pods.

    Attributes:
        size: PVC size (e.g., '1Gi', '10Gi').
        storage_class: Kubernetes storage class name.
        access_mode: PVC access mode (ReadWriteOnce, ReadWriteMany, ReadOnlyMany).
        existing_claim: Name of a pre-existing PVC to use.
    """

    size: str = "1Gi"
    storage_class: str = ""
    access_mode: str = "ReadWriteMany"
    existing_claim: Optional[str] = None


@dataclass
class DagDistributionConfig:
    """Complete DAG distribution configuration.

    Attributes:
        strategy: The distribution strategy to use.
        mount_path: Path where DAGs are mounted inside containers.
        git_sync: Git-sync configuration (when strategy is GIT_SYNC).
        persistent_volume: PVC configuration (when strategy is PERSISTENT_VOLUME).
    """

    strategy: DagStrategy = DagStrategy.GIT_SYNC
    mount_path: str = "/opt/airflow/dags"
    git_sync: GitSyncConfig = field(default_factory=GitSyncConfig)
    persistent_volume: PersistentVolumeConfig = field(
        default_factory=PersistentVolumeConfig
    )


def generate_dag_values(config: DagDistributionConfig) -> dict[str, Any]:
    """Generate Helm values for the DAG distribution configuration.

    Args:
        config: DAG distribution configuration.

    Returns:
        Dictionary of Helm values for the dags section.
    """
    values: dict[str, Any] = {
        "dags": {
            "mountPath": config.mount_path,
            "persistence": {"enabled": False},
            "gitSync": {"enabled": False},
        }
    }

    if config.strategy == DagStrategy.GIT_SYNC:
        gs = config.git_sync
        git_sync_values: dict[str, Any] = {
            "enabled": True,
            "repo": gs.repo,
            "branch": gs.branch,
            "wait": gs.wait_seconds,
        }

        if gs.sub_path:
            git_sync_values["subPath"] = gs.sub_path

        if gs.ssh_key_secret:
            git_sync_values["sshKeySecret"] = gs.ssh_key_secret

        if gs.known_hosts:
            git_sync_values["knownHosts"] = gs.known_hosts

        values["dags"]["gitSync"] = git_sync_values

    elif config.strategy == DagStrategy.PERSISTENT_VOLUME:
        pv = config.persistent_volume
        pv_values: dict[str, Any] = {
            "enabled": True,
            "size": pv.size,
            "accessMode": pv.access_mode,
        }

        if pv.storage_class:
            pv_values["storageClassName"] = pv.storage_class

        if pv.existing_claim:
            pv_values["existingClaim"] = pv.existing_claim

        values["dags"]["persistence"] = pv_values

    elif config.strategy == DagStrategy.EMBEDDED_IMAGE:
        # For embedded images, no special DAG config is needed.
        # DAGs are baked into the image at build time.
        logger.info(
            "Using embedded image strategy. DAGs must be included "
            "in the Docker image at %s",
            config.mount_path,
        )

    return values


def validate_dag_config(config: DagDistributionConfig) -> list[str]:
    """Validate DAG distribution configuration.

    Args:
        config: Configuration to validate.

    Returns:
        List of validation issues.
    """
    issues: list[str] = []

    if config.strategy == DagStrategy.GIT_SYNC:
        if not config.git_sync.repo:
            issues.append(
                "Git-sync strategy requires a repository URL. "
                "Set git_sync.repo."
            )

        if config.git_sync.wait_seconds < 5:
            issues.append(
                "Git-sync interval is very short (<5s). This may "
                "cause excessive Git operations."
            )

        # Check auth configuration
        has_ssh = config.git_sync.ssh_key_secret is not None
        has_http = config.git_sync.username is not None
        repo = config.git_sync.repo

        if repo.startswith("git@") and not has_ssh:
            issues.append(
                "Git repository uses SSH URL but no SSH key secret "
                "is configured."
            )

        if repo.startswith("https://") and not has_http and "github.com" in repo:
            issues.append(
                "Private GitHub repository may need authentication. "
                "Configure username/password or SSH key."
            )

    elif config.strategy == DagStrategy.PERSISTENT_VOLUME:
        pv = config.persistent_volume
        if pv.access_mode == "ReadWriteOnce" and not pv.existing_claim:
            issues.append(
                "PVC access mode is ReadWriteOnce. For multi-pod "
                "deployments, use ReadWriteMany or ReadOnlyMany."
            )

    return issues


def get_strategy_comparison() -> list[dict[str, str]]:
    """Get a comparison of DAG distribution strategies.

    Returns:
        List of dictionaries describing each strategy with pros/cons.
    """
    return [
        {
            "strategy": "Git Sync",
            "description": (
                "Sidecar container continuously pulls DAGs from a Git repository."
            ),
            "pros": (
                "Continuous delivery; no pod restarts needed; "
                "version controlled; supports branches"
            ),
            "cons": (
                "Requires Git access from cluster; adds sidecar overhead; "
                "sync delay between commit and deployment"
            ),
            "best_for": "Teams using Git workflows for DAG development",
        },
        {
            "strategy": "Persistent Volume",
            "description": (
                "DAGs stored on a shared filesystem mounted by all pods."
            ),
            "pros": (
                "Simple setup; no external dependencies; "
                "works with any upload method"
            ),
            "cons": (
                "Requires ReadWriteMany storage class; no version control; "
                "manual sync needed"
            ),
            "best_for": "Air-gapped environments or simple setups",
        },
        {
            "strategy": "Embedded in Image",
            "description": "DAGs baked into the Docker image at build time.",
            "pros": (
                "Most consistent; immutable deployments; "
                "no runtime dependencies"
            ),
            "cons": (
                "Requires image rebuild for any DAG change; "
                "slower iteration cycle"
            ),
            "best_for": "Strict CI/CD pipelines with immutable deployments",
        },
    ]
