# PCS Redis Module — ElastiCache Redis 7.2

**Region:** me-south-1 (Bahrain) | **Topology:** 1 Primary + 1 Replica (Multi-AZ) | **TLS:** Required

Redis is the real-time data layer for the Port Community System. It sits between the FastAPI backend and the PostgreSQL database, serving hot data in under 1 millisecond. Without it, every API call for a vessel position or container status would hit the database — which cannot sustain 500 concurrent stakeholder connections during a busy vessel arrival.

---

## Key Namespaces

All PCS cache keys follow the pattern `pcs:{resource}:{identifier}`. The `pcs:` prefix namespaces the keys so that if this Redis instance is ever shared with another application, keys never collide.

---

### `pcs:vessel:{imo_number}`

**TTL: 300 seconds (5 minutes)**

```
Key:    pcs:vessel:9876543
Value:  {
          "imo": "9876543",
          "name": "MSC BAHRAIN",
          "flag": "PA",
          "vessel_type": "CONTAINER",
          "status": "AT_ANCHOR",
          "position": { "lat": 26.3927, "lon": 50.1948 },
          "eta": "2024-03-15T06:00:00Z",
          "last_ais_update": "2024-03-14T22:47:00Z"
        }
```

**What it caches:** Full vessel details from the AIS (Automatic Identification System) feed, merged with PCS voyage record from PostgreSQL. This is the most-read key in the system — every stakeholder portal polls it for their vessels.

**Why 5 minutes:** AIS updates arrive every 2–10 minutes at sea. A 5-minute TTL means the portal always shows data no more than 5 minutes old, which matches AIS freshness. The AIS consumer service (Week 7) refreshes this key every time a new position message arrives, often before the TTL expires.

**FastAPI usage:**
```python
VESSEL_TTL = 300

async def get_vessel(imo: str) -> dict:
    key = f"pcs:vessel:{imo}"
    cached = await redis.get(key)
    if cached:
        return json.loads(cached)
    vessel = await db.fetch_vessel(imo)       # PostgreSQL
    await redis.setex(key, VESSEL_TTL, json.dumps(vessel))
    return vessel
```

---

### `pcs:container:{container_id}`

**TTL: 120 seconds (2 minutes)**

```
Key:    pcs:container:MSCU1234567
Value:  {
          "container_id": "MSCU1234567",
          "size": "20FT",
          "type": "DRY",
          "status": "DISCHARGED",
          "location": "YARD-A-ROW-12-BAY-04",
          "vessel_imo": "9876543",
          "customs_status": "CLEARED",
          "release_order": "RO-20240315-0042"
        }
```

**What it caches:** Real-time container status including yard location, customs clearance status, and release order number. Freight forwarders and shipping agents refresh this page constantly to know when their cargo is cleared.

**Why 2 minutes:** Container statuses change frequently during vessel discharge (every few minutes as cranes unload). A 2-minute TTL balances cache freshness against database load. The terminal system pushes updates via Kafka (`container.releases` topic) which triggers a cache invalidation — the TTL is the fallback if the Kafka consumer misses an event.

**FastAPI usage:**
```python
CONTAINER_TTL = 120

async def get_container_status(container_id: str) -> dict:
    key = f"pcs:container:{container_id}"
    cached = await redis.get(key)
    if cached:
        return json.loads(cached)
    container = await db.fetch_container(container_id)
    await redis.setex(key, CONTAINER_TTL, json.dumps(container))
    return container

async def invalidate_container(container_id: str):
    # Called by Kafka consumer when container.releases event arrives
    await redis.delete(f"pcs:container:{container_id}")
```

---

### `pcs:berth:schedule`

**TTL: 60 seconds (1 minute)**

```
Key:    pcs:berth:schedule
Value:  {
          "generated_at": "2024-03-14T22:50:00Z",
          "berths": [
            {
              "berth_id": "B-01",
              "vessel_imo": "9876543",
              "vessel_name": "MSC BAHRAIN",
              "eta": "2024-03-15T06:00:00Z",
              "etd": "2024-03-16T18:00:00Z",
              "status": "CONFIRMED"
            },
            {
              "berth_id": "B-02",
              "vessel_imo": null,
              "status": "AVAILABLE"
            }
          ]
        }
```

**What it caches:** The complete live berth allocation plan for the port. This is a single shared key — not per-vessel — because the entire schedule is usually displayed together in the port authority dashboard and the vessel traffic service.

**Why 1 minute:** The berth schedule changes when vessels arrive, depart, or reschedule. Port planners update it manually and expect near-real-time visibility. The 60-second TTL ensures the dashboard reflects changes within one minute. This is the most aggressively refreshed key because berth conflicts (two vessels assigned the same berth) are operationally dangerous.

**FastAPI usage:**
```python
BERTH_TTL = 60

async def get_berth_schedule() -> dict:
    key = "pcs:berth:schedule"
    cached = await redis.get(key)
    if cached:
        return json.loads(cached)
    schedule = await db.fetch_berth_schedule()  # Expensive JOIN query
    await redis.setex(key, BERTH_TTL, json.dumps(schedule))
    return schedule

async def invalidate_berth_schedule():
    # Called whenever a berth assignment is created/updated/deleted
    await redis.delete("pcs:berth:schedule")
```

---

### `pcs:user:session:{token}`

**TTL: 3600 seconds (1 hour)**

```
Key:    pcs:user:session:eyJhbGciOiJIUzI1NiJ9...
Value:  {
          "user_id": "usr_8f4a2b9c",
          "stakeholder_type": "FREIGHT_FORWARDER",
          "company": "Al-Rashid Logistics",
          "permissions": ["cargo.read", "manifest.submit", "release.request"],
          "port_code": "SAJUB",
          "issued_at": "2024-03-14T22:00:00Z",
          "expires_at": "2024-03-14T23:00:00Z"
        }
```

**What it caches:** Validated JWT session data for logged-in stakeholders. FastAPI checks this key on every authenticated API call instead of re-querying the users table and re-validating the JWT signature for each request.

**Why 1 hour:** Matches the JWT expiry time. The key and the JWT expire together — there is no risk of a revoked token still being valid in cache because the session is deleted on logout (`DEL pcs:user:session:{token}`). On logout, the token is also added to a `pcs:revoked:tokens` set so other instances do not serve it from their local JWT verification.

**FastAPI usage:**
```python
SESSION_TTL = 3600

async def validate_session(token: str) -> dict | None:
    key = f"pcs:user:session:{token}"
    cached = await redis.get(key)
    if cached:
        # Slide the expiry window — active users stay logged in
        await redis.expire(key, SESSION_TTL)
        return json.loads(cached)
    # Cache miss: validate JWT, load user from DB, then cache
    user = await auth.validate_jwt_and_load_user(token)
    if user:
        await redis.setex(key, SESSION_TTL, json.dumps(user))
    return user

async def logout(token: str):
    await redis.delete(f"pcs:user:session:{token}")
```

---

## Full Key Namespace Reference

| Key Pattern | TTL | Type | Invalidated By |
|---|---|---|---|
| `pcs:vessel:{imo}` | 300s | String (JSON) | AIS consumer on new position |
| `pcs:container:{id}` | 120s | String (JSON) | Kafka `container.releases` consumer |
| `pcs:berth:schedule` | 60s | String (JSON) | Any berth assignment change |
| `pcs:user:session:{token}` | 3600s | String (JSON) | Logout, token expiry |
| `pcs:rate:{ip}:{endpoint}` | 60s | String (counter) | TTL expiry only |
| `pcs:revoked:tokens` | — | Set | Never expired — cleaned weekly by cron |

---

## How to Deploy

```bash
# 1. Navigate to this directory
cd infrastructure/redis

# 2. Fill in the VPC values in terraform.tfvars
#    Get them from the VPC module:
cd ../vpc && terraform output private_subnet_ids && terraform output redis_sg_id
cd ../redis

# 3. Edit terraform.tfvars with the actual subnet IDs and SG ID

# 4. Initialise and deploy
terraform init
terraform plan  -var-file="terraform.tfvars"
terraform apply -var-file="terraform.tfvars"
```

Deployment takes approximately **5–8 minutes**. ElastiCache provisions both nodes before returning.

---

## Retrieving the Auth Token After Deploy

```bash
# Get the secret ARN
SECRET_ARN=$(terraform output -raw redis_auth_token_secret_arn)

# Retrieve the auth token
aws secretsmanager get-secret-value \
  --secret-id "$SECRET_ARN" \
  --region me-south-1 \
  --query SecretString \
  --output text | python3 -m json.tool
```

The output will be:
```json
{
  "auth_token": "aBcDeFgH...",
  "endpoint":   "pcs-redis.xxxxx.cache.amazonaws.com",
  "port":       6379
}
```

Set these as environment variables or store in your application's Secrets Manager path before deploying the FastAPI backend.

---

## Verifying the Deployment

```bash
REDIS_ENDPOINT=$(terraform output -raw redis_endpoint)

# Connect and ping (requires redis-cli with TLS support)
redis-cli -h "$REDIS_ENDPOINT" -p 6379 \
  --tls \
  --no-auth-warning \
  -a "<auth_token>" \
  PING
# Expected: PONG

# Check replication status
redis-cli -h "$REDIS_ENDPOINT" -p 6379 \
  --tls --no-auth-warning -a "<auth_token>" \
  INFO replication
# Look for: role:master, connected_slaves:1, slave0:...state=online
```

---

## How to Destroy Safely

> Only destroy staging/development environments. Never destroy production without a full backup and written approval.

```bash
# Remove lifecycle prevent_destroy first (edit main.tf), then:
terraform destroy -var-file="terraform.tfvars"
```

The auth token secret has a 7-day recovery window — it is not immediately deleted.

---

## Files in This Module

```
infrastructure/redis/
├── main.tf            # ElastiCache resources, Secrets Manager, CloudWatch alarms
├── variables.tf       # Input variable definitions
├── outputs.tf         # Endpoint, port, secret ARN for FastAPI config
├── terraform.tfvars   # Production values
└── README.md          # This file
```
