"""Tests for Helm values management."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.helm.values_manager import merge_values, validate_values


def test_merge_values_simple():
    base = {"a": 1, "b": 2}
    override = {"b": 3, "c": 4}
    result = merge_values(base, override)
    assert result == {"a": 1, "b": 3, "c": 4}


def test_merge_values_nested():
    base = {"a": {"b": 1, "c": 2}, "d": 3}
    override = {"a": {"b": 10, "e": 5}}
    result = merge_values(base, override)
    assert result == {"a": {"b": 10, "c": 2, "e": 5}, "d": 3}


def test_merge_values_deep_copy():
    base = {"a": {"b": [1, 2]}}
    override = {"a": {"c": 3}}
    result = merge_values(base, override)
    result["a"]["b"].append(3)
    assert base["a"]["b"] == [1, 2]  # Original not modified


def test_validate_valid_celery():
    values = {
        "executor": "CeleryExecutor",
        "redis": {"enabled": True},
        "postgresql": {"enabled": True},
        "secret": {
            "fernetKey": "test-key",
            "webserverSecretKey": "test-secret",
        },
    }
    issues = validate_values(values)
    assert len(issues) == 0


def test_validate_invalid_executor():
    values = {"executor": "InvalidExecutor"}
    issues = validate_values(values)
    assert any("Invalid executor" in i for i in issues)


def test_validate_redis_without_celery():
    values = {
        "executor": "LocalExecutor",
        "redis": {"enabled": True},
        "secret": {
            "fernetKey": "test",
            "webserverSecretKey": "test",
        },
    }
    issues = validate_values(values)
    assert any("Redis" in i for i in issues)


def test_validate_missing_fernet():
    values = {
        "executor": "LocalExecutor",
        "postgresql": {"enabled": True},
    }
    issues = validate_values(values)
    assert any("Fernet" in i for i in issues)


def test_validate_dual_dag_distribution():
    values = {
        "executor": "LocalExecutor",
        "dags": {
            "gitSync": {"enabled": True, "repo": "https://example.com/repo.git"},
            "persistence": {"enabled": True},
        },
        "secret": {
            "fernetKey": "test",
            "webserverSecretKey": "test",
        },
    }
    issues = validate_values(values)
    assert any("Both gitSync and persistence" in i for i in issues)


if __name__ == "__main__":
    test_merge_values_simple()
    test_merge_values_nested()
    test_merge_values_deep_copy()
    test_validate_valid_celery()
    test_validate_invalid_executor()
    test_validate_redis_without_celery()
    test_validate_missing_fernet()
    test_validate_dual_dag_distribution()
    print("All tests passed.")
