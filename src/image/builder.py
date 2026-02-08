"""
Docker image preparation for Airflow Kubernetes deployment.

Provides utilities to generate Dockerfiles for extending the official
Apache Airflow image with custom dependencies, and to validate image
configurations before building.
"""

import logging
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

# Default values matching the official Airflow Helm chart
DEFAULT_AIRFLOW_VERSION = "3.1.7"
DEFAULT_BASE_IMAGE = "apache/airflow"
DEFAULT_PYTHON_VERSION = "3.12"
DEFAULT_AIRFLOW_UID = 50000
DEFAULT_AIRFLOW_HOME = "/opt/airflow"


@dataclass
class ImageConfig:
    """Configuration for building a custom Airflow Docker image.

    Attributes:
        airflow_version: Airflow version to base the image on.
        base_image: Base Docker image repository.
        python_version: Python version for the base image.
        airflow_uid: UID for the airflow user inside the container.
        airflow_home: Home directory for Airflow inside the container.
        extra_pip_packages: Additional Python packages to install.
        extra_apt_packages: Additional system packages to install.
        dags_folder: Path to embed DAGs from (optional, for baked-in DAGs).
        requirements_file: Path to a requirements.txt for additional deps.
    """

    airflow_version: str = DEFAULT_AIRFLOW_VERSION
    base_image: str = DEFAULT_BASE_IMAGE
    python_version: str = DEFAULT_PYTHON_VERSION
    airflow_uid: int = DEFAULT_AIRFLOW_UID
    airflow_home: str = DEFAULT_AIRFLOW_HOME
    extra_pip_packages: list[str] = field(default_factory=list)
    extra_apt_packages: list[str] = field(default_factory=list)
    dags_folder: Optional[str] = None
    requirements_file: Optional[str] = None


def generate_dockerfile(config: ImageConfig) -> str:
    """Generate a Dockerfile for extending the official Airflow image.

    This produces a Dockerfile that follows best practices from the official
    Airflow Docker documentation: using the correct base image, maintaining
    OpenShift compatibility (GID=0), and setting proper umask.

    Args:
        config: Image configuration parameters.

    Returns:
        Dockerfile content as a string.

    Example:
        >>> cfg = ImageConfig(extra_pip_packages=["pandas", "boto3"])
        >>> dockerfile = generate_dockerfile(cfg)
        >>> print(dockerfile[:30])
        # Auto-generated Dockerfile
    """
    base_tag = f"{config.airflow_version}-python{config.python_version}"
    full_base = f"{config.base_image}:{base_tag}"

    lines = [
        "# Auto-generated Dockerfile for custom Airflow image",
        f"# Based on Airflow {config.airflow_version} with Python {config.python_version}",
        "",
        f"FROM {full_base}",
        "",
    ]

    # Install system packages if needed
    if config.extra_apt_packages:
        packages = " ".join(config.extra_apt_packages)
        lines.extend([
            "# Install additional system dependencies",
            "USER root",
            f"RUN apt-get update && apt-get install -y --no-install-recommends \\",
            f"    {packages} \\",
            "    && apt-get clean \\",
            "    && rm -rf /var/lib/apt/lists/*",
            f"USER {config.airflow_uid}",
            "",
        ])

    # Install Python packages
    if config.requirements_file:
        lines.extend([
            "# Install Python dependencies from requirements file",
            f"COPY {config.requirements_file} /tmp/requirements.txt",
            "RUN pip install --no-cache-dir -r /tmp/requirements.txt",
            "",
        ])
    elif config.extra_pip_packages:
        packages = " ".join(f'"{p}"' for p in config.extra_pip_packages)
        lines.extend([
            "# Install additional Python packages",
            f"RUN pip install --no-cache-dir {packages}",
            "",
        ])

    # Embed DAGs if specified
    if config.dags_folder:
        lines.extend([
            "# Embed DAGs into the image",
            f"COPY --chown={config.airflow_uid}:0 {config.dags_folder} "
            f"{config.airflow_home}/dags/",
            "",
        ])

    # Set proper umask for OpenShift compatibility
    lines.extend([
        "# Ensure proper permissions for OpenShift compatibility",
        "RUN umask 0002",
    ])

    return "\n".join(lines) + "\n"


def write_dockerfile(config: ImageConfig, output_path: Path) -> Path:
    """Generate and write a Dockerfile to disk.

    Args:
        config: Image configuration parameters.
        output_path: Directory to write the Dockerfile into.

    Returns:
        Path to the generated Dockerfile.
    """
    output_path.mkdir(parents=True, exist_ok=True)
    dockerfile_path = output_path / "Dockerfile"
    content = generate_dockerfile(config)
    dockerfile_path.write_text(content)
    logger.info("Dockerfile written to %s", dockerfile_path)
    return dockerfile_path


def build_image(
    dockerfile_dir: Path,
    tag: str,
    build_args: Optional[dict[str, str]] = None,
) -> bool:
    """Build a Docker image using the generated Dockerfile.

    Requires Docker with BuildKit support (Docker 23.0.0+).

    Args:
        dockerfile_dir: Directory containing the Dockerfile.
        tag: Tag for the built image (e.g., 'my-airflow:latest').
        build_args: Optional dict of Docker build arguments.

    Returns:
        True if the build succeeded, False otherwise.
    """
    cmd = ["docker", "build", "-t", tag]

    if build_args:
        for key, value in build_args.items():
            cmd.extend(["--build-arg", f"{key}={value}"])

    cmd.append(str(dockerfile_dir))

    logger.info("Building Docker image: %s", tag)
    logger.debug("Build command: %s", " ".join(cmd))

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=True,
            env={"DOCKER_BUILDKIT": "1"},
        )
        logger.info("Image built successfully: %s", tag)
        logger.debug("Build output: %s", result.stdout)
        return True
    except subprocess.CalledProcessError as e:
        logger.error("Docker build failed: %s", e.stderr)
        return False
    except FileNotFoundError:
        logger.error("Docker is not installed or not in PATH")
        return False


def validate_image_config(config: ImageConfig) -> list[str]:
    """Validate an image configuration for common issues.

    Args:
        config: Image configuration to validate.

    Returns:
        List of warning/error messages. Empty list means valid.
    """
    issues: list[str] = []

    if not config.airflow_version:
        issues.append("airflow_version is required")

    if config.airflow_uid < 1:
        issues.append("airflow_uid must be a positive integer")

    if config.dags_folder:
        dags_path = Path(config.dags_folder)
        if not dags_path.exists():
            issues.append(f"dags_folder does not exist: {config.dags_folder}")

    if config.requirements_file:
        req_path = Path(config.requirements_file)
        if not req_path.exists():
            issues.append(
                f"requirements_file does not exist: {config.requirements_file}"
            )

    return issues
