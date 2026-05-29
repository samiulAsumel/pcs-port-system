# Contributing to PCS — Port Community System

Thank you for your interest in contributing. PCS is a live port operations system, so changes have real-world consequences. Please read this guide fully before opening a PR.

## Table of Contents

1. [Development Setup](#1-development-setup)
2. [Project Structure](#2-project-structure)
3. [Code Style Guide](#3-code-style-guide)
4. [Testing Requirements](#4-testing-requirements)
5. [Pull Request Process](#5-pull-request-process)
6. [Port Domain Knowledge](#6-port-domain-knowledge)
7. [Environment Variables](#7-environment-variables)

---

## 1. Development Setup

### Prerequisites

| Tool | Minimum Version | Install |
|---|---|---|
| Docker | 24.x | https://docs.docker.com/get-docker/ |
| Docker Compose | 2.x | (bundled with Docker Desktop) |
| Python | 3.12 | https://python.org |
| Node.js | 20.x LTS | https://nodejs.org |
| Git | 2.40 | https://git-scm.com |

### First-Time Setup

```bash
# 1. Fork and clone
git clone https://github.com/<samiulAsumel>/pcs-port-system.git
cd pcs-port-system

# 2. Configure environment files
cp .env.example .env
cp backend/.env.example backend/.env
# Edit both files — default values work for local dev

# 3. Start the full stack
docker compose up --build -d

# 4. Run database migrations
docker compose exec pcs-api alembic upgrade head

# 5. Load development seed data
docker compose exec pcs-api python scripts/seed_dev_data.py

# 6. Verify everything is healthy
curl http://localhost:8000/health/ready
```

### Python Backend Development

```bash
cd backend

# Create virtual environment (use the same Python version as the Docker image)
python3.12 -m venv .venv
source .venv/bin/activate

# Install all dependencies including dev tools
pip install -r requirements.txt
pip install -r requirements-dev.txt   # ruff, pytest, pytest-cov, pytest-asyncio

# Run the app locally (requires PostgreSQL/Redis/Kafka running via Docker)
uvicorn app.main:app --reload --host 0.0.0.0 --port 8001
```

### React Frontend Development

```bash
cd frontend
npm ci
npm run dev     # Vite dev server on http://localhost:3000
npm run lint    # ESLint
npm run build   # Production build
```

---

## 2. Project Structure

```
backend/app/
├── main.py             # FastAPI app factory — middleware registration order matters
├── config.py           # Pydantic settings — add new env vars here first
├── audit.py            # Immutable audit log — never modify existing schema
├── rate_limiting.py    # slowapi limiter — adjust limits carefully (affects all clients)
├── metrics.py          # Prometheus — add new metrics, never rename existing ones
├── middleware/
│   ├── security_headers.py   # HTTP headers — production-only HSTS
│   └── input_sanitizer.py    # SQL injection + format enforcement
├── routers/            # One file per domain: auth, vessels, cargo, containers, customs
├── models/             # SQLAlchemy ORM — changes require Alembic migration
├── schemas/            # Pydantic schemas — request/response contracts
├── services/           # Business logic — keep routers thin
│   ├── ais_integration.py
│   └── zatca_integration.py
└── tasks/              # Kafka consumers
```

---

## 3. Code Style Guide

### Python (Backend)

**Formatter / Linter:** `ruff` (replaces black + isort + flake8)

```bash
ruff check backend/          # lint
ruff format backend/         # format
ruff check --fix backend/    # auto-fix safe issues
```

**Configuration:** `pyproject.toml` at the repo root.

Key rules enforced:
- PEP 8 line length: 100 characters
- Type annotations required on all public functions
- `from __future__ import annotations` in every module
- No `print()` statements — use `structlog.get_logger(__name__)`
- No hardcoded strings for environment values — always `settings.<FIELD>`
- SQL queries via SQLAlchemy ORM only — never raw f-string SQL

**Naming conventions:**
```python
# Functions and variables: snake_case
async def get_vessel_call(vessel_call_id: uuid.UUID) -> VesselCallResponse: ...

# Classes: PascalCase
class VesselCallService: ...

# Constants: SCREAMING_SNAKE
_LOCKOUT_MAX_ATTEMPTS = 5

# Private module-level helpers: _prefixed
async def _client_ip(request: Request) -> str: ...
```

**Async rules:**
- All DB operations must be `async` (we use asyncpg)
- All HTTP calls must use `httpx.AsyncClient`
- Never call `time.sleep()` — use `asyncio.sleep()`
- Never block the event loop with CPU-intensive work — offload to a thread pool

**Comment policy:** Comments explain *why*, never *what*. Well-named identifiers explain what.

```python
# Good: explains a non-obvious constraint
# ZATCA rejects secrets not prefixed AmazonMSK_ — hard MSK requirement
secret_name = f"AmazonMSK_{cluster_name}"

# Bad: restates the code
# Get the user from the database
user = await db.get(User, user_id)
```

### JavaScript / TypeScript (Frontend)

**Linter:** ESLint with the Airbnb + React + TypeScript rule set.

```bash
npm run lint          # check
npm run lint:fix      # auto-fix
```

Key rules:
- TypeScript strict mode (`"strict": true` in tsconfig)
- No `any` type without a `// eslint-disable` comment explaining why
- React components: functional only, no class components
- State management: React Query for server state, Zustand for UI state
- API calls through the typed `src/api/` client — never raw `fetch()` in components

---

## 4. Testing Requirements

### Backend

**Minimum coverage: 80%** (enforced in CI — PR will be blocked below this threshold)

```bash
# Run full test suite with coverage
pytest backend/ --cov=backend --cov-report=term-missing --cov-fail-under=80

# Run a single test file
pytest backend/tests/test_auth.py -v

# Run with verbose output and stop on first failure
pytest backend/ -x -v
```

**Testing rules:**

| What to test | How |
|---|---|
| Route handlers | `httpx.AsyncClient(app=app)` with `AsyncSessionLocal` |
| Business logic | Pure unit tests with `pytest.mark.asyncio` |
| Database queries | Use the test DB (`sqlite+aiosqlite:///./test.db`) — never mock the DB |
| External APIs (ZATCA, AIS) | Always mock with `pytest-httpx` or the built-in `MockZATCACustomsService` |
| Kafka events | Use `unittest.mock.AsyncMock` for the Kafka producer |

**Never mock the database.** We had a production incident where a mocked DB test passed while a migration silently broke a query. Integration tests must hit a real (test) database.

**Test file location:** Mirror the source structure.
```
backend/tests/
├── test_auth.py            # mirrors routers/auth.py
├── test_vessels.py
├── test_cargo.py
├── test_containers.py
├── test_customs.py
├── test_ais_integration.py
└── conftest.py             # shared fixtures (app, db session, test users)
```

### Frontend

```bash
npm test                    # Jest + React Testing Library
npm test -- --coverage      # with coverage report
```

---

## 5. Pull Request Process

### Before Opening a PR

1. **Run the full test suite** and ensure coverage ≥ 80%
2. **Run the linter** — `ruff check backend/` and `npm run lint`
3. **If changing a model**, create an Alembic migration: `alembic revision --autogenerate -m "add_xyz_column"`
4. **If adding a new env var**, add it to `backend/.env.example` with a safe default
5. **If changing an API endpoint** (URL, method, request/response schema), update `docs/API_DOCUMENTATION.md`

### PR Checklist

See `.github/PULL_REQUEST_TEMPLATE.md` for the full checklist that appears in every PR.

### Review Process

- All PRs require **1 approving review** from a maintainer
- PRs touching auth, audit, or ZATCA integration require **2 reviews**
- CI must pass (lint + test + coverage) before merge
- Squash-merge preferred for feature branches; rebase-merge for hotfixes

### Branch Naming

```
feat/vessel-ais-tracking
fix/container-check-digit-validation
docs/api-reference-update
chore/upgrade-fastapi-0116
security/cve-2026-xxxxx-base-image
infra/add-elasticache-replica
```

---

## 6. Port Domain Knowledge

If you are new to port operations, these resources will help you understand the domain model:

**Standards & Regulations:**
- [IMO Ship Identification Numbers](https://www.imo.org/en/OurWork/IIIS/Pages/IMO-Identification-Number-Scheme.aspx) — why IMO numbers are 7 digits
- [ISO 6346](https://www.iso.org/standard/20453.html) — container identification standard (the check digit algorithm)
- [EDIFACT CUSCAR](https://www.unece.org/trade/untdid/d99b/trmd/cuscar_c.htm) — cargo manifest EDI message
- [IMDG Code](https://www.imo.org/en/OurWork/Safety/Pages/DangerousGoods-default.aspx) — dangerous goods classification
- [WCO Harmonized System](https://www.wcoomd.org/en/topics/nomenclature/overview/what-is-the-harmonized-system.aspx) — HS codes used in customs

**Saudi-Specific:**
- [ZATCA Fasah Single Window](https://fasah.zatca.gov.sa) — Saudi customs electronic platform
- [MAWANI](https://mawani.gov.sa) — Saudi Ports Authority
- [Saudi Vision 2030 Transport Strategy](https://www.vision2030.gov.sa/v2030/overview/) — strategic context

**Glossary (common terms in the codebase):**
- **ATA/ATD** — Actual Time of Arrival / Departure (vs ETA/ETD estimated)
- **AIS** — Automatic Identification System (vessel GPS transponder data)
- **B/L** — Bill of Lading (cargo ownership document; Kafka message key)
- **TEU** — Twenty-foot Equivalent Unit (container volume measure)
- **LOA** — Length Overall (vessel dimension for berth allocation)
- **LOCODE** — UN/LOCODE location code (e.g., `SADAN` = King Abdulaziz Port Dammam)
- **VTS** — Vessel Traffic Service (port's marine traffic control)
- **Berth** — The specific quay position assigned to a vessel

---

## 7. Environment Variables

When adding a new configuration value:

1. Add to `class Settings(BaseSettings)` in `backend/app/config.py` with a type and default
2. Add to `backend/.env.example` with a comment explaining what it does
3. If it's a secret, add the Secrets Manager path in `infrastructure/secrets_rotation/jwt_rotation_strategy.md`
4. If it's a Kubernetes config (not secret), add to `k8s/configmap.yaml`
5. If it's a Kubernetes secret, add to `k8s/secret.yaml` with a placeholder value

```python
# In config.py — example of a new setting
NEW_FEATURE_ENABLED: bool = False   # safe default — off in existing deployments
NEW_TIMEOUT_SECONDS: int = 30       # always provide a sensible default
```

---

*Questions? Open a [GitHub Discussion](https://github.com/samiulAsumel/pcs-port-system/discussions) or email `api-support@portauthority.sa`.*
