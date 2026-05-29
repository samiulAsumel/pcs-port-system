# =============================================================================
# PCS Port Community System — FastAPI Backend
# Multi-stage build: builder (with gcc) → production (runtime only)
#
# Stage 1  builder     python:3.12-slim + gcc + pip install into /opt/venv
# Stage 2  production  python:3.12-slim + /opt/venv copied in, no compiler
#
# Why python:3.12-slim (not alpine):
#   asyncpg, cryptography, and bcrypt compile C extensions that need glibc.
#   Alpine uses musl libc and produces broken wheels for these packages.
#
# Layer cache strategy:
#   requirements.txt is COPY'd before application code so pip install
#   only re-runs when dependencies change, not on every code edit.
# =============================================================================


# ─────────────────────────────────────────────────────────────────────────────
# Stage 1 — builder
# Installs all Python packages into an isolated venv at /opt/venv.
# Build tools (gcc, libffi-dev, libssl-dev) stay in this stage only.
# ─────────────────────────────────────────────────────────────────────────────
FROM python:3.12-slim AS builder

# Disable .pyc files during build; unbuffer output for clear build logs
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Build-time system dependencies:
#   gcc         — compiles asyncpg (Cython), bcrypt, and cffi C extensions
#   libffi-dev  — required by cffi (used by cryptography)
#   libssl-dev  — required by cryptography for OpenSSL bindings
# --no-install-recommends keeps the layer lean; rm -rf cleans apt caches
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        gcc \
        libffi-dev \
        libssl-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /build

# Create a virtual environment so the entire dependency tree is in one
# directory that can be copied verbatim into the production stage.
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# ── Layer cache: requirements first ───────────────────────────────────────────
# Copying only requirements.txt ensures Docker can reuse this layer on
# every build where only application code changed (the common case).
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt


# ─────────────────────────────────────────────────────────────────────────────
# Stage 2 — production
# Starts from a clean python:3.12-slim with zero build tools.
# Only the compiled venv and application code are present.
# ─────────────────────────────────────────────────────────────────────────────
FROM python:3.12-slim AS production

# PYTHONPATH=/app lets Python find the app package without a pip install -e.
# PATH puts the venv's binaries (uvicorn, alembic, …) ahead of system Python.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    PATH="/opt/venv/bin:$PATH"

# Runtime system dependencies:
#   curl  — used exclusively by the HEALTHCHECK instruction below
# The dynamic libraries that asyncpg/cryptography need (libssl3, libffi8)
# are already present in python:3.12-slim because Python itself links them.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        curl \
    && rm -rf /var/lib/apt/lists/*

# Copy the fully-compiled virtual environment from builder.
# /opt/venv contains every package and its C extensions; no compiler needed.
COPY --from=builder /opt/venv /opt/venv

# ── Non-root user ─────────────────────────────────────────────────────────────
# Running as root inside a container violates least-privilege and fails many
# Kubernetes pod security policies.  UID/GID 1000 is the conventional first
# non-system user.  --create-home gives the user a writable home directory
# (needed by some Python packages that write to ~/.cache).
RUN groupadd --gid 1000 pcsapp \
    && useradd \
        --uid 1000 \
        --gid pcsapp \
        --shell /bin/bash \
        --create-home \
        pcsapp

WORKDIR /app

# Copy application code with ownership set to pcsapp so the process can
# write to /app (Alembic writes __pycache__; structlog may write temp files).
# .dockerignore excludes __pycache__, .env, tests/, and build artifacts.
COPY --chown=pcsapp:pcsapp . .

# Drop root before the process starts — all subsequent layers and the
# runtime process run as pcsapp (UID 1000).
USER pcsapp

EXPOSE 8000

# ── Health check ──────────────────────────────────────────────────────────────
# --interval=30s   check every 30 seconds after the start period
# --timeout=10s    each curl call must complete within 10 seconds
# --start-period=40s  allow 40 s for startup (DB + Redis + Kafka init)
# --retries=3      mark unhealthy after 3 consecutive failures
#
# /health is the lightweight liveness endpoint (no DB I/O).
# Kubernetes uses its own probes; this HEALTHCHECK applies to docker run
# and docker-compose health dependencies.
HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

# ── Production startup ────────────────────────────────────────────────────────
# 4 worker processes: balanced for an async I/O-bound FastAPI app on a
# 2–4 vCPU EKS node.  Each worker is a full asyncio event loop — Kubernetes
# HPA scales pods horizontally rather than increasing workers further.
#
# Use JSON array form (exec form) so PID 1 is uvicorn, not a shell.
# Shell form would make SIGTERM go to the shell, not uvicorn, causing
# unclean shutdowns and lost in-flight requests.
CMD ["uvicorn", "app.main:app", \
     "--host", "0.0.0.0", \
     "--port", "8000", \
     "--workers", "4"]
