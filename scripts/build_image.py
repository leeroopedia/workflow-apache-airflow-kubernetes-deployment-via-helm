#!/usr/bin/env python3
"""
Build a custom Airflow Docker image for Kubernetes deployment.

Generates a Dockerfile that extends the official Apache Airflow image
with additional dependencies, then optionally builds it.

Usage:
    python scripts/build_image.py --tag my-airflow:latest --packages pandas boto3
    python scripts/build_image.py --tag my-airflow:latest --requirements requirements-extra.txt
    python scripts/build_image.py --generate-only --output build/
    python scripts/build_image.py --help
"""

import argparse
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.image.builder import (
    ImageConfig,
    build_image,
    generate_dockerfile,
    validate_image_config,
    write_dockerfile,
)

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
        "--tag",
        default="custom-airflow:latest",
        help="Docker image tag (default: custom-airflow:latest).",
    )
    parser.add_argument(
        "--airflow-version",
        default="3.1.7",
        help="Airflow version (default: 3.1.7).",
    )
    parser.add_argument(
        "--python-version",
        default="3.12",
        choices=["3.10", "3.11", "3.12", "3.13"],
        help="Python version (default: 3.12).",
    )
    parser.add_argument(
        "--packages",
        nargs="*",
        default=[],
        help="Additional pip packages to install.",
    )
    parser.add_argument(
        "--apt-packages",
        nargs="*",
        default=[],
        help="Additional system packages to install.",
    )
    parser.add_argument(
        "--requirements",
        type=Path,
        default=None,
        help="Requirements file for additional dependencies.",
    )
    parser.add_argument(
        "--dags-folder",
        type=Path,
        default=None,
        help="Folder of DAGs to embed in the image.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("build"),
        help="Output directory for the Dockerfile (default: build/).",
    )
    parser.add_argument(
        "--generate-only",
        action="store_true",
        help="Only generate the Dockerfile; do not build.",
    )
    args = parser.parse_args()

    config = ImageConfig(
        airflow_version=args.airflow_version,
        python_version=args.python_version,
        extra_pip_packages=args.packages,
        extra_apt_packages=args.apt_packages,
        requirements_file=str(args.requirements) if args.requirements else None,
        dags_folder=str(args.dags_folder) if args.dags_folder else None,
    )

    # Validate configuration
    issues = validate_image_config(config)
    if issues:
        for issue in issues:
            logger.warning("Config issue: %s", issue)

    # Generate Dockerfile
    if args.generate_only:
        content = generate_dockerfile(config)
        print(content)
        return 0

    # Write and optionally build
    dockerfile_path = write_dockerfile(config, args.output)
    logger.info("Dockerfile generated at: %s", dockerfile_path)

    if not args.generate_only:
        logger.info("Building image: %s", args.tag)
        success = build_image(args.output, args.tag)
        if not success:
            logger.error("Build failed.")
            return 1
        logger.info("Image built successfully: %s", args.tag)

    return 0


if __name__ == "__main__":
    sys.exit(main())
