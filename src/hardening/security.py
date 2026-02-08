"""
Production hardening and security configuration.

Manages RBAC, network policies, secret management, TLS configuration,
and maintenance tasks for production Airflow deployments.
"""

import logging
from dataclasses import dataclass, field
from typing import Any, Optional

logger = logging.getLogger(__name__)


@dataclass
class RBACConfig:
    """Kubernetes RBAC configuration for Airflow.

    Attributes:
        create: Whether to create RBAC resources.
        create_scc_role_binding: Create OpenShift SCC RoleBinding.
        pod_launching: Allow pod launching (needed for KubernetesExecutor).
        job_launching: Allow job launching (for KubernetesJobOperator).
        multi_namespace: Enable multi-namespace mode.
    """

    create: bool = True
    create_scc_role_binding: bool = False
    pod_launching: bool = True
    job_launching: bool = False
    multi_namespace: bool = False


@dataclass
class NetworkPolicyConfig:
    """Kubernetes NetworkPolicy configuration.

    Attributes:
        enabled: Whether to create NetworkPolicy resources.
    """

    enabled: bool = False


@dataclass
class SecretConfig:
    """Secret management configuration.

    Attributes:
        fernet_key: Fernet encryption key (generate if empty).
        webserver_secret_key: Flask webserver session secret.
        fernet_key_secret_name: Existing K8s secret for Fernet key.
        webserver_secret_name: Existing K8s secret for webserver key.
    """

    fernet_key: Optional[str] = None
    webserver_secret_key: Optional[str] = None
    fernet_key_secret_name: Optional[str] = None
    webserver_secret_name: Optional[str] = None


@dataclass
class CleanupConfig:
    """Database and pod cleanup configuration.

    Attributes:
        enabled: Whether to enable cleanup CronJobs.
        schedule: Cron schedule for cleanup (default: weekly Sunday midnight).
        retention_days: Days of data to retain.
        k8s_pod_cleanup_enabled: Enable KubernetesExecutor pod cleanup.
        k8s_pod_cleanup_schedule: Cron schedule for pod cleanup.
    """

    enabled: bool = True
    schedule: str = "0 0 * * 0"
    retention_days: int = 90
    k8s_pod_cleanup_enabled: bool = False
    k8s_pod_cleanup_schedule: str = "*/15 * * * *"


@dataclass
class HardeningConfig:
    """Complete production hardening configuration.

    Attributes:
        rbac: RBAC configuration.
        network_policies: Network policy configuration.
        secrets: Secret management configuration.
        cleanup: Cleanup job configuration.
        uid: Container user ID.
        gid: Container group ID (0 for OpenShift compatibility).
        security_context_enabled: Enable pod security contexts.
    """

    rbac: RBACConfig = field(default_factory=RBACConfig)
    network_policies: NetworkPolicyConfig = field(
        default_factory=NetworkPolicyConfig
    )
    secrets: SecretConfig = field(default_factory=SecretConfig)
    cleanup: CleanupConfig = field(default_factory=CleanupConfig)
    uid: int = 50000
    gid: int = 0
    security_context_enabled: bool = True


def generate_hardening_values(config: HardeningConfig) -> dict[str, Any]:
    """Generate Helm values for production hardening.

    Args:
        config: Hardening configuration.

    Returns:
        Dictionary of Helm values for security and maintenance.
    """
    values: dict[str, Any] = {}

    # RBAC
    values["rbac"] = {
        "create": config.rbac.create,
        "createSCCRoleBinding": config.rbac.create_scc_role_binding,
    }
    values["allowPodLaunching"] = config.rbac.pod_launching
    values["allowJobLaunching"] = config.rbac.job_launching
    values["multiNamespaceMode"] = config.rbac.multi_namespace

    # Network policies
    values["networkPolicies"] = {
        "enabled": config.network_policies.enabled,
    }

    # Secrets
    secret_values: dict[str, Any] = {}
    if config.secrets.fernet_key:
        secret_values["fernetKey"] = config.secrets.fernet_key
    if config.secrets.fernet_key_secret_name:
        secret_values["fernetKeySecretName"] = (
            config.secrets.fernet_key_secret_name
        )
    if config.secrets.webserver_secret_key:
        secret_values["webserverSecretKey"] = (
            config.secrets.webserver_secret_key
        )
    if config.secrets.webserver_secret_name:
        secret_values["webserverSecretKeySecretName"] = (
            config.secrets.webserver_secret_name
        )
    if secret_values:
        values["secret"] = secret_values

    # Security context
    if config.security_context_enabled:
        values["uid"] = config.uid
        values["gid"] = config.gid

    # Cleanup CronJobs
    if config.cleanup.enabled:
        values["cleanup"] = {
            "enabled": True,
            "schedule": config.cleanup.schedule,
        }

    return values


def generate_security_checklist(config: HardeningConfig) -> list[dict[str, Any]]:
    """Generate a security checklist for the deployment.

    Args:
        config: Current hardening configuration.

    Returns:
        List of checklist items with status and recommendations.
    """
    checklist = []

    checklist.append({
        "item": "RBAC enabled",
        "status": "pass" if config.rbac.create else "fail",
        "recommendation": (
            "RBAC should be enabled for production deployments"
            if not config.rbac.create
            else None
        ),
    })

    checklist.append({
        "item": "Network policies enabled",
        "status": "pass" if config.network_policies.enabled else "warn",
        "recommendation": (
            "Network policies restrict pod-to-pod traffic. "
            "Enable for defense-in-depth."
            if not config.network_policies.enabled
            else None
        ),
    })

    fernet_configured = bool(
        config.secrets.fernet_key or config.secrets.fernet_key_secret_name
    )
    checklist.append({
        "item": "Fernet key configured",
        "status": "pass" if fernet_configured else "fail",
        "recommendation": (
            "A Fernet key is required to encrypt connection passwords. "
            "Generate one with: python -c "
            "'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'"
            if not fernet_configured
            else None
        ),
    })

    webserver_configured = bool(
        config.secrets.webserver_secret_key
        or config.secrets.webserver_secret_name
    )
    checklist.append({
        "item": "Webserver secret key configured",
        "status": "pass" if webserver_configured else "fail",
        "recommendation": (
            "A webserver secret key is required for session security."
            if not webserver_configured
            else None
        ),
    })

    checklist.append({
        "item": "Security contexts enabled",
        "status": "pass" if config.security_context_enabled else "warn",
        "recommendation": (
            "Pod security contexts enforce UID/GID constraints."
            if not config.security_context_enabled
            else None
        ),
    })

    checklist.append({
        "item": "Cleanup jobs enabled",
        "status": "pass" if config.cleanup.enabled else "warn",
        "recommendation": (
            "Cleanup jobs prevent unbounded database growth."
            if not config.cleanup.enabled
            else None
        ),
    })

    return checklist


def validate_hardening_config(config: HardeningConfig) -> list[str]:
    """Validate hardening configuration for production readiness.

    Args:
        config: Configuration to validate.

    Returns:
        List of validation issues.
    """
    issues: list[str] = []

    if not config.rbac.create:
        issues.append(
            "RBAC is disabled. This is not recommended for production."
        )

    fernet_configured = bool(
        config.secrets.fernet_key or config.secrets.fernet_key_secret_name
    )
    if not fernet_configured:
        issues.append(
            "No Fernet key configured. Connection passwords will not "
            "be encrypted in the metadata database."
        )

    webserver_configured = bool(
        config.secrets.webserver_secret_key
        or config.secrets.webserver_secret_name
    )
    if not webserver_configured:
        issues.append(
            "No webserver secret key configured. Sessions will use "
            "a default key, which is insecure."
        )

    if config.uid == 0:
        issues.append(
            "Running as root (uid=0) is not recommended. "
            "Use uid=50000 (default) or another non-root UID."
        )

    if config.rbac.multi_namespace and not config.rbac.pod_launching:
        issues.append(
            "Multi-namespace mode is enabled but pod launching is disabled. "
            "KubernetesExecutor needs pod launching to work across namespaces."
        )

    return issues
