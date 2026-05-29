## Description

<!-- What does this PR do? Link to the related issue: Closes #123 -->

## Type of Change

- [ ] `feat` — new feature
- [ ] `fix` — bug fix
- [ ] `security` — security improvement
- [ ] `perf` — performance improvement
- [ ] `refactor` — code refactor (no feature/bug change)
- [ ] `test` — test additions or corrections
- [ ] `docs` — documentation only
- [ ] `infra` — Terraform / Kubernetes / CI changes
- [ ] `chore` — dependency updates, config changes

## Port Operations Impact

<!-- Does this change affect live vessel operations, customs clearance timelines, or
     stakeholder-facing functionality? If yes, describe the impact and any
     coordination required with the Port Authority. -->

- [ ] No impact on live operations
- [ ] Requires notification to shipping line agents: ___
- [ ] Requires coordination with ZATCA integration team
- [ ] Requires port operator downtime window: ___

## Testing Done

```
# Paste the test run output here
pytest backend/ --cov=backend --cov-report=term-missing -v
```

**Coverage:** ___% (must be ≥ 80%)

**Manual tests performed:**
- [ ] Tested locally with `docker compose up`
- [ ] Verified in staging environment
- [ ] Tested with realistic Saudi port data (vessel IMO, container ISO 6346)

## Checklist

**Code quality:**
- [ ] `ruff check backend/` passes with zero warnings
- [ ] `npm run lint` passes (if frontend changes)
- [ ] No hardcoded secrets, credentials, or environment-specific values
- [ ] No `print()` statements — structlog used throughout
- [ ] Type annotations present on all new public functions

**Database:**
- [ ] Alembic migration created if models changed (`alembic revision --autogenerate`)
- [ ] Migration is reversible (`downgrade()` implemented)
- [ ] No raw SQL f-strings — SQLAlchemy parameterized queries only

**API contract:**
- [ ] `docs/API_DOCUMENTATION.md` updated if endpoint changed
- [ ] `.env.example` updated if new environment variable added
- [ ] `k8s/configmap.yaml` or `k8s/secret.yaml` updated if K8s config changed

**Security (required for auth/audit/ZATCA changes):**
- [ ] Audit log call added for any new sensitive operation
- [ ] Rate limit applied if new public-facing endpoint added
- [ ] No sensitive data (passwords, tokens, IMO numbers) in structured log fields
