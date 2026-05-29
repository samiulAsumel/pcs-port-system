# JWT Secret Key Rotation Strategy

## The core problem

JWT tokens are signed with `SECRET_KEY`. Rotating the key instantly invalidates
every active session — all logged-in shipping agents, customs officers, and
operators are logged out simultaneously, which is unacceptable for a 24/7 port.

## Solution: dual-key verification window

### How it works

```
Time ──────────────────────────────────────────────────────────────►

  Day 0      Day 30      Day 30+60min   Day 37
  │           │           │              │
  KEY_A       │ROTATE     │              │
  signs all   │           │              │
  tokens      ▼           │              ▼
              KEY_B signs │ KEY_A expired│ All tokens
              new tokens  │ (1hr TTL)    │ signed by KEY_A
              KEY_A still │              │ have also expired
              verifies old│              │ (7-day refresh TTL)
              tokens       │              │ KEY_A fully retired
```

### Implementation

**In `app/config.py`:**
```python
SECRET_KEY:          str   # current signing key
SECRET_KEY_PREVIOUS: str = ""  # previous key, accepted for verification only
```

**In `app/auth/jwt_handler.py` — `verify_token()`:**
```python
def verify_token(token: str) -> dict:
    for key in [settings.SECRET_KEY, settings.SECRET_KEY_PREVIOUS]:
        if not key:
            continue
        try:
            return jwt.decode(token, key, algorithms=[settings.ALGORITHM])
        except ExpiredSignatureError:
            raise  # expired is expired regardless of which key signed it
        except JWTError:
            continue  # try the next key
    # Both keys failed
    raise HTTPException(status_code=401, detail={"error": "token_invalid"})
```

This means:
- New tokens are signed with `SECRET_KEY` (current).
- Old tokens signed with `SECRET_KEY_PREVIOUS` (previous) still verify.
- After `max(ACCESS_TOKEN_EXPIRE_MINUTES, REFRESH_TOKEN_EXPIRE_DAYS * 24 * 60)`
  minutes, all tokens signed with the old key have naturally expired.
- At that point, `SECRET_KEY_PREVIOUS` can be cleared.

### Rotation procedure

**Step 1 — Generate new key:**
```bash
NEW_KEY=$(openssl rand -hex 32)
```

**Step 2 — Update AWS Secrets Manager (two updates in sequence):**
```bash
# Move current → previous
CURRENT=$(aws secretsmanager get-secret-value \
  --secret-id pcs/production/jwt-secret-key \
  --query SecretString --output text | jq -r .SECRET_KEY)

aws secretsmanager put-secret-value \
  --secret-id pcs/production/jwt-secret-key \
  --secret-string "{\"SECRET_KEY\": \"$NEW_KEY\", \"SECRET_KEY_PREVIOUS\": \"$CURRENT\"}"
```

**Step 3 — Rolling pod restart** (Kubernetes picks up the new secret):
```bash
kubectl rollout restart deployment/pcs-api -n pcs-production
kubectl rollout status deployment/pcs-api -n pcs-production --timeout=5m
```

**Step 4 — Wait for old tokens to expire** (7 days for refresh tokens).

**Step 5 — Clear the previous key:**
```bash
aws secretsmanager put-secret-value \
  --secret-id pcs/production/jwt-secret-key \
  --secret-string "{\"SECRET_KEY\": \"$NEW_KEY\", \"SECRET_KEY_PREVIOUS\": \"\"}"
kubectl rollout restart deployment/pcs-api -n pcs-production
```

### Automation

Add a CloudWatch EventBridge rule to trigger a Lambda that executes Steps 1–3
on a 90-day schedule.  Steps 4–5 can be a separate Lambda triggered 7 days later
via a Step Functions state machine.

---

## ZATCA API credentials rotation

ZATCA does not currently support automatic credential rotation via API.
The manual process:

1. Log in to ZATCA Fasah supplier portal (https://supplier.fasah.sa).
2. Generate new client credentials under Settings → API Access.
3. Update AWS Secrets Manager:
   ```bash
   aws secretsmanager put-secret-value \
     --secret-id pcs/production/zatca-credentials \
     --secret-string '{
       "ZATCA_CLIENT_ID":     "<new-id>",
       "ZATCA_CLIENT_SECRET": "<new-secret>"
     }'
   ```
4. The ZATCA OAuth2 access token is cached in Redis under `pcs:zatca:token`.
   Delete it to force an immediate re-authentication:
   ```bash
   kubectl exec -n pcs-production deploy/pcs-api -- \
     redis-cli -u "$REDIS_URL" DEL pcs:zatca:token
   ```
5. Revoke the old credentials in the Fasah portal.

**CloudWatch alarm**: alert if the age of `pcs/production/zatca-credentials`
exceeds 180 days (Fasah recommends quarterly rotation).

---

## Secret ARNs (fill in after infrastructure apply)

| Secret                          | Path in Secrets Manager                  | Rotation         |
|---------------------------------|------------------------------------------|------------------|
| RDS app user password           | `pcs/production/database-url`            | 30 days (Lambda) |
| JWT signing key                 | `pcs/production/jwt-secret-key`          | 90 days (manual) |
| ZATCA client credentials        | `pcs/production/zatca-credentials`       | 180 days (manual)|
| Kafka SCRAM credentials         | `AmazonMSK_pcs-kafka-credentials`        | 90 days (Lambda) |
| ZATCA webhook shared secret     | `pcs/production/zatca-webhook-secret`    | On ZATCA request |
