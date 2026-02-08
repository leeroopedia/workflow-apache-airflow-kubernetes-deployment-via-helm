"""Tests for database configuration."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.database.config import (
    BackendConfig,
    DatabaseConnection,
    PgBouncerConfig,
    RedisConnection,
    generate_backend_values,
    generate_fernet_key,
    generate_webserver_secret,
    validate_backend_config,
)


def test_database_connection_string():
    conn = DatabaseConnection(
        host="db.example.com",
        port=5432,
        user="airflow",
        password="s3cret!@#",
        database="airflow_db",
        sslmode="require",
    )
    cs = conn.to_connection_string()
    assert "db.example.com" in cs
    assert "5432" in cs
    assert "airflow" in cs
    assert "sslmode=require" in cs
    # Password should be URL-encoded
    assert "s3cret" in cs


def test_database_to_values():
    conn = DatabaseConnection(host="mydb.example.com", database="airflow")
    values = conn.to_values_dict()
    assert values["host"] == "mydb.example.com"
    assert values["db"] == "airflow"
    assert values["protocol"] == "postgresql"


def test_redis_broker_url():
    redis = RedisConnection(host="redis.example.com", password="secret")
    url = redis.to_broker_url()
    assert "redis.example.com" in url
    assert "6379" in url


def test_redis_broker_url_no_password():
    redis = RedisConnection(host="redis.local")
    url = redis.to_broker_url()
    assert url == "redis://redis.local:6379/0"


def test_generate_fernet_key():
    key = generate_fernet_key()
    assert len(key) > 0
    # Fernet keys are base64url encoded
    import base64
    decoded = base64.urlsafe_b64decode(key)
    assert len(decoded) == 32


def test_generate_webserver_secret():
    secret = generate_webserver_secret()
    assert len(secret) == 32
    assert secret.isalnum()


def test_generate_backend_values_celery():
    config = BackendConfig(
        use_subchart_postgres=True,
        use_subchart_redis=True,
    )
    values = generate_backend_values(config, "CeleryExecutor")
    assert values["postgresql"]["enabled"] is True
    assert values["redis"]["enabled"] is True


def test_generate_backend_values_local():
    config = BackendConfig(
        use_subchart_postgres=True,
        use_subchart_redis=False,
    )
    values = generate_backend_values(config, "LocalExecutor")
    assert values["redis"]["enabled"] is False


def test_validate_localhost_warning():
    config = BackendConfig(
        use_subchart_postgres=False,
        metadata_db=DatabaseConnection(host="localhost"),
    )
    issues = validate_backend_config(config, "LocalExecutor")
    assert any("localhost" in i for i in issues)


if __name__ == "__main__":
    test_database_connection_string()
    test_database_to_values()
    test_redis_broker_url()
    test_redis_broker_url_no_password()
    test_generate_fernet_key()
    test_generate_webserver_secret()
    test_generate_backend_values_celery()
    test_generate_backend_values_local()
    test_validate_localhost_warning()
    print("All tests passed.")
