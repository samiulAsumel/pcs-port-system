# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

**PCS — Port Community System** for a Saudi seaport. Planned 10-week build:
- Week 1–2: AWS infrastructure (current — Terraform)
- Week 3–4: FastAPI backend
- Week 5–6: React portals
- Week 7: AIS vessel tracking + ZATCA Saudi customs integration
- Week 8: Kubernetes (EKS)
- Week 9: Grafana monitoring
- Week 10: Security hardening

**AWS region:** `me-south-1` (Bahrain) — Saudi PDPL data residency compliance requirement.

**Stakeholders:** shipping lines, freight forwarders, customs officers, port authority.

**External integrations:** AIS (Automatic Identification System) vessel tracking feed, ZATCA (Saudi Tax and Customs Authority) customs API.

---

## Infrastructure (Terraform)

All commands run from `infrastructure/`:

```bash
make bootstrap   # One-time only: create S3 state bucket + DynamoDB lock table
make init        # terraform init (after updating backend bucket in main.tf)
make validate    # Syntax check — no AWS calls
make fmt         # Auto-format all .tf files
make lint        # tflint (optional — install separately)
make plan        # Generate and save execution plan
make apply       # Apply the saved plan
make output      # Export endpoints to backend/config/infra_output.json
make destroy     # Double-confirmation required
make clean       # Remove .terraform cache and plan files
```

### Module structure

The root `infrastructure/main.tf` orchestrates four modules in dependency order:

```
vpc → rds → redis → kafka
```

Each module lives in its own subdirectory (`vpc/`, `rds/`, `redis/`, `kafka/`) and declares its own provider block. The root provider has no resources.

**State:** S3 bucket `pcs-terraform-state-<ACCOUNT_ID>` + DynamoDB table `pcs-terraform-state-lock`, both in `me-south-1`.

### First-time setup sequence

1. Run `make bootstrap` (creates S3 + DynamoDB)
2. Update the `bucket` value in `infrastructure/main.tf` backend block with your actual account ID
3. Run `make init`
4. Run `make plan` then `make apply`
5. Run `make output` — writes all endpoints to `backend/config/infra_output.json`
6. Run `rds/init.sql` manually (creates `pcs_audit` database + app users — cannot be done by Terraform)
7. Whitelist the NAT Gateway IP (`nat_gateway_public_ip` output) with ZATCA and AIS feed providers

### Key architectural decisions

**VPC subnet layout** (`10.0.0.0/16`):
- Public `10.0.1–2.0/24` — ALB only
- Private `10.0.10–20.0/24` — FastAPI app servers
- Database `10.0.30–40.0/24` — RDS (no internet route)
- Kafka-dedicated `10.0.50.0/24` — third MSK broker (created by kafka module, not vpc)

**Why a third Kafka subnet:** `me-south-1` has only 2 AZs. MSK requires 3 unique subnet IDs for 3 brokers. The kafka module creates a dedicated subnet in AZ-A alongside the existing private subnet.

**RDS:** PostgreSQL 16, Multi-AZ, `db.t3.large`. Two databases:
- `pcs_core` — created by Terraform (`db_name` parameter); transactional data
- `pcs_audit` — created by `rds/init.sql` post-deploy; immutable append-only audit log (7-year retention)

Three DB users: `pcs_admin` (master/DBA), `pcs_app` (FastAPI CRUD on `pcs_core`), `pcs_audit_writer` (INSERT-only on `audit.audit_events`).

Password management: RDS uses `manage_master_user_password = true` — AWS rotates credentials via Secrets Manager. No hardcoded passwords anywhere. The `init.sql` script has `<PCS_APP_PASSWORD>` and `<PCS_AUDIT_PASSWORD>` placeholders that must be replaced with values you generate and store in Secrets Manager.

**Kafka:** MSK 3.6.0, `kafka.m5.large`, 3 brokers. SASL/SCRAM over TLS (port 9096). No plaintext connections. SASL secret name must start with `AmazonMSK_` (MSK requirement). Customer-managed KMS key required for the SCRAM secret (AWS MSK rejects the default Secrets Manager key).

**Kafka topics** defined in `kafka/topics_config.json`:
| Topic | Partitions | Retention | Compliance driver |
|---|---|---|---|
| `vessel.arrivals` | 12 | 7 days | MAWANI port regulations |
| `cargo.manifests` | 24 | 14 days | Saudi Customs law |
| `customs.declarations` | 8 | 30 days | ZATCA audit requirement |
| `container.releases` | 8 | 7 days | Dispute resolution |
| `gate.events` | 12 | 3 days | Port security |
| `system.alerts` | 4 | 3 days | Post-incident review |

`auto.create.topics.enable=false` — all topics must be created explicitly via `create_kafka_topics.sh` (not yet written).

**Redis:** ElastiCache, `cache.t3.medium`. Used for session tokens, rate limiting, AIS vessel position cache, FastAPI response cache, and driven by `container.releases` topic for cache invalidation.

### Infrastructure outputs → FastAPI

`make output` writes `terraform output -json` to `backend/config/infra_output.json`. FastAPI reads this file at startup to build `DATABASE_URL`, `REDIS_URL`, and Kafka config. This file contains sensitive values (secret ARNs) — do not commit it.

### Destroy guard

`deletion_protection = true` is set on the RDS instance. Before running `terraform destroy`, you must manually set `deletion_protection = false` in `infrastructure/rds/main.tf` and apply that change first.

### CloudWatch alarms already wired

RDS: CPU >80%, storage <20 GB free, connections >400, replica lag >30s.
MSK: under-replicated partitions >0, offline partitions >0, disk >70%, consumer lag >60s.

SNS topic integration (for PagerDuty/email) is noted in the code as Week 9 work.
