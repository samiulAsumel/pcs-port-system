# PCS — System Architecture

**Port:** King Abdulaziz Port, Dammam (UN LOCODE: SADAN)  
**AWS Region:** `me-south-1` (Bahrain) — Saudi PDPL data residency  
**Stack:** FastAPI · PostgreSQL · Kafka · Redis · EKS · Terraform

---

## 1. High-Level System Architecture

```
┌─────────────────────────────────────────────────────────────────────────────────┐
│                              PORT STAKEHOLDERS                                   │
│                                                                                  │
│  ┌─────────────┐  ┌──────────────────┐  ┌──────────────┐  ┌───────────────┐   │
│  │ Shipping    │  │ Freight          │  │ Customs      │  │ Trucking      │   │
│  │ Lines       │  │ Forwarders       │  │ Officers     │  │ Companies     │   │
│  │ (API key)   │  │ (JWT / API key)  │  │ (JWT portal) │  │ (REST poll)   │   │
│  └──────┬──────┘  └────────┬─────────┘  └──────┬───────┘  └───────┬───────┘   │
└─────────┼──────────────────┼──────────────────-─┼──────────────────┼───────────┘
          └──────────────────┴────────────────────┴──────────────────┘
                                       │ HTTPS / TLS 1.3
                                       ▼
┌──────────────────────────────────────────────────────────────────────────────────┐
│                          AWS Application Load Balancer                           │
│            SSL termination · WAF (OWASP rules) · HTTP → HTTPS redirect          │
│                       ACM certificate · access logging to S3                    │
└───────────────────────────────────────┬──────────────────────────────────────────┘
                                        │
┌───────────────────────────────────────┼─── Amazon EKS (me-south-1) ─────────────┐
│                                       │                                           │
│  Namespace: pcs-production            ▼                                           │
│  ┌────────────────────────────────────────────────────────────────────────────┐   │
│  │                     pcs-api Deployment (FastAPI 0.115)                     │   │
│  │                                                                            │   │
│  │   Pod 1 (Node A)       Pod 2 (Node B)       Pod 3 (Node C)                │   │
│  │  ┌─────────────┐      ┌─────────────┐      ┌─────────────┐                │   │
│  │  │ pcs-api:v1  │      │ pcs-api:v1  │      │ pcs-api:v1  │                │   │
│  │  │ 250m–1000m  │      │ 250m–1000m  │      │ 250m–1000m  │                │   │
│  │  │ 512Mi–1Gi   │      │ 512Mi–1Gi   │      │ 512Mi–1Gi   │                │   │
│  │  │ UID=1000    │      │ UID=1000    │      │ UID=1000    │                │   │
│  │  │ readOnly FS │      │ readOnly FS │      │ readOnly FS │                │   │
│  │  └─────────────┘      └─────────────┘      └─────────────┘                │   │
│  │                                                                            │   │
│  │  HPA: min=3, max=10 · Scale on CPU>70% OR Memory>80%                      │   │
│  │  Rolling update: maxSurge=1, maxUnavailable=0 (zero-downtime)             │   │
│  │  Pod anti-affinity: preferredDuringScheduling across nodes                │   │
│  └────────────────────────────────────────────────────────────────────────────┘   │
│                                                                                   │
│  ┌──────────────────────────┐  ┌──────────────────────┐                          │
│  │  Monitoring Namespace    │  │  ClusterIP Service   │                          │
│  │  kube-prometheus-stack   │  │  pcs-api:80 →        │                          │
│  │  Prometheus + Grafana    │  │  pods:8000           │                          │
│  │  AlertManager            │  └──────────────────────┘                          │
│  └──────────────────────────┘                                                    │
└───────────────────────────────┬──────────────────────────────────────────────────┘
                                │
          ┌─────────────────────┼──────────────────────┐
          │                     │                      │
          ▼                     ▼                      ▼
┌──────────────────┐  ┌─────────────────┐  ┌───────────────────────┐
│  Amazon RDS      │  │  ElastiCache    │  │    Amazon MSK         │
│  PostgreSQL 16   │  │  Redis 7        │  │    Kafka 3.6          │
│                  │  │  cache.t3.med   │  │    3 brokers          │
│  db.t3.large     │  │                 │  │    kafka.m5.large     │
│  Multi-AZ        │  │  • JWT blacklist│  │    SASL/SCRAM-512     │
│  500 GB gp3      │  │  • API key hash │  │    Customer KMS       │
│  deletion_prot.  │  │  • Rate limits  │  │    me-south-1a/1b/1a* │
│                  │  │  • AIS cache    │  │                       │
│  pcs_core DB ←──│──│─ response cache │  │  * AZ-A used twice:   │
│  pcs_audit DB    │  │  • ZATCA token  │  │    MSK requires 3     │
│  (immutable)     │  │  • Session data │  │    unique subnet IDs  │
│                  │  │                 │  │    (me-south-1 has 2) │
│  KMS encrypted   │  │  KMS encrypted  │  │                       │
│  SecretsManager  │  │  AUTH password  │  │  Topics: 6            │
│  auto-rotation   │  │                 │  │  auto.create: false   │
└──────────────────┘  └─────────────────┘  └───────────────────────┘

External Integrations (via NAT Gateway — IP whitelisted by ZATCA and AIS provider):

┌─────────────────────┐  ┌─────────────────────┐  ┌─────────────────────┐
│  AIS Feed           │  │  ZATCA Fasah API    │  │  AWS Services       │
│  (MarineTraffic /   │  │  (Saudi Customs)    │  │                     │
│   Spire Maritime)   │  │                     │  │  SES (email)        │
│                     │  │  sandbox.fasah.sa   │  │  CloudWatch Logs    │
│  REST API polling   │  │  api.fasah.sa       │  │  Secrets Manager    │
│  Every 15 minutes   │  │                     │  │  ECR (Docker imgs)  │
│  Vessel positions   │  │  OAuth2 client_cred │  │  S3 (state / logs)  │
│  ETAs, headings     │  │  Webhook callbacks  │  │  DynamoDB (locks)   │
└─────────────────────┘  └─────────────────────┘  └─────────────────────┘
```

---

## 2. Network Topology (VPC — 10.0.0.0/16)

```
VPC: 10.0.0.0/16  (me-south-1)
│
├── Public Subnets (ALB only — no app servers here)
│   ├── 10.0.1.0/24  (me-south-1a)   Internet Gateway → ALB
│   └── 10.0.2.0/24  (me-south-1b)   NAT Gateway here (AZ-A)
│
├── Private Subnets (FastAPI pods — no inbound internet)
│   ├── 10.0.10.0/24 (me-south-1a)   EKS worker nodes
│   └── 10.0.20.0/24 (me-south-1b)   EKS worker nodes
│
├── Database Subnets (RDS — no internet route)
│   ├── 10.0.30.0/24 (me-south-1a)   RDS primary
│   └── 10.0.40.0/24 (me-south-1b)   RDS standby (Multi-AZ)
│
└── Kafka-Dedicated Subnet (MSK 3rd broker — created by kafka module)
    └── 10.0.50.0/24 (me-south-1a)   3rd MSK broker (AZ-A reused)
        └── Why: me-south-1 has only 2 AZs. MSK requires 3 unique
                subnet IDs. Kafka module creates this subnet.

Security Groups:
  alb-sg:      inbound 80,443 from 0.0.0.0/0
  app-sg:      inbound 8000 from alb-sg only
  rds-sg:      inbound 5432 from app-sg only
  redis-sg:    inbound 6379 from app-sg only
  kafka-sg:    inbound 9096 (SASL/TLS) from app-sg only
```

---

## 3. Data Flow Diagrams

### 3a. Vessel Pre-Arrival Notification Flow

```
Shipping Agent (TMS)
        │
        │ POST /api/v1/vessels/
        │ { imo_number, eta, draft_arrival, ... }
        │
        ▼
InputSanitizerMiddleware ──→ rejects if IMO format invalid (400)
        │
        ▼
JWT / API Key Auth ──→ rejects if unauthenticated (401)
        │
        ▼
RateLimiter (100 req/min per API key)
        │
        ▼
VesselCallCreate schema validation (Pydantic v2)
        │
        ├──→ draft_arrival > draft_max?  → 422
        ├──→ ETD before ETA?             → 422
        ├──→ IMO not 7 digits?           → 422
        └──→ ETA < 24h from now?         → 422
        │
        ▼
vessel_service.create_vessel_call()
        │
        ├── INSERT vessel_calls (SQLAlchemy async, pcs_core)
        │
        ├── Publish Kafka event ──────────────────────────────────────────┐
        │   topic: vessel.arrivals                                         │
        │   key:   imo_number                                              │
        │   value: { event_type: "VESSEL_CALL_CREATED",                   │
        │             vessel_call_id, imo_number, eta, ... }               │
        │                                                                  ▼
        │                                                     notification_consumer
        │                                                     (Kafka → SES / SMS)
        │                                                     "Vessel expected: AL-KHAFJI
        │                                                      ETA: 2026-06-15 06:00 UTC"
        │
        ├── Write audit_log (pcs_audit DB — immutable)
        │   { action: "CREATE", resource_type: "vessel_call", ... }
        │
        └── Return 201 { id, status: "EXPECTED", ... }

[15 minutes later — AIS polling job]
        │
        ▼
AIS feed (MarineTraffic API) ──→ vessel positions
        │
        ▼
ais_integration.py
        ├── GET vessel positions for all EXPECTED/AT_ANCHORAGE vessels
        ├── Update Redis cache (key: pcs:ais:position:{imo})
        │   TTL: 20 minutes (alert fires if no update in 20 min)
        ├── If ETA deviation > 30 minutes:
        │   └── Publish vessel.arrivals event { event_type: "ETA_UPDATED" }
        └── Set Prometheus gauge: pcs_last_ais_update_timestamp

[Port VTS records arrival]
        │
        ▼
PATCH /api/v1/vessels/{id}/status
        { status: "AT_ANCHORAGE", timestamp: "2026-06-15T08:22:00Z" }
        │
        ▼
Validate transition (EXPECTED → AT_ANCHORAGE ✓)
        ├── Set vessel.ata = 2026-06-15T08:22:00Z
        ├── Invalidate Redis cache (pcs:vessel:{id})
        ├── Publish vessel.arrivals { event_type: "STATUS_CHANGED" }
        └── Return 200 { status: "AT_ANCHORAGE", ata: "..." }
```

---

### 3b. Customs Clearance Flow (ZATCA Fasah)

```
Freight Forwarder
        │
        │ POST /api/v1/cargo/manifests
        │ { vessel_call_id, items: [{ container_number, hs_code, ... }] }
        │
        ▼
Pydantic validation
        ├── ISO 6346 container numbers validated
        ├── HS codes: 6–10 digits, no dots
        ├── DANGEROUS items: imdg_class + un_number required
        └── REEFER items: reefer_temp_celsius required
        │
        ▼
CargoManifest INSERT (status: SUBMITTED)
        │
        ▼
PCS acceptance logic (async background or sync)
        ├── Validate total_containers == len(items)
        └── Set status: ACCEPTED
        │
        │ [Agent calls submit endpoint]
        │
        ▼
POST /api/v1/customs/submit/{manifest_id}
        │
        ▼
Rate limit: 20 req/min per stakeholder_id
        │
        ▼
Check manifest.submission_status == ACCEPTED
        │
        ▼
Idempotency check: Redis GET pcs:zatca:ref:{manifest_id}
        ├── EXISTS → return existing reference (no duplicate)
        └── NOT EXISTS → proceed
        │
        ▼
ZATCACustomsService.get_access_token(redis)
        ├── Redis GET pcs:zatca:token
        │   ├── HIT  → return cached token
        │   └── MISS → POST /auth/token (client_credentials)
        │               Cache with TTL = expires_in - 60s
        │
        ▼
Build ZATCADeclaration from manifest + vessel_call
        { declarationType, portCode: "SADAN",
          vesselName, manifestNumber, items: [...] }
        │
        ▼
POST https://api.fasah.sa/api/v1/declarations
        (with retry: 3 attempts, exponential backoff)
        │
        ▼
Response: { referenceNumber: "SADAN-...", statusCode: "03" }
        │
        ├── Redis SET pcs:zatca:ref:{manifest_id} = reference (TTL: 30 days)
        ├── UPDATE manifest.customs_status = PENDING
        ├── Publish customs.declarations event
        ├── audit_log: { action: "CUSTOMS_SUBMIT", ... }
        └── Return 200 { zatca_reference, customs_status: "PENDING" }

[ZATCA processes the declaration — minutes to hours]
        │
        ▼
ZATCA Fasah pushes webhook callback:
        POST /api/v1/customs/webhook
        X-ZATCA-Signature: <hmac-sha256>
        { zatca_reference, status_code: "00",  ← 00 = CLEARED
          duties_assessed_sar: 4250.00 }
        │
        ▼
verify_webhook_signature(body, X-ZATCA-Signature, ZATCA_WEBHOOK_SECRET)
        │ HMAC-SHA256 constant-time compare
        │
        ▼
Map status code → ManifestCustomsStatus
        "00" → CLEARED, "01" → HELD, "02" → INSPECTION, "03" → PENDING
        │
        ▼
UPDATE manifest.customs_status = CLEARED
        │
        ▼
release_containers():
        ├── UPDATE cargo_items SET customs_status = CLEARED (where PENDING)
        └── Publish container.releases for each container
            { event_type: "CONTAINER_RELEASED", container_number, ... }
```

---

### 3c. Container Release to Consignee Flow

```
[After ZATCA CLEARED webhook received]
        │
        ▼
Kafka consumer reads container.releases
        │
        ▼
container_tracking.py:
        ├── INSERT ContainerEvent { status: CUSTOMS_CLEARED, event_time }
        └── Invalidate Redis cache (pcs:container:{number})

[Freight forwarder pays duties, obtains release order]
        │
        ▼
OPERATOR records status:
        POST /api/v1/containers/{number}/status
        { status: "AVAILABLE_FOR_PICKUP",
          location: "Block C, Row 14, Tier 2" }
        │
        ▼
Validate transition (CUSTOMS_CLEARED → AVAILABLE_FOR_PICKUP ✓)
        ├── INSERT ContainerEvent
        ├── Publish container.releases event
        ├── Invalidate Redis container cache
        └── notification_consumer: trigger pickup SMS via Unifonic
            → consignee receives: "Container TCKU3953430 ready for pickup
                                   at Block C, Row 14. Release order: ..."

[Trucking company polls for available containers]
        │
        ▼
GET /api/v1/containers/available?page=1&size=50
        │ Returns containers with status = AVAILABLE_FOR_PICKUP
        │ Cached 120s in Redis
        │
        ▼
Truck arrives at gate. Gate operator records gate-out:
        POST /api/v1/containers/TCKU3953430/status
        { status: "GATE_OUT", location: "Gate 3 — Exit",
          notes: "Truck plate: ABC-1234, Driver: Mohamed Al-Rashidi" }
        │
        ▼
INSERT ContainerEvent { status: GATE_OUT }
        │
        ▼
[Optional] Freight forwarder confirms delivery:
        POST /api/v1/containers/TCKU3953430/status
        { status: "DELIVERED" }
        │
Full lifecycle complete:
MANIFESTED → DISCHARGED → YARD_IN → CUSTOMS_CLEARED
→ AVAILABLE_FOR_PICKUP → GATE_OUT → DELIVERED
```

---

## 4. AWS Infrastructure Diagram (Terraform)

```
Region: me-south-1 (Bahrain)
Account: <ACCOUNT_ID>
State:   s3://pcs-terraform-state-<ACCOUNT_ID>/terraform.tfstate
Lock:    dynamodb://pcs-terraform-state-lock

Terraform module dependency graph:
    vpc ──→ rds
     │  ──→ redis
     └──→ kafka

┌─────────────────────────────── vpc module ─────────────────────────────────┐
│                                                                             │
│  Internet Gateway                                                           │
│  NAT Gateway (AZ-A, Elastic IP)  ← AIS + ZATCA outbound via this IP       │
│                                                                             │
│  Route Tables:                                                              │
│  • public-rt:   0.0.0.0/0 → Internet Gateway                              │
│  • private-rt:  0.0.0.0/0 → NAT Gateway                                   │
│  • database-rt: local only (no internet route)                             │
│                                                                             │
│  Subnets: 6 (public×2, private×2, database×2)                             │
│  Security Groups: alb-sg, app-sg, rds-sg, redis-sg, kafka-sg              │
└─────────────────────────────────────────────────────────────────────────────┘

┌──────────────────────── rds module ─────────────────────────────────────────┐
│                                                                             │
│  aws_db_instance "pcs-postgres"                                            │
│    engine:             postgres 16                                          │
│    instance_class:     db.t3.large                                         │
│    multi_az:           true                                                 │
│    storage_encrypted:  true (KMS)                                          │
│    deletion_protection: true ← must set false before destroy               │
│    manage_master_user_password: true (Secrets Manager rotation)            │
│    parameter_group: max_connections=500, log_min_duration=1000ms           │
│                                                                             │
│  CloudWatch Alarms:                                                         │
│    • CPUUtilization > 80%                                                   │
│    • FreeStorageSpace < 20 GB                                               │
│    • DatabaseConnections > 400                                              │
│    • ReplicaLag > 30s                                                       │
│                                                                             │
│  Databases (created post-deploy via rds/init.sql):                         │
│    pcs_core  — transactional data (vessels, cargo, users)                  │
│    pcs_audit — immutable audit log, INSERT-only role                        │
└─────────────────────────────────────────────────────────────────────────────┘

┌──────────────────────── redis module ──────────────────────────────────────┐
│                                                                             │
│  aws_elasticache_cluster "pcs-redis"                                       │
│    node_type:         cache.t3.medium                                       │
│    num_cache_nodes:   1 (+ read replica in production)                     │
│    at_rest_encryption_enabled: true                                         │
│    transit_encryption_enabled: true                                         │
│    auth_token:        from Secrets Manager                                  │
└─────────────────────────────────────────────────────────────────────────────┘

┌──────────────────────── kafka module ──────────────────────────────────────┐
│                                                                             │
│  aws_msk_cluster "pcs-kafka"                                               │
│    kafka_version:     3.6.0                                                 │
│    number_of_broker_nodes: 3                                               │
│    broker_node_instance_type: kafka.m5.large                               │
│    client_authentication: SASL/SCRAM-512                                   │
│    encryption_in_transit: TLS (port 9096)                                  │
│    plaintext:         DISABLED                                              │
│                                                                             │
│  aws_secretsmanager_secret "AmazonMSK_pcs-kafka-credentials"               │
│    ← Secret name MUST start with AmazonMSK_ (MSK hard requirement)         │
│    ← Customer-managed KMS key required (AWS MSK rejects default SM key)    │
│                                                                             │
│  aws_msk_configuration:                                                    │
│    auto.create.topics.enable = false                                        │
│    default.replication.factor = 3                                           │
│    min.insync.replicas = 2                                                  │
│                                                                             │
│  Extra subnet (10.0.50.0/24, AZ-A):                                        │
│    Created by this module for 3rd broker.                                   │
│    me-south-1 has 2 AZs; MSK requires 3 distinct subnet IDs.              │
│                                                                             │
│  CloudWatch Alarms:                                                         │
│    • UnderReplicatedPartitions > 0  → critical                             │
│    • OfflinePartitionsCount > 0     → critical                             │
│    • KafkaDataLogsDiskUsed > 70%    → warning                              │
│    • EstimatedTimeToDrainKafkaData  → consumer lag > 60s                   │
└─────────────────────────────────────────────────────────────────────────────┘

Kafka Topic Retention (compliance-driven):
┌─────────────────────────┬────────────┬───────────┬────────────────────────┐
│ Topic                   │ Partitions │ Retention │ Compliance Driver      │
├─────────────────────────┼────────────┼───────────┼────────────────────────┤
│ vessel.arrivals         │ 12         │  7 days   │ MAWANI port regs       │
│ cargo.manifests         │ 24         │ 14 days   │ Saudi Customs law      │
│ customs.declarations    │  8         │ 30 days   │ ZATCA audit req        │
│ container.releases      │  8         │  7 days   │ Dispute resolution     │
│ gate.events             │ 12         │  3 days   │ Port security          │
│ system.alerts           │  4         │  3 days   │ Post-incident review   │
└─────────────────────────┴────────────┴───────────┴────────────────────────┘
```

---

## 5. Security Architecture

```
┌─────────────────────── Defence in Depth ────────────────────────────────────┐
│                                                                             │
│  Layer 1: Network                                                           │
│  ─────────────────────────────────────────────────────────────────────────  │
│  • WAF on ALB: OWASP core rule set, rate-based rules                       │
│  • Security groups: strict least-privilege (no 0.0.0.0/0 on internal SGs) │
│  • Private subnets: app servers have no direct internet inbound            │
│  • NAT Gateway: single egress point (whitelisted by ZATCA + AIS)          │
│  • All inter-service traffic encrypted (RDS SSL, Redis TLS, Kafka SASL)   │
│                                                                             │
│  Layer 2: Application Middleware (executed in order)                       │
│  ─────────────────────────────────────────────────────────────────────────  │
│  1. SlowAPIMiddleware   — rate limiting (5/60/100/20 per endpoint class)   │
│  2. CORSMiddleware      — explicit origin + method allowlist               │
│  3. SecurityHeadersMiddleware — HSTS, CSP, X-Frame-Options, nosniff, ...  │
│  4. InputSanitizerMiddleware  — SQL injection patterns, ISO 6346/IMO fmt   │
│  5. RequestIDMiddleware — X-Request-ID for full request tracing            │
│  6. Pydantic validation — schema-level input sanitization                  │
│  7. JWT / API Key auth  — every route except /health probes               │
│  8. RBAC                — role-based endpoint access (AGENT/OPERATOR/...)  │
│                                                                             │
│  Layer 3: Authentication                                                   │
│  ─────────────────────────────────────────────────────────────────────────  │
│  JWT (HMAC-SHA256):                                                         │
│    access token:  60 min TTL, carries user_id + role + stakeholder_id     │
│    refresh token: 7 day TTL, carries only user_id                         │
│    jti blacklist: Redis SET per JTI on logout (bounded TTL)               │
│    type claim:    prevents access token used as refresh token              │
│                                                                             │
│  API Key:                                                                   │
│    prefix:  pcs_ (64 hex chars)                                            │
│    storage: SHA-256 hash in Redis (plain key never stored)                │
│    TTL:     1 year, Redis key auto-expires                                 │
│                                                                             │
│  Account lockout: 5 failures → 15 min lockout (Redis-backed per username) │
│                                                                             │
│  Layer 4: Audit Log (Immutable)                                            │
│  ─────────────────────────────────────────────────────────────────────────  │
│  pcs_audit DB (separate RDS database):                                     │
│                                                                             │
│  Guard A: PostgreSQL trigger                                                │
│    CREATE TRIGGER trg_audit_events_immutable                               │
│    BEFORE UPDATE OR DELETE ON audit_events                                 │
│    → RAISE EXCEPTION 'Audit records are immutable'                        │
│                                                                             │
│  Guard B: INSERT-only DB role                                               │
│    GRANT INSERT ON audit_events TO pcs_audit_writer;                       │
│    (UPDATE, DELETE, TRUNCATE not granted)                                  │
│                                                                             │
│  Guard C: SQLAlchemy ORM event listener                                    │
│    @event.listens_for(AuditEvent, "before_update")                         │
│    → raise RuntimeError("Immutable audit record")                         │
│                                                                             │
│  Guard D: Row Level Security                                                │
│    pcs_audit_writer policy: INSERT only, no SELECT/UPDATE/DELETE           │
│                                                                             │
│  Layer 5: Secrets Management                                               │
│  ─────────────────────────────────────────────────────────────────────────  │
│  All secrets in AWS Secrets Manager (never in env files or code):          │
│                                                                             │
│  Secret path                           Rotation                            │
│  ─────────────────────────────────────────────────────────────────────────  │
│  pcs/production/database-url           30 days (Lambda auto-rotation)     │
│  pcs/production/jwt-secret-key         90 days (dual-key, no disruption)  │
│  pcs/production/zatca-credentials      180 days (manual + CloudWatch alert)│
│  AmazonMSK_pcs-kafka-credentials       90 days (Lambda)                   │
│  pcs/production/zatca-webhook-secret   On ZATCA request                   │
│                                                                             │
│  JWT rotation strategy (zero session disruption):                          │
│    SECRET_KEY          → signs new tokens                                  │
│    SECRET_KEY_PREVIOUS → still verifies old tokens (7-day refresh TTL)    │
│    After 7 days: SECRET_KEY_PREVIOUS cleared, rotation complete            │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## 6. CI/CD Pipeline Architecture

```
Developer push
      │
      ▼
GitHub Actions Trigger
      │
      ├── Push to any branch ──→ [1. Lint & Test]
      │                               │
      │                               ├── ruff check backend/
      │                               ├── pytest --cov-fail-under=80
      │                               └── npm run lint (frontend)
      │
      └── Push to main ──→ [1. Lint & Test]
                                  │ (passes)
                                  ▼
                          [2. Build & Push to ECR]
                                  │
                                  ├── docker build backend/
                                  ├── docker push ECR :sha + :latest
                                  ├── aws ecr start-image-scan
                                  ├── aws ecr wait image-scan-complete
                                  └── Fail if CRITICAL CVEs found
                                        │ (clean)
                                        ▼
                              [3. Deploy to Staging]  ← auto
                                        │
                                        ├── aws eks update-kubeconfig --staging
                                        ├── kubectl set image deployment/pcs-api ...
                                        ├── kubectl rollout status --timeout=5m
                                        └── curl staging/health (retry 6×, 10s gap)
                                              │ (smoke test passes)
                                              ▼
                                    [4. Manual Approval]
                                    GitHub Environment: "production"
                                    Required reviewers: ops-team
                                              │ (approved)
                                              ▼
                                    [5. Deploy to Production]  ← gated
                                              │
                                              ├── kubectl set image
                                              ├── kubectl rollout status --timeout=5m
                                              ├── curl production/health (retry 6×)
                                              │   └── FAIL → auto kubectl rollout undo
                                              └── Slack notification (success/failure)

Rollback (workflow_dispatch, manual trigger):
      │
      ├── Requires approval (production environment gate still active)
      ├── kubectl rollout undo deployment/pcs-api
      ├── kubectl rollout status --timeout=5m
      ├── curl production/health
      └── Slack: "⏪ Rollback complete — reason: {input}"

Concurrency:
  group: ${{ github.workflow }}-${{ github.ref }}
  cancel-in-progress: true
  (prevents older commit deploying over a faster newer one)
```

---

## 7. Monitoring Architecture

```
Metrics collection (15-second scrape interval):

  pcs-api pods ──[pod annotations: prometheus.io/scrape=true]──→ Prometheus
                                                                       │
  Custom metrics exposed at /metrics:                                  │
  ┌────────────────────────────────────────────────────────────┐       │
  │ pcs_vessel_calls_total{status, vessel_type, agent}         │───→   │
  │ pcs_active_vessel_calls{status}                            │       │
  │ pcs_container_status_changes_total{from_status, to_status} │       │
  │ pcs_ais_updates_total{result}                              │       │
  │ pcs_last_ais_update_timestamp                              │       │
  │ pcs_zatca_submissions_total{result}                        │       │
  │ pcs_customs_pending_count                                  │       │
  │ pcs_db_pool_available_connections                          │       │
  └────────────────────────────────────────────────────────────┘       │
                                                                       │
  kube-state-metrics: Deployment replicas, HPA state ────────────→    │
  node-exporter:      CPU, memory, disk per EKS node ─────────────→   │
  kafka-exporter:     Consumer lag, topic metrics ─────────────────→  │
                                                                       │
                                                              Prometheus
                                                              30-day retention
                                                              50 GB gp2
                                                                       │
                                             ┌─────────────────────────┤
                                             │                         │
                                             ▼                         ▼
                                         Grafana                 AlertManager
                                         11 panels               12 alert rules
                                         30s refresh              │
                                                                   ├── Slack #pcs-alerts
                                                                   │   (CRITICAL: 1h repeat)
                                                                   │   (WARNING:  4h repeat)
                                                                   └── PagerDuty (Week 9)

Alert escalation ladder:
  WARNING  → Slack notification → on-call engineer reviews
  CRITICAL → Slack + PagerDuty page → 15-minute response SLA
  (PCSAPIDown, DatabaseConnectionPoolExhausted, KafkaConsumerLagCritical)
```

---

*See `CLAUDE.md` for operational context and first-time setup sequence.*  
*See `docs/API_DOCUMENTATION.md` for the full REST API reference.*
