"""
Prometheus metrics for the PCS FastAPI application.

Usage — in main.py:
    from app.metrics import setup_metrics
    setup_metrics(app)

Usage — in route handlers:
    from app import metrics
    metrics.vessel_calls_total.labels(status="ARRIVED", vessel_type="CONTAINER", agent="MSC").inc()
    metrics.customs_pending_count.set(pending_count)
    metrics.last_ais_update_timestamp.set(time.time())
"""

import time
from fastapi import FastAPI
from prometheus_client import Counter, Gauge, Histogram, REGISTRY, CollectorRegistry
from prometheus_fastapi_instrumentator import Instrumentator
from prometheus_fastapi_instrumentator.metrics import default


# ── HTTP metrics (auto-instrumented) ─────────────────────────────────────────
# prometheus_fastapi_instrumentator registers these automatically:
#   http_requests_total{method, status, handler}
#   http_request_duration_seconds{method, handler, le}  (histogram)
#
# These power the PCSAPIHighErrorRate and PCSAPIHighLatency alert rules.


# ── Vessel call metrics ───────────────────────────────────────────────────────

vessel_calls_total = Counter(
    "pcs_vessel_calls_total",
    "Total vessel port calls recorded, by call status, vessel type, and agent",
    ["status", "vessel_type", "agent"],
)
# Typical usage:
#   metrics.vessel_calls_total.labels(
#       status="ARRIVED", vessel_type="CONTAINER_SHIP", agent="MSC"
#   ).inc()
#
# status values: EXPECTED | ARRIVED | BERTHED | DEPARTED | CANCELLED
# vessel_type:   CONTAINER_SHIP | BULK_CARRIER | TANKER | RORO | GENERAL_CARGO


active_vessel_calls = Gauge(
    "pcs_active_vessel_calls",
    "Live count of vessel calls currently in each status",
    ["status"],
)
# Set from the DB on each AIS run or after each status transition:
#   metrics.active_vessel_calls.labels(status="BERTHED").set(count)


# ── Container / cargo metrics ─────────────────────────────────────────────────

container_status_changes_total = Counter(
    "pcs_container_status_changes_total",
    "Container status transition events — useful for flow analysis",
    ["from_status", "to_status"],
)
# from_status / to_status values:
#   MANIFEST_RECEIVED → CUSTOMS_PENDING → CUSTOMS_CLEARED → RELEASED → GATED_OUT


# ── AIS feed metrics ──────────────────────────────────────────────────────────

ais_updates_total = Counter(
    "pcs_ais_updates_total",
    "AIS feed polling attempts and their outcomes",
    ["result"],
)
# result values: updated | no_change | error
# "updated"   — at least one vessel position changed
# "no_change" — poll succeeded but all positions identical (normal at anchor)
# "error"     — network failure, auth error, or malformed response


last_ais_update_timestamp = Gauge(
    "pcs_last_ais_update_timestamp",
    "Unix timestamp of the last successful AIS feed update (seconds since epoch)",
)
# Set immediately after a successful AIS poll:
#   metrics.last_ais_update_timestamp.set(time.time())
#
# The VesselETAUpdateLag alert fires when (time() - this_value) > 1200 s.


# ── ZATCA / customs metrics ───────────────────────────────────────────────────

zatca_submissions_total = Counter(
    "pcs_zatca_submissions_total",
    "ZATCA Saudi Customs API submission attempts",
    ["result"],
)
# result values: success | error | timeout
# Used by the ZATCASubmissionErrors alert rule.


customs_pending_count = Gauge(
    "pcs_customs_pending_count",
    "Live count of containers currently awaiting customs clearance",
)
# Refreshed after every customs status update and on a periodic DB poll:
#   count = await db.scalar(select(func.count()).where(Container.status == "CUSTOMS_PENDING"))
#   metrics.customs_pending_count.set(count)
#
# The CustomsClearanceBacklog alert fires above 200.


# ── Database pool metrics ─────────────────────────────────────────────────────

db_pool_available_connections = Gauge(
    "pcs_db_pool_available_connections",
    "Number of idle (available) database connections in the SQLAlchemy async pool",
)
# Read from the engine pool and set on each request or via a background task:
#   pool = engine.pool
#   metrics.db_pool_available_connections.set(pool.checkedout())  # or pool.size() - pool.checkedout()


# ── Instrumentation setup ─────────────────────────────────────────────────────

def setup_metrics(app: FastAPI) -> None:
    """
    Attach Prometheus instrumentation to the FastAPI app.

    Call once in main.py after app creation, before the first request.
    Registers the /metrics endpoint used by Prometheus scraping.
    """
    (
        Instrumentator(
            should_group_status_codes=False,   # keep individual 4xx/5xx codes
            should_ignore_untemplated=True,    # skip /metrics itself
            should_respect_env_var=True,       # ENABLE_METRICS env var gate
            should_instrument_requests_inprogress=True,
            inprogress_name="http_requests_inprogress",
            inprogress_labels=True,
        )
        .instrument(app)
        .expose(app, endpoint="/metrics", include_in_schema=False)
    )

    # Seed the active_vessel_calls gauge with zero for each known status so
    # the metric exists in Prometheus immediately (avoids "no data" in Grafana
    # before the first vessel event arrives).
    for status in ("EXPECTED", "ARRIVED", "BERTHED", "DEPARTED", "CANCELLED"):
        active_vessel_calls.labels(status=status)


# ── DB pool background refresh ────────────────────────────────────────────────

async def refresh_db_pool_metric(engine) -> None:
    """
    Sync the db_pool_available_connections gauge from the live SQLAlchemy pool.
    Schedule this with asyncio or APScheduler every 15 s.

    Example (in main.py lifespan):
        from app.metrics import refresh_db_pool_metric
        async with asyncio.TaskGroup() as tg:
            tg.create_task(periodic(refresh_db_pool_metric, engine, interval=15))
    """
    pool = engine.pool
    available = pool.size() - pool.checkedout()
    db_pool_available_connections.set(max(available, 0))


async def refresh_customs_pending_metric(db) -> None:
    """
    Refresh the customs_pending_count gauge from the live database.
    Schedule every 60 s — frequent enough for the alert, cheap enough for the DB.
    """
    from sqlalchemy import text
    result = await db.execute(
        text("SELECT COUNT(*) FROM containers WHERE status = 'CUSTOMS_PENDING'")
    )
    count = result.scalar_one()
    customs_pending_count.set(count)
