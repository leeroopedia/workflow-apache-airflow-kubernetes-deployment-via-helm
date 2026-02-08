"""
Database and backend configuration for Airflow Kubernetes deployment.

Handles generation of database connection strings, PgBouncer configuration,
Redis broker setup, and validation of backend configurations.
"""

import logging
import secrets
import string
from dataclasses import dataclass, field
from typing import Any, Optional
from urllib.parse import quote_plus

logger = logging.getLogger(__name__)


@dataclass
class DatabaseConnection:
    """PostgreSQL database connection configuration.

    Attributes:
        host: Database hostname or IP.
        port: Database port (default: 5432).
        user: Database username.
        password: Database password.
        database: Database name.
        sslmode: SSL mode (disable, require, verify-ca, verify-full).
    """

    host: str = "localhost"
    port: int = 5432
    user: str = "postgres"
    password: str = "postgres"
    database: str = "airflow"
    sslmode: str = "disable"

    def to_connection_string(self) -> str:
        """Generate a SQLAlchemy connection string.

        Returns:
            PostgreSQL connection string with URL-encoded credentials.
        """
        encoded_pass = quote_plus(self.password)
        return (
            f"postgresql://{self.user}:{encoded_pass}"
            f"@{self.host}:{self.port}/{self.database}"
            f"?sslmode={self.sslmode}"
        )

    def to_values_dict(self) -> dict[str, Any]:
        """Convert to Helm values format.

        Returns:
            Dictionary matching the data.metadataConnection schema.
        """
        return {
            "user": self.user,
            "pass": self.password,
            "protocol": "postgresql",
            "host": self.host,
            "port": self.port,
            "db": self.database,
            "sslmode": self.sslmode,
        }


@dataclass
class RedisConnection:
    """Redis broker connection for CeleryExecutor.

    Attributes:
        host: Redis hostname.
        port: Redis port (default: 6379).
        password: Redis password (optional).
        db_number: Redis database number.
    """

    host: str = "localhost"
    port: int = 6379
    password: Optional[str] = None
    db_number: int = 0

    def to_broker_url(self) -> str:
        """Generate a Celery broker URL.

        Returns:
            Redis URL for use as Celery broker.
        """
        if self.password:
            encoded_pass = quote_plus(self.password)
            return f"redis://:{encoded_pass}@{self.host}:{self.port}/{self.db_number}"
        return f"redis://{self.host}:{self.port}/{self.db_number}"


@dataclass
class PgBouncerConfig:
    """PgBouncer connection pooling configuration.

    Attributes:
        enabled: Whether to enable PgBouncer.
        max_client_conn: Maximum client connections.
        metadata_pool_size: Pool size for the metadata database.
        result_backend_pool_size: Pool size for the result backend.
    """

    enabled: bool = False
    max_client_conn: int = 100
    metadata_pool_size: int = 10
    result_backend_pool_size: int = 5

    def to_values_dict(self) -> dict[str, Any]:
        """Convert to Helm values format.

        Returns:
            Dictionary matching the pgbouncer values schema.
        """
        return {
            "enabled": self.enabled,
            "maxClientConn": self.max_client_conn,
            "metadataPoolSize": self.metadata_pool_size,
            "resultBackendPoolSize": self.result_backend_pool_size,
        }


@dataclass
class BackendConfig:
    """Complete backend configuration for Airflow deployment.

    Attributes:
        metadata_db: PostgreSQL metadata database connection.
        result_backend: Result backend connection (defaults to metadata DB).
        redis: Redis broker configuration (for CeleryExecutor).
        pgbouncer: PgBouncer connection pooling config.
        use_subchart_postgres: Whether to use the Helm chart's PostgreSQL subchart.
        use_subchart_redis: Whether to use the Helm chart's Redis subchart.
    """

    metadata_db: DatabaseConnection = field(default_factory=DatabaseConnection)
    result_backend: Optional[DatabaseConnection] = None
    redis: Optional[RedisConnection] = None
    pgbouncer: PgBouncerConfig = field(default_factory=PgBouncerConfig)
    use_subchart_postgres: bool = True
    use_subchart_redis: bool = True


def generate_fernet_key() -> str:
    """Generate a Fernet encryption key for Airflow.

    Fernet keys are used to encrypt sensitive data in the metadata
    database (connection passwords, variables marked as sensitive).

    Returns:
        A base64url-encoded 32-byte key suitable for Fernet.
    """
    import base64

    key = secrets.token_bytes(32)
    return base64.urlsafe_b64encode(key).decode("utf-8")


def generate_webserver_secret() -> str:
    """Generate a random secret key for the Airflow webserver.

    Used for Flask session signing and CSRF protection.

    Returns:
        A 32-character random string.
    """
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(32))


def generate_backend_values(
    config: BackendConfig,
    executor: str = "CeleryExecutor",
) -> dict[str, Any]:
    """Generate Helm values for database and backend configuration.

    Args:
        config: Backend configuration.
        executor: Executor type to configure backends for.

    Returns:
        Dictionary of Helm values for database/backend sections.
    """
    values: dict[str, Any] = {}

    # PostgreSQL subchart
    values["postgresql"] = {"enabled": config.use_subchart_postgres}

    if not config.use_subchart_postgres:
        values["data"] = {
            "metadataConnection": config.metadata_db.to_values_dict(),
        }
        if config.result_backend:
            values["data"]["resultBackendConnection"] = (
                config.result_backend.to_values_dict()
            )

    # PgBouncer
    values["pgbouncer"] = config.pgbouncer.to_values_dict()

    # Redis (for Celery-based executors)
    needs_redis = executor in ("CeleryExecutor", "CeleryKubernetesExecutor")
    values["redis"] = {"enabled": config.use_subchart_redis and needs_redis}

    if not config.use_subchart_redis and needs_redis and config.redis:
        values["data"] = values.get("data", {})
        values["data"]["brokerUrl"] = config.redis.to_broker_url()

    return values


def validate_backend_config(
    config: BackendConfig,
    executor: str = "CeleryExecutor",
) -> list[str]:
    """Validate backend configuration for common issues.

    Args:
        config: Backend configuration to validate.
        executor: Executor type being used.

    Returns:
        List of validation issue descriptions.
    """
    issues: list[str] = []

    # Check database host
    if (
        not config.use_subchart_postgres
        and config.metadata_db.host == "localhost"
    ):
        issues.append(
            "External database host is 'localhost'. This will not work "
            "inside Kubernetes pods. Use the actual database hostname."
        )

    # Check SSL for production
    if (
        not config.use_subchart_postgres
        and config.metadata_db.sslmode == "disable"
    ):
        issues.append(
            "SSL is disabled for the metadata database connection. "
            "Consider using 'require' or 'verify-full' for production."
        )

    # Check Redis for Celery
    needs_redis = executor in ("CeleryExecutor", "CeleryKubernetesExecutor")
    if needs_redis and not config.use_subchart_redis and config.redis is None:
        issues.append(
            f"{executor} requires Redis but subchart is disabled and "
            "no external Redis is configured."
        )

    # Check PgBouncer pool sizes
    if config.pgbouncer.enabled:
        if config.pgbouncer.metadata_pool_size < 5:
            issues.append(
                "PgBouncer metadata pool size is very small (<5). "
                "This may cause connection starvation."
            )

    return issues
