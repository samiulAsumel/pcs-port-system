<div align="center">

# ⚓ Port Community System (PCS) — Saudi Ports Scenario

**Portfolio project: enterprise port-community-system architecture, built solo**

*Models data exchange between shipping lines · freight forwarders · customs · port authority*

[![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![React](https://img.shields.io/badge/React-18-61DAFB?style=for-the-badge&logo=react&logoColor=black)](https://react.dev)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?style=for-the-badge&logo=postgresql&logoColor=white)](https://postgresql.org)
[![Apache Kafka](https://img.shields.io/badge/Apache_Kafka-3.6-231F20?style=for-the-badge&logo=apache-kafka&logoColor=white)](https://kafka.apache.org)
[![Redis](https://img.shields.io/badge/Redis-7-DC382D?style=for-the-badge&logo=redis&logoColor=white)](https://redis.io)
[![Kubernetes](https://img.shields.io/badge/Kubernetes-EKS-326CE5?style=for-the-badge&logo=kubernetes&logoColor=white)](https://kubernetes.io)
[![Terraform](https://img.shields.io/badge/Terraform-1.7-7B42BC?style=for-the-badge&logo=terraform&logoColor=white)](https://terraform.io)
[![AWS](https://img.shields.io/badge/AWS-me--south--1-FF9900?style=for-the-badge&logo=amazon-aws&logoColor=white)](https://aws.amazon.com)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg?style=for-the-badge)](LICENSE)

[**Live Docs →**](https://samiulAsumel.github.io/pcs-port-system) · [**API Reference**](docs/API_DOCUMENTATION.md) · [**Architecture**](ARCHITECTURE.md) · [**Contributing**](CONTRIBUTING.md)

</div>

---

**Portfolio project — not a live deployment.** Built solo to demonstrate backend and infrastructure architecture (FastAPI, Kafka, Kubernetes/EKS, Terraform). This repo is **not affiliated with, commissioned by, or deployed at** King Abdulaziz Port, Saudi Customs (ZATCA), or the Saudi Vision 2030 program. Dammam's real throughput and dwell-time figures are cited below only as the industry-scale scenario the design targets — they ground the architecture decisions, not a claim of real-world use.

## What is PCS?

King Abdulaziz Port, Dammam handles **over 2 million TEUs annually** as one of the Gulf's major commercial ports. In a fragmented setup, every party — shipping lines, freight forwarders, customs officers, terminal operators — maintains separate bilateral data feeds, so a single vessel arrival can trigger 12+ manual data exchanges and slow cargo clearance considerably. That's the real-world scale and pain point this build is designed around.

**PCS demonstrates how a single API could replace that fragmentation** — a backend built to act as the source of truth for vessel arrivals, cargo manifests, and customs clearance status, including a modeled ZATCA-style (Saudi Tax and Customs Authority) declaration flow end-to-end.

Saudi Arabia's **Vision 2030 National Transport and Logistics Strategy** (which targets a top-25 global port ranking) is the motivating scenario for this design — this project is an independent technical exercise inspired by that goal, not a component of it.

---

## System Architecture

```
PORT STAKEHOLDERS
┌──────────┬─────────────┬──────────────┬──────────────┐
│ Shipping │ Freight │ Customs │ Trucking │
│ Lines │ Forwarder │ Officers │ Companies │
└────┬─────┴──────┬──────┴──────┬───────┴──────┬───────┘
     └────────────┴─────────────┴──────────────┘
                   │ HTTPS / API Key / JWT
                   ▼
┌──────────────────────────────────────────┐
│ AWS Application Load Balancer             │
│ SSL termination · WAF · HTTP→HTTPS        │
└──────────────────┬───────────────────────┘
                    │
┌──────────────────▼──────────── EKS (me-south-1) ──┐
│                                                     │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐ │
│  │  PCS API    │  │  PCS API    │  │  PCS API    │ │
│  │  Pod (Fast- │  │  Pod (Fast- │  │  Pod (Fast- │ │
│  │  API 0.115) │  │  API 0.115) │  │  API 0.115) │ │
│  └──────┬──────┘  └──────┬──────┘  └──────┬──────┘ │
│         └───────────────┴───────────────┘          │
│  HPA: min=3 max=10 · CPU>70% OR Memory>80%          │
└────────────────┬─────────────────────────────────────┘
                  │
     ┌───────────────────┼────────────────────┐
     │                    │                    │
     ▼                    ▼                    ▼
┌─────────────────┐ ┌───────────────┐ ┌────────────────────┐
│  Amazon RDS      │ │  ElastiCache  │ │  Amazon MSK        │
│  PostgreSQL 16   │ │  Redis 7      │ │  Kafka 3.6         │
│  Multi-AZ        │ │  cache.t3.med │ │  3 brokers · SASL  │
│                   │ │               │ │                    │
│  pcs_core   ←──│──│─ cache layer  │ │  vessel.arrivals   │
│  pcs_audit  ←──│──│─ rate limits  │ │  cargo.manifests   │
│  (immutable)      │ │  AIS cache    │ │  customs.decl.     │
└─────────────────┘ └───────────────┘ │  container.release │
                                        │  gate.events        │
                                        │  system.alerts      │
                                        └────────────────────┘

External Integrations:
┌─────────────────┐ ┌──────────────────┐ ┌────────────────────┐
│  AIS Feed         │ │  ZATCA Fasah      │ │  Prometheus +      │
│  (MarineTraffic   │ │  Saudi Customs    │ │  Grafana            │
│  / Spire)         │ │  OAuth2 API       │ │  10+ custom metrics │
│  15 min polling    │ │  Single Window    │ │  CloudWatch Logs    │
└─────────────────┘ └──────────────────┘ └────────────────────┘
```

---

## Features

- **🚢 Vessel Call Management** — Full lifecycle from pre-arrival notification (ETA -72h) through berthing to departure. Status transitions enforced: `EXPECTED → AT_ANCHORAGE → BERTHED → DEPARTED`.

- **📦 Cargo Manifest Submission** — EDIFACT CUSCAR to REST API bridge. Supports general, dangerous goods (IMDG), reefer (temperature-controlled), and out-of-gauge cargo. ISO 6346 container number validation at the middleware layer.

- **🛃 ZATCA-style Customs Integration** — Modeled OAuth2 integration matching Saudi Arabia's Fasah Single Window pattern. Automatic declaration submission, real-time clearance polling, and HMAC-verified webhook callbacks.

- **📡 AIS Vessel Tracking** — Automatic Identification System feed integration (MarineTraffic / Spire). Vessel positions updated every 15 minutes with ETA deviation alerting.

- **🏗️ Container Tracking** — Full port lifecycle from manifest to gate-out. ISO 6346 validated. Real-time status via REST polling or HMAC-verified webhooks.

- **🔐 Zero-Trust Security** — JWT + API key auth, slowapi rate limiting, SQL injection middleware, immutable audit log (PostgreSQL trigger + INSERT-only role + ORM guard), HSTS + CSP headers.

- **📊 Prometheus Monitoring** — 10 custom port-domain metrics (`pcs_vessel_calls_total`, `pcs_customs_pending_count`, `pcs_last_ais_update_timestamp`). 12 alert rules. Grafana dashboard with 11 panels.

- **⚡ Event-Driven Architecture** — 6 Kafka topics with compliance-driven retention (30-day for customs declarations, modeled on ZATCA rules). SASL/SCRAM-512 encryption. Consumer lag alerting.

- **🚀 Kubernetes-Native** — EKS deployment with HPA (CPU 70% / Memory 80%), pod anti-affinity across 3 nodes, zero-downtime rolling updates (`maxUnavailable=0`), ALB ingress with SSL redirect.

- **🏗️ Infrastructure-as-Code** — Complete Terraform for VPC, RDS, ElastiCache, MSK, EKS in `me-south-1` (Bahrain), modeling Saudi PDPL data-residency requirements. S3 remote state + DynamoDB locking.

---

## Quick Start (5 commands)

```bash
# 1. Clone and configure
git clone https://github.com/samiulAsumel/pcs-port-system.git && cd pcs-port-system
cp .env.example .env && cp backend/.env.example backend/.env

# 2. Start all services (PostgreSQL, Redis, Kafka, FastAPI)
docker compose up --build -d

# 3. Run database migrations
docker compose exec pcs-api alembic upgrade head

# 4. Load sample port data (10 vessel calls, 3 manifests, 7 containers)
docker compose exec pcs-api python scripts/seed_dev_data.py

# 5. Open the interactive API docs
open http://localhost:8000/docs
```

**Service URLs after startup:**

| Service | URL | Credentials |
|---|---|---|
| FastAPI Docs | http://localhost:8000/docs | — |
| FastAPI Health | http://localhost:8000/health | — |
| Kafka UI | http://localhost:8080 | — |
| PostgreSQL | localhost:5432 | `pcs_app` / see `.env` |
| Redis | localhost:6379 | see `.env` |

**Sample login credentials** (seed data only — never use in production):

| Username | Password | Role |
|---|---|---|
| `orient_admin` | `DevP@ss2024!` | ADMIN |
| `orient_agent_1` | `DevP@ss2024!` | AGENT |
| `port_operator_1` | `DevP@ss2024!` | OPERATOR |

---

## Repository Structure

```
pcs-port-system/
├── backend/                  # FastAPI application
│   ├── app/
│   │   ├── main.py           # App factory, middleware stack
│   │   ├── config.py         # Pydantic settings
│   │   ├── audit.py          # Immutable audit logging
│   │   ├── rate_limiting.py  # slowapi rate limiter
│   │   ├── metrics.py        # Prometheus custom metrics
│   │   ├── middleware/       # Security headers, input sanitizer
│   │   ├── routers/          # auth, vessels, cargo, containers, customs
│   │   ├── models/           # SQLAlchemy ORM models
│   │   ├── schemas/          # Pydantic request/response schemas
│   │   ├── services/         # Business logic, AIS, ZATCA integrations
│   │   └── tasks/            # Kafka consumers
│   ├── alembic/               # Database migrations
│   └── tests/                 # pytest test suite (≥ 80% coverage)
├── frontend/                  # React portal (Week 5–6)
├── infrastructure/            # Terraform (AWS)
│   ├── vpc/, rds/, redis/, kafka/
│   └── secrets_rotation/      # Lambda rotation functions
├── k8s/                       # Kubernetes manifests
│   ├── deployment.yaml, service.yaml, ingress.yaml
│   ├── hpa.yaml, configmap.yaml, secret.yaml
│   └── Makefile
├── monitoring/                 # Prometheus + Grafana
│   ├── prometheus/values.yaml  # Helm values
│   ├── prometheus/alerts.yaml  # 12 alert rules (PrometheusRule CRD)
│   └── grafana/pcs_dashboard.json
├── docs/                       # Documentation website
│   └── API_DOCUMENTATION.md
└── .github/                    # CI/CD, templates
    └── workflows/deploy.yml    # 5-stage pipeline
```

---

## Deployment

See [`ARCHITECTURE.md`](ARCHITECTURE.md) for the full infrastructure design.

**AWS infrastructure setup (Terraform):**

```bash
cd infrastructure
make bootstrap  # create S3 state bucket + DynamoDB lock table (once)
make init       # terraform init
make plan       # review changes
make apply      # provision VPC, RDS, Redis, Kafka, EKS
make output     # export endpoints to backend/config/infra_output.json
```

**Kubernetes deployment:**

```bash
kubectl apply -f k8s/ -n pcs-production
make -C k8s rollout-status
```

**CI/CD Pipeline** (`.github/workflows/deploy.yml`):

```
Push → Lint & Test → Build & ECR Push → Staging Deploy → [Manual Approval] → Production
```

---

## Saudi Vision 2030 Context (design motivation, not affiliation)

Saudi Arabia's National Transport and Logistics Strategy targets:
- **Top 25** global port ranking by 2030 (from 47th in 2020)
- **24-hour** average cargo dwell time (from 5.2 days)
- **100%** electronic customs declarations via ZATCA Fasah
- **Zero** paper-based manifest submissions

A system like PCS illustrates how digitising the vessel-arrival-to-container-release workflow could support progress toward those KPIs — that's the design goal this project explores, not a deployed outcome or an affiliation with the program.

---

## Screenshots

*Screenshots of the React portal will be added in Week 5–6 of the build timeline.*

| Dashboard | Vessel Tracking | Customs Queue |
|---|---|---|
| *Coming Week 5* | *Coming Week 5* | *Coming Week 5* |

---

## Commit Convention

This project follows **Conventional Commits**:

```
<type>(<scope>): <description>

feat(vessels): add pre-arrival webhook notification
fix(auth): prevent token reuse after logout
docs(api): update ZATCA Fasah submission examples
test(containers): add ISO 6346 check digit validation tests
chore(deps): upgrade FastAPI to 0.115
perf(cache): increase AIS Redis TTL to 300s
security(auth): add slowapi IP rate limiting to /login
infra(kafka): add vessel.arrivals topic with 12 partitions
```

**Git Tag Strategy** — semantic versioning on main branch:

```bash
# Feature release
git tag -a v1.1.0 -m "feat: AIS tracking + ZATCA webhook integration"
git push origin v1.1.0

# Patch release
git tag -a v1.0.1 -m "fix: container number check digit validation"

# Pre-release / RC
git tag -a v1.1.0-rc.1 -m "chore: release candidate for staging validation"

# Hotfix (from hotfix branch, merged to main + develop)
git tag -a v1.0.2 -m "security: patch CVE-2026-XXXX in base image"
```

Tags trigger the production deploy pipeline. `v*.*.*` without pre-release suffix = production deployment with manual approval gate.

---

## License

MIT License — see [`LICENSE`](LICENSE) for details.

---

<div align="center">

**Portfolio project by Samiul A Sumel**

*A self-directed build demonstrating enterprise backend and infrastructure architecture (FastAPI, Kafka, EKS, Terraform), using a realistic port-logistics scenario. Not commissioned, affiliated with, or deployed at any port authority.*

</div>

## Author

Designed & developed by [samiulAsumel](https://github.com/samiulAsumel) · Built with Claude Code
