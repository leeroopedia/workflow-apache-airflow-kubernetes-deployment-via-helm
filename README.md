# Apache Airflow Kubernetes Deployment via Helm

> A toolkit for deploying, configuring, validating, and maintaining Apache Airflow on Kubernetes using the official Helm chart.

## Overview

### What is this?

This repository provides a structured approach to deploying Apache Airflow on Kubernetes using the official Helm chart. Instead of manually editing large YAML files, it offers Python utilities that generate, validate, and merge Helm values configurations — covering everything from Docker image preparation through production hardening.

### Why use this?

Deploying Airflow on Kubernetes involves configuring a 3,500+ line `values.yaml` with dozens of interdependent settings: executor type, database backends, DAG distribution, monitoring, RBAC, and scaling. Getting one setting wrong can cause silent failures or deployment errors that are hard to debug. This toolkit:

- **Validates configurations** before deployment, catching common mistakes (wrong executor/component pairing, missing secrets, conflicting DAG strategies)
- **Provides deployment profiles** (small, medium, large) with pre-tuned resource allocations
- **Generates consistent values** from high-level choices rather than manual YAML editing
- **Documents the deployment workflow** step by step with runnable scripts

### When to use this?

Use this when you need to deploy Airflow on Kubernetes and want:

- A reproducible, automated deployment process
- Configuration validation before applying changes
- Pre-built templates for common deployment patterns (local dev, production, KubernetesExecutor)
- A clear understanding of what each configuration option does

**Example use cases:**
- Setting up Airflow on EKS/GKE/AKS for a data engineering team
- Migrating from a standalone Airflow instance to Kubernetes
- Standardizing Airflow deployments across multiple environments (dev, staging, prod)

---

## Quick Start

### Prerequisites

- Python 3.10+
- `helm` v3 (for deployment)
- `kubectl` configured with cluster access (for deployment)
- `docker` (only if building custom images)

### Installation

```bash
git clone https://github.com/leeroopedia/workflow-apache-airflow-kubernetes-deployment-via-helm.git
cd workflow-apache-airflow-kubernetes-deployment-via-helm
pip install -r requirements.txt
```

### Basic Usage

```bash
# Validate a values file
python scripts/validate.py --values config/templates/values-production.yaml

# Deploy to Kubernetes (dry run)
python scripts/deploy.py --values config/templates/values-local.yaml --dry-run

# Deploy for real
python scripts/deploy.py --values config/templates/values-local.yaml --namespace airflow

# Check deployment status
python scripts/check_status.py --namespace airflow
```

---

## Project Structure

```
workflow-apache-airflow-kubernetes-deployment-via-helm/
├── README.md
├── requirements.txt
├── .gitignore
├── config/
│   ├── templates/                  # Ready-to-use Helm values templates
│   │   ├── values-local.yaml       # Local dev (minikube/kind)
│   │   ├── values-production.yaml  # Production with CeleryExecutor
│   │   └── values-kubernetes-executor.yaml
│   └── examples/
│       └── custom-overrides.yaml   # Example for customization
├── src/
│   ├── image/
│   │   └── builder.py             # Step 1: Docker image preparation
│   ├── helm/
│   │   └── values_manager.py      # Step 2: Helm values config & validation
│   ├── database/
│   │   └── config.py              # Step 3: Database & backend config
│   ├── dags/
│   │   └── distribution.py        # Step 4: DAG distribution strategies
│   ├── deployment/
│   │   └── components.py          # Step 5: Component scaling & deployment
│   ├── monitoring/
│   │   └── observability.py       # Step 6: Metrics, logging, tracing
│   └── hardening/
│       └── security.py            # Step 7: RBAC, secrets, network policies
├── scripts/
│   ├── validate.py                # Validate Helm values
│   ├── deploy.py                  # Deploy Airflow via Helm
│   ├── generate_values.py         # Generate values from profiles
│   ├── check_status.py            # Check deployment health
│   └── build_image.py             # Build custom Docker images
└── tests/
    ├── test_values_manager.py
    ├── test_database_config.py
    └── test_deployment.py
```

**Why this structure?** Each `src/` module maps to one step of the 7-step deployment workflow (image → helm config → database → DAGs → deployment → monitoring → hardening). The `scripts/` directory provides CLI entry points that orchestrate these modules. The `config/` directory holds reusable templates that users can customize without touching code.

---

## Configuration

### Deployment Profiles

Three pre-built profiles size component resources appropriately:

| Profile | Scheduler | Webserver | Workers | Triggerer | Total CPU | Total Memory |
|---------|-----------|-----------|---------|-----------|-----------|-------------|
| `small` | 1 replica | 1 replica | 1 replica | 1 replica | ~1.1 cores | ~2.3 Gi |
| `medium` | 2 replicas | 2 replicas | 3 replicas | 2 replicas | ~5.5 cores | ~11 Gi |
| `large` | 3 replicas | 3 replicas | 5 replicas | 3 replicas | ~15.5 cores | ~31 Gi |

```bash
# Generate values for a medium production deployment
python scripts/generate_values.py \
  --profile medium \
  --executor CeleryExecutor \
  --dag-strategy git_sync \
  --dag-repo https://github.com/your-org/dags.git \
  --output config/my-values.yaml
```

### Executor Types

| Executor | Redis Needed | Workers | Use Case |
|----------|-------------|---------|----------|
| `LocalExecutor` | No | No | Simple deployments, low parallelism |
| `CeleryExecutor` | Yes | Yes | Production, horizontal scaling |
| `KubernetesExecutor` | No | No | Pod-per-task isolation, dynamic scaling |
| `CeleryKubernetesExecutor` | Yes | Yes | Hybrid: throughput + isolation |

### DAG Distribution Strategies

| Strategy | How It Works | Best For |
|----------|-------------|----------|
| `git_sync` | Sidecar pulls DAGs from Git continuously | Teams using Git workflows |
| `persistent_volume` | Shared PVC mounted by all pods | Air-gapped environments |
| `embedded_image` | DAGs baked into Docker image | Strict CI/CD immutable deploys |

### Key Parameters

| Parameter | Description | Default |
|-----------|-------------|---------|
| `executor` | Task execution backend | `CeleryExecutor` |
| `defaultAirflowTag` | Airflow Docker image tag | `3.1.7` |
| `dags.gitSync.repo` | Git repo URL for DAGs | (none) |
| `postgresql.enabled` | Use bundled PostgreSQL | `true` |
| `statsd.enabled` | Enable Prometheus metrics | `true` |
| `rbac.create` | Create Kubernetes RBAC roles | `true` |
| `networkPolicies.enabled` | Enable network isolation | `false` |

---

## Detailed Usage

### Step-by-Step Deployment Guide

#### 1. Prepare Docker Image (Optional)

If you need custom Python packages beyond the official image:

```bash
# Generate a Dockerfile with extra packages
python scripts/build_image.py \
  --tag my-registry/airflow:3.1.7-custom \
  --packages pandas boto3 great-expectations \
  --generate-only

# Build the image
python scripts/build_image.py \
  --tag my-registry/airflow:3.1.7-custom \
  --packages pandas boto3
```

#### 2. Generate and Validate Configuration

```bash
# Start from a template
cp config/templates/values-production.yaml config/my-values.yaml

# Edit your values...
# Then validate
python scripts/validate.py --values config/my-values.yaml
```

#### 3. Deploy

```bash
# Dry run first
python scripts/deploy.py \
  --values config/my-values.yaml \
  --release airflow \
  --namespace airflow \
  --dry-run

# Deploy
python scripts/deploy.py \
  --values config/my-values.yaml \
  --release airflow \
  --namespace airflow
```

#### 4. Verify

```bash
# Check pod status
python scripts/check_status.py --namespace airflow

# Access the Airflow UI
kubectl port-forward svc/airflow-webserver 8080:8080 -n airflow
```

### Using Multiple Values Files

Values files are merged in order (later files override earlier ones):

```bash
python scripts/deploy.py \
  --values config/templates/values-production.yaml \
  --values config/my-secrets.yaml \
  --values config/my-overrides.yaml
```

### Direct Helm Usage

You can also use the configuration templates directly with Helm:

```bash
helm repo add apache-airflow https://airflow.apache.org
helm repo update

helm install airflow apache-airflow/airflow \
  -f config/templates/values-production.yaml \
  -f config/my-overrides.yaml \
  --namespace airflow \
  --create-namespace
```

---

## Development

### Running Tests

```bash
python tests/test_values_manager.py
python tests/test_database_config.py
python tests/test_deployment.py
```

Or with pytest:

```bash
pip install pytest
pytest tests/
```

---

## References

- [Apache Airflow Helm Chart Documentation](https://airflow.apache.org/docs/helm-chart/stable/index.html)
- [Apache Airflow Docker Image Guide](https://airflow.apache.org/docs/docker-stack/index.html)
- [Official Airflow Helm Chart Repository](https://github.com/apache/airflow/tree/main/chart)
- [Helm Chart values.yaml Reference](https://github.com/apache/airflow/blob/main/chart/values.yaml)
- [Kubernetes Documentation](https://kubernetes.io/docs/home/)

---

## License

Apache License 2.0
