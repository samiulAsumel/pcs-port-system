# Changelog

All notable changes to PCS — Port Community System are documented in this file.

Format follows [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).  
Versioning follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [Unreleased]

### Planned (Week 5–6)
- React portals: shipping agent dashboard, customs officer queue, freight forwarder tracker
- Mobile-responsive container tracking widget

### Planned (Week 7)
- AIS live position map (WebSocket streaming)
- ZATCA Fasah batch sync for overnight declaration catches
- Unifonic SMS notifications for consignee pickup alerts

### Planned (Week 8–10)
- Kubernetes EKS production deployment
- Grafana dashboard provisioning automation
- Security hardening pass: SAST, DAST, dependency audit
- Performance baseline: 200 req/s sustained, P99 < 500ms

---

## [1.0.0] — 2026-05-29

### Infrastructure (Week 1–2)
#### Added
- Terraform modules: VPC, RDS PostgreSQL 16 (Multi-AZ), ElastiCache Redis, Amazon MSK Kafka 3.6
- AWS region: `me-south-1` (Bahrain) for Saudi PDPL data residency compliance
- VPC subnet layout: public (ALB) / private (app) / database / Kafka-dedicated AZs
- RDS: `pcs_core` (transactional) + `pcs_audit` (immutable audit log, 7-year retention)
- Kafka: 6 topics with MAWANI/ZATCA compliance-driven retention periods
- CloudWatch alarms: RDS CPU, storage, connections; MSK partition lag, disk usage
- S3 remote state backend + DynamoDB lock table

### Backend (Week 3–4)
#### Added
- FastAPI 0.115 application with async SQLAlchemy 2.0 + asyncpg
- Authentication: JWT (access 60min, refresh 7 days) + API key (SHA-256 hashed, Redis-backed)
- Account lockout: 5 failed logins → 15-minute Redis-backed lockout per username
- Token blacklisting: JTI-based Redis blacklist with TTL = remaining token lifetime
- Vessel Calls API: full CRUD with status transition graph enforcement
  - `EXPECTED → AT_ANCHORAGE → BERTHED → DEPARTED` (CANCELLED reachable from first 3)
  - MAWANI 72-hour pre-arrival requirement validation
- Cargo Manifest API: manifest + items in one request; EDIFACT CUSCAR field mapping
  - ISO 6346 container number validation (format + check digit)
  - Dangerous goods: IMDG class + UN number required for `cargo_type=DANGEROUS`
  - Reefer: temperature setpoint required for `cargo_type=REEFER`
  - HS code format validation: 6–10 digits, no dots
- Container Tracking API: full lifecycle from MANIFESTED to DELIVERED
- Customs API: ZATCA Fasah OAuth2 integration with Redis token caching
  - Webhook receiver with HMAC-SHA256 signature verification
  - Idempotent submission (Redis-backed reference cache)
- AIS integration: MarineTraffic / Spire polling every 15 minutes
- Kafka event publishing: all domain events → 6 topics
- Notification service: Kafka consumer → AWS SES + Unifonic SMS/WhatsApp
- Prometheus metrics: 8 custom port-domain counters and gauges
- Structlog JSON logging (CloudWatch Logs Insights compatible)
- Alembic migrations: 3 versions covering full schema

#### Security (Week 3–4)
- `SecurityHeadersMiddleware`: HSTS, CSP, X-Frame-Options, X-XSS-Protection, Referrer-Policy, Permissions-Policy
- `InputSanitizerMiddleware`: SQL injection pattern detection in URL parameters, ISO 6346 format enforcement at HTTP layer
- slowapi rate limiting: 5/min login (IP), 100/min vessels (API key), 60/min containers (IP), 20/min customs (stakeholder)
- Immutable audit log: PostgreSQL trigger + INSERT-only role + SQLAlchemy ORM event listeners
- AWS Secrets Manager rotation Lambda for RDS password (30-day auto-rotation)
- JWT dual-key rotation strategy (no session disruption on key rotation)
- OpenAPI docs disabled in production environment

### Kubernetes (Week 8)
#### Added
- Namespace `pcs-production` with project/environment labels
- Deployment: 3 replicas, rolling update `maxUnavailable=0`, pod anti-affinity across nodes
- Security context: `runAsNonRoot=true`, `readOnlyRootFilesystem=true`, all capabilities dropped
- HPA: min=3, max=10; CPU 70% + Memory 80% scale triggers; 300s scale-down stabilisation
- ALB Ingress: `internet-facing`, `target-type=ip`, ACM SSL, HTTP→HTTPS redirect
- ConfigMap / Secret template with AWS Secrets Manager annotation

### Monitoring (Week 9)
#### Added
- kube-prometheus-stack Helm chart with 15-second scrape interval, 30-day retention
- PrometheusRule CRD with 12 alert rules:
  - `PCSAPIHighErrorRate`: 5xx rate > 5% for 2 minutes
  - `VesselETAUpdateLag`: AIS feed stale > 20 minutes
  - `KafkaConsumerLag`: vessel.arrivals lag > 1000 messages
  - `DatabaseConnectionPoolExhausted`: available connections < 5
  - `CustomsClearanceBacklog`: pending clearances > 200
  - + 7 infrastructure and integration alerts
- Grafana dashboard: 11 panels covering API, AIS, Kafka, customs, database, top agents

### CI/CD (Week 3–4)
#### Added
- GitHub Actions pipeline: Lint → Test → Build → Staging → [Approval] → Production
- ECR image scanning: blocks deployment on CRITICAL CVEs
- slowapi + coverage-enforced pytest (minimum 80%)
- Staging smoke test: retry loop with ALB warm-up tolerance
- Auto-rollback on failed production health check
- Slack notifications: deploy success/failure + rollback with reason

### Documentation
#### Added
- `docs/API_DOCUMENTATION.md`: 1,400-line reference for two audiences (developers, port IT)
  - EDIFACT CUSCAR → PCS JSON mapping table
  - ISO 6346 container number format explanation
  - IMDG dangerous goods classification reference
  - Reefer temperature setpoints for Saudi halal/pharma cargo
  - Complete integration guide with Python/curl/JavaScript examples
- `ARCHITECTURE.md`: component, data-flow, and security architecture diagrams
- `CONTRIBUTING.md`: development setup, code style, PR process, port domain resources
- Project website: `docs/index.html` — enterprise documentation portal

---

## Version History Summary

| Version | Date | Highlights |
|---|---|---|
| 1.0.0 | 2026-05-29 | Full stack: infra + API + K8s + monitoring + security + docs |

---

[Unreleased]: https://github.com/samiulAsumel/pcs-port-system/compare/v1.0.0...HEAD
[1.0.0]: https://github.com/samiulAsumel/pcs-port-system/releases/tag/v1.0.0
