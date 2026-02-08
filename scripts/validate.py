#!/usr/bin/env python3
"""
Validate Airflow Helm deployment configuration.

Runs comprehensive checks on Helm values files to catch
misconfigurations before deployment.

Usage:
    python scripts/validate.py --values config/templates/values-production.yaml
    python scripts/validate.py --values my-values.yaml --schema path/to/values.schema.json
    python scripts/validate.py --help
"""

import argparse
import logging
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.helm.values_manager import (
    load_values,
    validate_values,
    validate_values_against_schema,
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
        "--values",
        type=Path,
        required=True,
        help="Path to the Helm values YAML file to validate.",
    )
    parser.add_argument(
        "--schema",
        type=Path,
        default=None,
        help="Path to values.schema.json for schema validation (optional).",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Treat warnings as errors (exit non-zero).",
    )
    args = parser.parse_args()

    logger.info("Validating %s", args.values)

    try:
        values = load_values(args.values)
    except FileNotFoundError:
        logger.error("Values file not found: %s", args.values)
        return 1
    except Exception as e:
        logger.error("Failed to load values: %s", e)
        return 1

    # Run logical validation
    issues = validate_values(values)

    # Run schema validation if schema is provided
    if args.schema:
        schema_issues = validate_values_against_schema(values, args.schema)
        issues.extend(schema_issues)

    if issues:
        logger.warning("Found %d issue(s):", len(issues))
        for i, issue in enumerate(issues, 1):
            logger.warning("  [%d] %s", i, issue)

        if args.strict:
            logger.error("Validation failed (strict mode).")
            return 1
    else:
        logger.info("Validation passed. No issues found.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
