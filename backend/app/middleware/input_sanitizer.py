"""Input sanitization middleware.

Provides two layers of protection applied before any route handler runs:

1. SQL injection detection in URL path segments and query-string values.
   SQLAlchemy's parameterized queries already prevent actual SQL injection, but
   this layer rejects obviously malicious requests early, before any DB call, and
   records them in the security_events audit table so the NOC can correlate attacks.

2. Format enforcement for port-domain identifiers:
   - Container numbers: ISO 6346 (e.g. MSCU1234567)
   - IMO numbers: 7 digits (e.g. 9074729)
   These are validated via regex here so invalid values never reach business logic
   or get logged to CloudWatch in a way that could corrupt structured log fields.

Design note: JSON request bodies are NOT inspected here.  They are validated by
Pydantic at the route level, which provides stronger, schema-aware validation.
Only URL path segments and query-string parameters are checked.
"""

from __future__ import annotations

import re
from typing import Any

import structlog
from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.audit import log_security_event

logger = structlog.get_logger(__name__)

# ── SQL injection signature patterns ─────────────────────────────────────────
# Only patterns that are unambiguous in a URL context are included.
# Legitimate port data (company names, addresses) uses apostrophes and dashes,
# so single quotes alone are not flagged.  We require them combined with SQL
# keywords or comment markers to reduce false positives.
_SQL_INJECTION_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"UNION\s+(?:ALL\s+)?SELECT", re.IGNORECASE),
    re.compile(r"INSERT\s+INTO\s+\w+", re.IGNORECASE),
    re.compile(r"DROP\s+(?:TABLE|DATABASE|INDEX|VIEW)\s+\w+", re.IGNORECASE),
    re.compile(r"DELETE\s+FROM\s+\w+", re.IGNORECASE),
    re.compile(r"UPDATE\s+\w+\s+SET\s+", re.IGNORECASE),
    re.compile(r";\s*(?:SELECT|INSERT|UPDATE|DELETE|DROP|ALTER|CREATE)", re.IGNORECASE),
    re.compile(r"OR\s+(?:1\s*=\s*1|'1'\s*=\s*'1'|\"1\"\s*=\s*\"1\")", re.IGNORECASE),
    re.compile(r"AND\s+(?:1\s*=\s*1|'1'\s*=\s*'1')", re.IGNORECASE),
    re.compile(r"(?:--|#|\/\*)\s*$"),                     # trailing SQL comment
    re.compile(r"\/\*.*?\*\/", re.DOTALL),                # inline block comment
    re.compile(r"xp_\w+", re.IGNORECASE),                 # MSSQL extended procs
    re.compile(r"EXEC(?:UTE)?\s*\(", re.IGNORECASE),
    re.compile(r"CAST\s*\(.*?AS\s+(?:CHAR|VARCHAR|TEXT)", re.IGNORECASE),
    re.compile(r"CONVERT\s*\(.*?,\s*\w+\s*\)", re.IGNORECASE),
    re.compile(r"(?:LOAD_FILE|INTO\s+OUTFILE|INTO\s+DUMPFILE)", re.IGNORECASE),
]

# ── Port-domain format patterns ───────────────────────────────────────────────

# ISO 6346: 3 owner letters + 1 category (U/J/Z) + 6 serial digits + 1 check digit
_ISO6346_RE = re.compile(r"^[A-Z]{3}[UJZ]\d{7}$")

# IMO ship identifier: exactly 7 digits (Luhn-like check not applied here —
# the service layer does the full check digit validation)
_IMO_RE = re.compile(r"^\d{7}$")

# Path segments that may contain a container number
_CONTAINER_PATH_RE = re.compile(r"/containers/([^/]+)")

# Query-string param names that carry an IMO number
_IMO_PARAM_NAMES = {"imo_number", "imo"}


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _check_sql_injection(value: str) -> str | None:
    """Return the name of the first matching pattern, or None if clean."""
    for pattern in _SQL_INJECTION_PATTERNS:
        if pattern.search(value):
            return pattern.pattern
    return None


class InputSanitizerMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: Any) -> Any:
        ip = _client_ip(request)
        user_agent = request.headers.get("User-Agent", "")
        path = request.url.path

        # Skip internal probes — the load balancer and Prometheus hit these
        # thousands of times per hour and they carry no user data.
        if path in ("/health", "/health/ready", "/metrics"):
            return await call_next(request)

        # ── 1. SQL injection scan ─────────────────────────────────────────────
        #
        # Check each URL path segment and each query-string value.
        # We URL-decode the values first so that %27 or %3B bypasses don't slip
        # through — FastAPI exposes already-decoded values via request.url.
        values_to_scan: list[tuple[str, str]] = []

        # Path segments (skip empty strings from leading slash split)
        for segment in path.split("/"):
            if segment:
                values_to_scan.append(("path_segment", segment))

        # Query string values
        for key, val in request.query_params.multi_items():
            values_to_scan.append((f"query:{key}", val))

        for location, value in values_to_scan:
            matched = _check_sql_injection(value)
            if matched:
                logger.warning(
                    "sql_injection_attempt",
                    ip=ip,
                    path=path,
                    location=location,
                    pattern=matched,
                )
                await log_security_event(
                    event_type="SQL_INJECTION_ATTEMPT",
                    ip_address=ip,
                    user_agent=user_agent,
                    path=path,
                    query=str(request.url.query),
                    detail=f"Pattern '{matched}' matched in {location}='{value[:80]}'",
                )
                return JSONResponse(
                    status_code=400,
                    content={
                        "error": "invalid_request",
                        "message": "Request contains invalid characters.",
                        "request_id": getattr(request.state, "request_id", None),
                    },
                )

        # ── 2. Container number format enforcement ────────────────────────────
        #
        # Checked here so that invalid values are rejected before they reach
        # the database layer.  The route handler does a second check via
        # validate_iso6346() with the full check-digit algorithm.
        container_match = _CONTAINER_PATH_RE.search(path)
        if container_match:
            raw_cn = container_match.group(1).upper()
            # Skip special sub-paths like /search or /available
            if raw_cn not in ("SEARCH", "AVAILABLE", "HISTORY", "STATUS", "NOTIFY"):
                if not _ISO6346_RE.match(raw_cn):
                    logger.info(
                        "invalid_container_number_rejected",
                        ip=ip,
                        container_number=raw_cn[:20],  # truncate to avoid log injection
                        path=path,
                    )
                    await log_security_event(
                        event_type="INVALID_CONTAINER_NUMBER",
                        ip_address=ip,
                        user_agent=user_agent,
                        path=path,
                        query=str(request.url.query),
                        detail=f"Value '{raw_cn[:20]}' does not match ISO 6346 format",
                    )
                    return JSONResponse(
                        status_code=400,
                        content={
                            "error": "invalid_container_number",
                            "message": (
                                f"'{raw_cn}' is not a valid ISO 6346 container number. "
                                "Expected: 3 owner letters + U/J/Z + 6 serial digits + "
                                "1 check digit (e.g. MSCU1234567)."
                            ),
                            "request_id": getattr(request.state, "request_id", None),
                        },
                    )

        # ── 3. IMO number format enforcement ─────────────────────────────────
        for param_name in _IMO_PARAM_NAMES:
            imo_val = request.query_params.get(param_name)
            if imo_val and not _IMO_RE.match(imo_val):
                logger.info(
                    "invalid_imo_number_rejected",
                    ip=ip,
                    path=path,
                )
                await log_security_event(
                    event_type="INVALID_IMO_NUMBER",
                    ip_address=ip,
                    user_agent=user_agent,
                    path=path,
                    query=str(request.url.query),
                    detail=f"IMO value '{imo_val[:20]}' does not match 7-digit format",
                )
                return JSONResponse(
                    status_code=400,
                    content={
                        "error": "invalid_imo_number",
                        "message": (
                            f"'{imo_val}' is not a valid IMO number. "
                            "IMO numbers are exactly 7 digits (e.g. 9074729)."
                        ),
                        "request_id": getattr(request.state, "request_id", None),
                    },
                )

        return await call_next(request)
