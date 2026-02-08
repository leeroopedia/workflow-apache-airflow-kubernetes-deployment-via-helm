"""
Monitoring and observability setup for Airflow on Kubernetes.

Configures metrics export (StatsD, OpenTelemetry), log aggregation,
health check probes, and Prometheus ServiceMonitor resources.
"""

import logging
from dataclasses import dataclass, field
from typing import Any, Optional

logger = logging.getLogger(__name__)


@dataclass
class StatsdConfig:
    """StatsD exporter configuration.

    The StatsD exporter receives metrics from Airflow and exposes them
    in Prometheus format for scraping.

    Attributes:
        enabled: Whether to enable StatsD.
        host: StatsD host (auto-configured by Helm).
        port: StatsD ingest port (UDP).
        prefix: Metric name prefix.
        exporter_image: Prometheus StatsD exporter image.
        scrape_port: Port for Prometheus scraping.
    """

    enabled: bool = True
    host: str = ""
    port: int = 9125
    prefix: str = "airflow"
    exporter_image: str = "quay.io/prometheus/statsd-exporter:v0.28.0"
    scrape_port: int = 9102


@dataclass
class OpenTelemetryConfig:
    """OpenTelemetry configuration for metrics and traces.

    Attributes:
        enabled: Whether to enable OpenTelemetry.
        endpoint: OTLP collector endpoint.
        protocol: OTLP protocol (http/protobuf or grpc).
        service_name: Service name for traces.
        traces_enabled: Whether to enable distributed tracing.
    """

    enabled: bool = False
    endpoint: str = "http://otel-collector:4318"
    protocol: str = "http/protobuf"
    service_name: str = "airflow"
    traces_enabled: bool = True


@dataclass
class ProbeConfig:
    """Kubernetes health check probe configuration.

    Attributes:
        initial_delay_seconds: Delay before first probe.
        period_seconds: Interval between probes.
        timeout_seconds: Probe timeout.
        failure_threshold: Failures before marking unhealthy.
    """

    initial_delay_seconds: int = 15
    period_seconds: int = 10
    timeout_seconds: int = 5
    failure_threshold: int = 5


@dataclass
class MonitoringConfig:
    """Complete monitoring and observability configuration.

    Attributes:
        statsd: StatsD exporter configuration.
        otel: OpenTelemetry configuration.
        service_monitor: Whether to create Prometheus ServiceMonitor CRDs.
        log_groomer_retention_days: Days to retain logs in worker pods.
        liveness_probe: Liveness probe configuration.
        readiness_probe: Readiness probe configuration.
    """

    statsd: StatsdConfig = field(default_factory=StatsdConfig)
    otel: OpenTelemetryConfig = field(default_factory=OpenTelemetryConfig)
    service_monitor: bool = False
    log_groomer_retention_days: int = 15
    liveness_probe: ProbeConfig = field(
        default_factory=lambda: ProbeConfig(
            initial_delay_seconds=15,
            period_seconds=30,
            timeout_seconds=20,
            failure_threshold=5,
        )
    )
    readiness_probe: ProbeConfig = field(
        default_factory=lambda: ProbeConfig(
            initial_delay_seconds=15,
            period_seconds=10,
            timeout_seconds=5,
            failure_threshold=5,
        )
    )


def generate_monitoring_values(config: MonitoringConfig) -> dict[str, Any]:
    """Generate Helm values for monitoring and observability.

    Args:
        config: Monitoring configuration.

    Returns:
        Dictionary of Helm values for monitoring sections.
    """
    values: dict[str, Any] = {}

    # StatsD configuration
    values["statsd"] = {
        "enabled": config.statsd.enabled,
    }
    if config.statsd.enabled:
        values["statsd"].update({
            "image": {
                "repository": config.statsd.exporter_image.rsplit(":", 1)[0],
                "tag": config.statsd.exporter_image.rsplit(":", 1)[1],
            },
        })

    # Airflow config section for metrics
    airflow_config: dict[str, Any] = {}

    if config.statsd.enabled:
        airflow_config["metrics"] = {
            "statsd_on": "True",
            "statsd_port": str(config.statsd.port),
            "statsd_prefix": config.statsd.prefix,
        }

    if config.otel.enabled:
        airflow_config["metrics"] = airflow_config.get("metrics", {})
        airflow_config["metrics"]["otel_on"] = "True"
        airflow_config["traces"] = {
            "otel_on": str(config.otel.traces_enabled),
            "otel_exporter_otlp_endpoint": config.otel.endpoint,
            "otel_task_log_event": "True",
        }

    if airflow_config:
        values["config"] = airflow_config

    # Worker log groomer
    values["workers"] = {
        "logGroomerSidecar": {
            "retentionDays": config.log_groomer_retention_days,
        }
    }

    return values


def generate_statsd_mappings() -> str:
    """Generate StatsD-to-Prometheus mapping rules.

    These rules convert Airflow's StatsD metric names into structured
    Prometheus metrics with proper labels.

    Returns:
        YAML string with StatsD exporter mapping configuration.
    """
    return """\
# StatsD to Prometheus mapping rules for Apache Airflow
# These mappings convert Airflow StatsD metrics into labeled Prometheus metrics.
#
# Reference: https://airflow.apache.org/docs/helm-chart/stable/manage-logs.html
mappings:
  # DAG-level metrics
  - match: "airflow.dagrun.dependency-check.*.*"
    name: "airflow_dagrun_dependency_check"
    labels:
      dag_id: "$1"

  - match: "airflow.dag_processing.last_duration.*"
    name: "airflow_dag_processing_last_duration"
    labels:
      dag_file: "$1"

  - match: "airflow.dag.*.*.duration"
    name: "airflow_dag_task_duration"
    labels:
      dag_id: "$1"
      task_id: "$2"

  # Operator metrics
  - match_type: regex
    match: "airflow\\.operator_successes_(.*)"
    name: "airflow_operator_successes"
    labels:
      operator: "$1"

  - match_type: regex
    match: "airflow\\.operator_failures_(.*)"
    name: "airflow_operator_failures"
    labels:
      operator: "$1"

  # Executor metrics
  - match: "airflow.executor.open_slots"
    name: "airflow_executor_open_slots"

  - match: "airflow.executor.queued_tasks"
    name: "airflow_executor_queued_tasks"

  - match: "airflow.executor.running_tasks"
    name: "airflow_executor_running_tasks"

  # Pool metrics
  - match: "airflow.pool.open_slots.*"
    name: "airflow_pool_open_slots"
    labels:
      pool: "$1"

  - match: "airflow.pool.used_slots.*"
    name: "airflow_pool_used_slots"
    labels:
      pool: "$1"

  # Scheduler heartbeat
  - match: "airflow.scheduler_heartbeat"
    name: "airflow_scheduler_heartbeat"

  # Catch-all (drop unmatched to reduce cardinality)
  - match: "."
    match_type: regex
    action: drop
    name: "dropped"
"""


def validate_monitoring_config(config: MonitoringConfig) -> list[str]:
    """Validate monitoring configuration.

    Args:
        config: Configuration to validate.

    Returns:
        List of validation issues.
    """
    issues: list[str] = []

    if config.statsd.enabled and config.otel.enabled:
        issues.append(
            "Both StatsD and OpenTelemetry metrics are enabled. "
            "This may cause duplicate metrics. Consider using only one."
        )

    if config.otel.enabled and not config.otel.endpoint:
        issues.append(
            "OpenTelemetry is enabled but no collector endpoint is configured."
        )

    if config.log_groomer_retention_days < 1:
        issues.append("Log groomer retention must be at least 1 day.")

    if config.service_monitor and not config.statsd.enabled:
        issues.append(
            "ServiceMonitor is enabled but StatsD exporter is disabled. "
            "The ServiceMonitor requires StatsD metrics to scrape."
        )

    return issues
