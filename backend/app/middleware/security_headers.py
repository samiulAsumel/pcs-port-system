"""HTTP security headers middleware.

All headers are added to every response regardless of status code.
HSTS is skipped in non-production environments so the local HTTP dev
server keeps working without browser-level HTTPS enforcement.
"""

from __future__ import annotations

from typing import Any

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import settings


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: Any) -> Any:
        response = await call_next(request)

        # Instructs browsers to only connect over HTTPS for the next year.
        # Only sent in production — a development HSTS header would permanently
        # block the local HTTP server in the developer's browser.
        if settings.ENVIRONMENT == "production":
            response.headers["Strict-Transport-Security"] = (
                "max-age=31536000; includeSubDomains"
            )

        # Prevents browsers from MIME-sniffing a response away from the
        # declared Content-Type.  Stops content-type confusion attacks where
        # a malicious file upload gets executed as a different content type.
        response.headers["X-Content-Type-Options"] = "nosniff"

        # Prevents the PCS UI from being embedded in an <iframe> on another
        # origin.  Blocks clickjacking attacks where an attacker overlays our
        # customs form with a transparent layer to steal clicks.
        response.headers["X-Frame-Options"] = "DENY"

        # Legacy XSS filter still honoured by IE/older Edge.  Modern browsers
        # rely on CSP, but this covers the long tail of port authority clients
        # that may be running older browsers on air-gapped terminal workstations.
        response.headers["X-XSS-Protection"] = "1; mode=block"

        # Restricts resources to the same origin.  The PCS API is consumed by
        # the React SPA (same domain) and by machine clients (no browser).
        # The SPA's own CSP is on the frontend service; this covers API responses
        # that include HTML error pages.
        response.headers["Content-Security-Policy"] = "default-src 'self'"

        # Controls how much referrer information is sent when navigating away.
        # "strict-origin-when-cross-origin" sends the full URL within our
        # domain but only the origin to external sites — customs URLs that
        # embed manifest IDs are not leaked to third-party analytics.
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"

        # Disables browser features not needed by the PCS API.
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=()"

        # Strip the default "uvicorn" server header to remove version
        # fingerprinting that helps automated scanners target known exploits.
        response.headers["Server"] = "PCS"

        # Opt out of Google's FLoC / Topics advertising cohort tracking.
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
        response.headers["Cross-Origin-Resource-Policy"] = "same-origin"

        return response
