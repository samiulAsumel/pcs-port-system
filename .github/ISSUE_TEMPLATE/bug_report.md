---
name: Bug Report
about: Report a defect in PCS API, infrastructure, or UI
title: "fix(<scope>): <short description>"
labels: ["bug", "needs-triage"]
assignees: []
---

## Environment

| Field | Value |
|---|---|
| Environment | Production / Staging / Local |
| PCS Version | v1.x.x |
| Affected component | API / Kafka / Terraform / K8s / Frontend |
| First seen | YYYY-MM-DD HH:MM UTC |

## Description

<!-- Clear description of the bug. What did you expect? What happened instead? -->

## Steps to Reproduce

```bash
# Paste the exact API call or steps that reproduce the issue
curl -X POST https://staging-api.pcs.portauthority.sa/api/v1/vessels/ \
  -H "X-API-Key: pcs_..." \
  -d '{ ... }'
```

## Actual Behaviour

```json
{
  "error": "...",
  "message": "..."
}
```

## Expected Behaviour

<!-- What should have happened? -->

## Port Operations Impact

- [ ] Vessel calls cannot be submitted (blocks new arrivals)
- [ ] Cargo manifests cannot be submitted (blocks customs clearance)
- [ ] ZATCA submission failing (customs delays for live cargo)
- [ ] Container tracking unavailable (blocks freight forwarder operations)
- [ ] No immediate operational impact

**Severity:** Critical (operations blocked) / High / Medium / Low

## Logs / Request ID

```
X-Request-ID: <from response header>
CloudWatch Log Stream: <if applicable>
```

## Additional Context

<!-- Screenshots, related issues, recent deployments that may have caused this -->
