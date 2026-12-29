"""ZATCA Fasah Single Window integration service.

ZATCA (Zakat, Tax and Customs Authority) operates the Fasah platform —
Saudi Arabia's mandatory electronic customs single window.  Every cargo
manifest submitted through PCS must be forwarded to Fasah for duty
assessment and clearance before containers can leave the port.

Integration architecture
------------------------
1. Freight forwarder submits a CargoManifest via PCS API.
2. PCS accepts and validates the manifest (SubmissionStatus.ACCEPTED).
3. PCS calls ``ZATCACustomsService.submit_declaration``.
4. Fasah responds with a ZATCA reference number and initial status "03"
   (Processing / PENDING).
5. PCS polls ``get_declaration_status`` every cycle (via sync_pending_declarations)
   or receives a push via the webhook endpoint.
6. When the status reaches "00" (CLEARED), PCS releases containers.

Authentication
--------------
OAuth2 client-credentials flow.  The token is cached in Redis under
``pcs:zatca:token`` for (expires_in − 60) seconds, so we never call
/auth/token more than once per token lifetime.

ZATCA reference storage
-----------------------
The ZATCA reference number assigned on submission is stored in Redis:
    key  ``pcs:zatca:ref:{manifest_id}``
    TTL  30 days (typical customs processing window)

This avoids a DB schema change while the feature stabilises.  A future
migration can add a ``zatca_reference`` column to ``cargo_manifests``.

Adding a new provider / sandbox
--------------------------------
Set ``ZATCA_USE_MOCK=false`` and ``ENVIRONMENT=production`` in .env.
The ``get_zatca_service()`` factory returns the real service automatically.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import random
from datetime import datetime, timezone
from typing import Any, Callable, Coroutine, Optional, TypeVar

import httpx
import structlog
from aiokafka import AIOKafkaProducer
from pydantic import BaseModel, Field
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import settings
from app.models.cargo import (
    CargoItem,
    CargoManifest,
    ItemCustomsStatus,
    ManifestCustomsStatus,
    SubmissionStatus,
)
from app.models.vessel import VesselCall, VesselPurpose

logger = structlog.get_logger(__name__)

T = TypeVar("T")

# ─── Constants ────────────────────────────────────────────────────────────────

_PORT_CODE = "SADAN"          # UN LOCODE component for King Abdulaziz Port, Dammam
_KAFKA_DECLARATIONS = "customs.declarations"
_KAFKA_RELEASES = "container.releases"

_TOKEN_KEY = "pcs:zatca:token"
_REF_KEY_PREFIX = "pcs:zatca:ref:"
_REF_TTL = 30 * 24 * 3600     # 30 days — ZATCA processing window

_SYNC_BATCH_SIZE = 50          # max manifests per sync_pending_declarations run

# ZATCA Fasah status code → PCS ManifestCustomsStatus
_ZATCA_STATUS_MAP: dict[str, ManifestCustomsStatus] = {
    "00": ManifestCustomsStatus.CLEARED,
    "01": ManifestCustomsStatus.HELD,
    "02": ManifestCustomsStatus.INSPECTION,
    "03": ManifestCustomsStatus.PENDING,
}

_ZATCA_STATUS_DESC: dict[str, str] = {
    "00": "Cleared / تم التخليص",
    "01": "Held — Random Inspection / تم التوقيف",
    "02": "Physical Inspection Required / يطلب التفتيش الجمركي",
    "03": "Processing — Pending ZATCA Review / قيد المعالجة",
}

# VesselPurpose → ZATCA declarationType
_PURPOSE_TO_DECL_TYPE: dict[str, str] = {
    VesselPurpose.IMPORT.value:    "IMPORT",
    VesselPurpose.EXPORT.value:    "EXPORT",
    VesselPurpose.TRANSIT.value:   "TRANSIT",
    VesselPurpose.BUNKERING.value: "IMPORT",
    VesselPurpose.REPAIR.value:    "IMPORT",
}


# =============================================================================
# ZATCA wire-format Pydantic models
# =============================================================================

class ZATCADeclarationItem(BaseModel):
    """Single container / cargo lot within a ZATCA customs declaration."""

    itemNumber: int
    # Formatted HS code e.g. "8471.30.00" — dots inserted from raw 8-digit code
    hsCode: str
    commodityDescription: str
    quantityUnit: str = "CONTAINER"
    quantity: int = 1
    grossWeightKg: float
    # ISO 3166-1 alpha-2; "XX" used when PCS schema lacks origin_country field
    originCountry: str
    billOfLadingNumber: str
    containerNumber: str


class ZATCADeclaration(BaseModel):
    """Full customs declaration submitted to ZATCA Fasah."""

    declarationType: str
    portCode: str = _PORT_CODE
    vesselName: str
    voyageNumber: str
    manifestNumber: str
    items: list[ZATCADeclarationItem]


class ZATCADeclarationResponse(BaseModel):
    """Response from ZATCA after a successful declaration submission."""

    zatca_reference: str = Field(..., description="Fasah-assigned unique reference")
    status_code: str      = Field(..., description="ZATCA status code at submission time")
    status_description: str
    submitted_at: datetime
    estimated_processing_time: Optional[datetime] = None


class ZATCAStatusResponse(BaseModel):
    """Status record from GET /declarations/{ref}/status."""

    zatca_reference: str
    status_code: str
    status_description: str
    updated_at: datetime
    duties_assessed_sar: Optional[float] = Field(None, description="Assessed duty in SAR")
    inspection_location: Optional[str]  = None
    remarks: Optional[str]             = None


class ZATCAWebhookPayload(BaseModel):
    """Callback body ZATCA POSTs to our webhook endpoint."""

    zatca_reference: str
    manifest_number: str
    status_code: str
    status_description: str
    timestamp: datetime
    duties_assessed_sar: Optional[float] = None
    inspection_location: Optional[str]  = None
    remarks: Optional[str]             = None


# =============================================================================
# Internal helpers
# =============================================================================

def _format_hs_code(raw: str) -> str:
    """Convert bare HS digits to dotted ZATCA format.

    "84713000" → "8471.30.00"
    "847130"   → "8471.30"
    """
    digits = raw.replace(".", "")
    if len(digits) >= 8:
        return f"{digits[:4]}.{digits[4:6]}.{digits[6:8]}"
    if len(digits) >= 6:
        return f"{digits[:4]}.{digits[4:6]}"
    return digits


def _manifest_to_declaration(manifest: CargoManifest) -> ZATCADeclaration:
    """Map a fully-loaded CargoManifest ORM object to a ZATCADeclaration.

    Requires that ``vessel_call`` and ``items`` relationships are already
    loaded (use ``selectinload`` when fetching from the DB).
    """
    vessel: VesselCall = manifest.vessel_call
    decl_type = _PURPOSE_TO_DECL_TYPE.get(vessel.purpose.value, "IMPORT")

    items: list[ZATCADeclarationItem] = []
    for i, item in enumerate(manifest.items, start=1):
        items.append(ZATCADeclarationItem(
            itemNumber=i,
            hsCode=_format_hs_code(item.hs_code),
            commodityDescription=item.commodity_description,
            quantityUnit="CONTAINER",
            quantity=1,
            grossWeightKg=float(item.weight_kg),
            originCountry=item.origin_country or "XX",
            billOfLadingNumber=item.bill_of_lading_number,
            containerNumber=item.container_number,
        ))

    return ZATCADeclaration(
        declarationType=decl_type,
        portCode=_PORT_CODE,
        vesselName=vessel.vessel_name,
        voyageNumber=vessel.voyage_number,
        manifestNumber=manifest.manifest_number,
        items=items,
    )


async def _with_retries(
    coro_fn: Callable[[], Coroutine[Any, Any, T]],
    *,
    max_retries: int = 3,
    base_delay_s: float = 1.0,
) -> T:
    """Call coro_fn up to max_retries times with exponential backoff.

    Retries on httpx network errors and 5xx / 429 HTTP responses.
    After all retries exhausted, re-raises the last exception.
    """
    last_exc: Exception | None = None
    for attempt in range(max_retries):
        try:
            return await coro_fn()
        except httpx.TimeoutException as exc:
            last_exc = exc
            logger.warning("zatca_timeout", attempt=attempt + 1)
        except httpx.HTTPStatusError as exc:
            # Retry on server errors and rate-limit; propagate 4xx immediately
            if exc.response.status_code == 429 or exc.response.status_code >= 500:
                last_exc = exc
                retry_after = float(exc.response.headers.get("Retry-After", base_delay_s * (2 ** attempt)))
                await asyncio.sleep(min(retry_after, 30.0))
                continue
            raise  # 4xx (except 429) → don't retry

        if attempt < max_retries - 1:
            await asyncio.sleep(base_delay_s * (2 ** attempt))

    raise last_exc  # type: ignore[misc]


async def _publish_customs_event(
    kafka: AIOKafkaProducer,
    event_type: str,
    manifest: CargoManifest,
    **extra: object,
) -> None:
    """Publish a customs.declarations event (non-fatal on failure)."""
    event: dict[str, object] = {
        "event_type": event_type,
        "event_time": datetime.now(timezone.utc).isoformat(),
        "manifest_id": str(manifest.id),
        "manifest_number": manifest.manifest_number,
        "customs_status": manifest.customs_status.value,
        **extra,
    }
    try:
        await kafka.send(
            _KAFKA_DECLARATIONS,
            key=manifest.manifest_number.encode("utf-8"),
            value=json.dumps(event, default=str).encode("utf-8"),
        )
    except Exception as exc:
        logger.error("zatca_kafka_failed", event_type=event_type, error=str(exc))


async def _publish_container_release(
    kafka: AIOKafkaProducer,
    manifest: CargoManifest,
    items: list[CargoItem],
) -> None:
    """Publish container.releases events for each cleared container (non-fatal)."""
    for item in items:
        event = {
            "event_type": "CONTAINER_RELEASED",
            "event_time": datetime.now(timezone.utc).isoformat(),
            "manifest_id": str(manifest.id),
            "manifest_number": manifest.manifest_number,
            "container_number": item.container_number,
            "bill_of_lading_number": item.bill_of_lading_number,
        }
        try:
            await kafka.send(
                _KAFKA_RELEASES,
                key=item.container_number.encode("utf-8"),
                value=json.dumps(event, default=str).encode("utf-8"),
            )
        except Exception as exc:
            logger.error(
                "zatca_release_kafka_failed",
                container=item.container_number,
                error=str(exc),
            )


def verify_webhook_signature(payload_bytes: bytes, signature_header: str) -> bool:
    """Verify ZATCA's HMAC-SHA256 webhook signature.

    ZATCA signs the raw request body with the shared ZATCA_WEBHOOK_SECRET
    and puts the hex digest in the ``X-ZATCA-Signature`` header.
    Returns True if the signature is valid.
    """
    if not settings.ZATCA_WEBHOOK_SECRET:
        return settings.ENVIRONMENT == "development"  # unsigned calls only on a developer machine
    expected = hmac.new(
        settings.ZATCA_WEBHOOK_SECRET.encode("utf-8"),
        payload_bytes,
        hashlib.sha256,
    ).hexdigest()  # type: ignore[attr-defined]
    return hmac.compare_digest(expected, signature_header)


# =============================================================================
# Real service
# =============================================================================

class ZATCACustomsService:
    """Calls the live ZATCA Fasah REST API.

    Use ``get_zatca_service()`` instead of instantiating directly so the
    correct implementation (real vs. mock) is selected from configuration.
    """

    # ── Authentication ────────────────────────────────────────────────────────

    async def get_access_token(self, redis: Redis) -> str:
        """Return a valid OAuth2 access token, fetching one if needed.

        Token is cached in Redis (key: ``pcs:zatca:token``) for
        ``expires_in - 60`` seconds to avoid race conditions at expiry.
        """
        cached = await redis.get(_TOKEN_KEY)
        if cached:
            return cached.decode() if isinstance(cached, bytes) else cached

        async def _fetch() -> str:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(
                    f"{settings.zatca_base_url}/auth/token",
                    data={
                        "grant_type": "client_credentials",
                        "client_id": settings.ZATCA_CLIENT_ID,
                        "client_secret": settings.ZATCA_CLIENT_SECRET,
                    },
                    headers={"X-Saudi-NIC": settings.ZATCA_SAUDI_NIC},
                )
                resp.raise_for_status()
                return resp.json()

        data = await _with_retries(_fetch)
        token: str = data["access_token"]
        expires_in: int = data.get("expires_in", 3600)
        ttl = max(expires_in - 60, 60)
        await redis.set(_TOKEN_KEY, token, ex=ttl)
        logger.info("zatca_token_refreshed", expires_in=expires_in)
        return token

    async def _auth_headers(self, redis: Redis) -> dict[str, str]:
        token = await self.get_access_token(redis)
        return {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "X-Saudi-NIC": settings.ZATCA_SAUDI_NIC,
            "Accept": "application/json",
        }

    # ── Declaration submission ────────────────────────────────────────────────

    async def submit_declaration(
        self,
        redis: Redis,
        manifest: CargoManifest,
    ) -> ZATCADeclarationResponse:
        """Submit a cargo manifest to ZATCA Fasah as a customs declaration.

        The ``manifest`` must be loaded with ``vessel_call`` and ``items``
        relationships populated (use ``selectinload`` at the call site).
        """
        declaration = _manifest_to_declaration(manifest)
        headers = await self._auth_headers(redis)
        payload = declaration.model_dump()

        log = logger.bind(manifest_number=manifest.manifest_number)

        async def _post() -> dict:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(
                    f"{settings.zatca_base_url}/declarations",
                    headers=headers,
                    json=payload,
                )
                resp.raise_for_status()
                return resp.json()

        data = await _with_retries(_post)
        result = ZATCADeclarationResponse(
            zatca_reference=data["referenceNumber"],
            status_code=data.get("statusCode", "03"),
            status_description=_ZATCA_STATUS_DESC.get(data.get("statusCode", "03"), ""),
            submitted_at=datetime.now(timezone.utc),
            estimated_processing_time=data.get("estimatedClearanceTime"),
        )

        # Cache the ZATCA reference keyed by manifest UUID
        await redis.set(
            f"{_REF_KEY_PREFIX}{manifest.id}",
            result.zatca_reference,
            ex=_REF_TTL,
        )
        log.info("zatca_declaration_submitted", zatca_reference=result.zatca_reference)
        return result

    # ── Status polling ────────────────────────────────────────────────────────

    async def get_declaration_status(
        self,
        redis: Redis,
        zatca_reference: str,
    ) -> ZATCAStatusResponse:
        """Fetch the current customs status of a submitted declaration."""
        headers = await self._auth_headers(redis)

        async def _get() -> dict:
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await client.get(
                    f"{settings.zatca_base_url}/declarations/{zatca_reference}/status",
                    headers=headers,
                )
                resp.raise_for_status()
                return resp.json()

        data = await _with_retries(_get)
        return ZATCAStatusResponse(
            zatca_reference=zatca_reference,
            status_code=data.get("statusCode", "03"),
            status_description=_ZATCA_STATUS_DESC.get(data.get("statusCode", "03"), ""),
            updated_at=datetime.now(timezone.utc),
            duties_assessed_sar=data.get("dutiesAssessedSAR"),
            inspection_location=data.get("inspectionLocation"),
            remarks=data.get("remarks"),
        )

    # ── Batch sync ────────────────────────────────────────────────────────────

    async def sync_pending_declarations(
        self,
        db: AsyncSession,
        redis: Redis,
        kafka: AIOKafkaProducer,
    ) -> tuple[int, int]:
        """Poll ZATCA for all PENDING manifests and apply status updates.

        Returns (checked_count, updated_count).
        Called by the background task; cap at _SYNC_BATCH_SIZE per run.
        """
        return await _sync_loop(self, db, redis, kafka)

    # ── Container release ─────────────────────────────────────────────────────

    async def release_containers(
        self,
        db: AsyncSession,
        kafka: AIOKafkaProducer,
        manifest: CargoManifest,
    ) -> None:
        """Mark every item in a cleared manifest as CLEARED and emit events."""
        await _release_containers(db, kafka, manifest)


# =============================================================================
# Mock service (development / testing)
# =============================================================================

class MockZATCACustomsService:
    """In-process mock — no outbound HTTP, returns realistic random responses.

    Response behaviour is seeded from the manifest UUID so repeated calls
    for the same manifest return consistent results within a test session.
    Rotate the seed string to force different outcomes.
    """

    # Hard-coded token; never hits an auth server
    async def get_access_token(self, redis: Redis) -> str:
        return "MOCK_ZATCA_TOKEN_DEV"

    async def submit_declaration(
        self,
        redis: Redis,
        manifest: CargoManifest,
    ) -> ZATCADeclarationResponse:
        zatca_ref = f"SADAN-{manifest.manifest_number.upper().replace(' ', '')}"
        await redis.set(f"{_REF_KEY_PREFIX}{manifest.id}", zatca_ref, ex=_REF_TTL)
        logger.info(
            "mock_zatca_submitted",
            manifest_number=manifest.manifest_number,
            zatca_reference=zatca_ref,
        )
        return ZATCADeclarationResponse(
            zatca_reference=zatca_ref,
            status_code="03",
            status_description=_ZATCA_STATUS_DESC["03"],
            submitted_at=datetime.now(timezone.utc),
        )

    async def get_declaration_status(
        self,
        redis: Redis,
        zatca_reference: str,
    ) -> ZATCAStatusResponse:
        # Deterministic "random" outcome: seeded from the reference string so
        # the same manifest always resolves the same way in a test session.
        rng = random.Random(zatca_reference)
        weights = [40, 10, 10, 40]   # CLEARED, HELD, INSPECTION, PENDING
        code = rng.choices(["00", "01", "02", "03"], weights=weights)[0]

        return ZATCAStatusResponse(
            zatca_reference=zatca_reference,
            status_code=code,
            status_description=_ZATCA_STATUS_DESC[code],
            updated_at=datetime.now(timezone.utc),
            duties_assessed_sar=round(rng.uniform(500, 50000), 2) if code == "00" else None,
            inspection_location="Terminal 2 Inspection Bay 4" if code == "02" else None,
        )

    async def sync_pending_declarations(
        self,
        db: AsyncSession,
        redis: Redis,
        kafka: AIOKafkaProducer,
    ) -> tuple[int, int]:
        return await _sync_loop(self, db, redis, kafka)

    async def release_containers(
        self,
        db: AsyncSession,
        kafka: AIOKafkaProducer,
        manifest: CargoManifest,
    ) -> None:
        await _release_containers(db, kafka, manifest)


# =============================================================================
# Shared business logic used by both real and mock service
# =============================================================================

async def _sync_loop(
    service: ZATCACustomsService | MockZATCACustomsService,
    db: AsyncSession,
    redis: Redis,
    kafka: AIOKafkaProducer,
) -> tuple[int, int]:
    """Core sync logic — shared between real and mock so behaviour is identical."""
    result = await db.execute(
        select(CargoManifest)
        .where(CargoManifest.customs_status == ManifestCustomsStatus.PENDING)
        .where(CargoManifest.submission_status == SubmissionStatus.ACCEPTED)
        .options(selectinload(CargoManifest.items), selectinload(CargoManifest.vessel_call))
        .order_by(CargoManifest.submitted_at.asc())
        .limit(_SYNC_BATCH_SIZE)
    )
    manifests = list(result.scalars().all())

    checked = 0
    updated = 0

    for manifest in manifests:
        checked += 1
        ref_raw = await redis.get(f"{_REF_KEY_PREFIX}{manifest.id}")
        if not ref_raw:
            logger.warning(
                "zatca_ref_missing_in_redis",
                manifest_id=str(manifest.id),
                manifest_number=manifest.manifest_number,
            )
            continue

        zatca_ref = ref_raw.decode() if isinstance(ref_raw, bytes) else ref_raw
        try:
            status_resp = await service.get_declaration_status(redis, zatca_ref)
        except Exception as exc:
            logger.warning(
                "zatca_sync_status_failed",
                manifest_id=str(manifest.id),
                zatca_reference=zatca_ref,
                error=str(exc),
            )
            continue

        new_pcs_status = _ZATCA_STATUS_MAP.get(status_resp.status_code)
        if new_pcs_status is None or new_pcs_status == manifest.customs_status:
            continue

        old_status = manifest.customs_status
        manifest.customs_status = new_pcs_status
        await db.flush()
        updated += 1

        await _publish_customs_event(
            kafka,
            "STATUS_UPDATED",
            manifest,
            old_status=old_status.value,
            new_status=new_pcs_status.value,
            zatca_reference=zatca_ref,
            duties_assessed_sar=status_resp.duties_assessed_sar,
        )

        if new_pcs_status == ManifestCustomsStatus.CLEARED:
            await _release_containers(db, kafka, manifest)

        logger.info(
            "zatca_manifest_status_updated",
            manifest_number=manifest.manifest_number,
            old_status=old_status.value,
            new_status=new_pcs_status.value,
            zatca_reference=zatca_ref,
        )

    return checked, updated


async def _release_containers(
    db: AsyncSession,
    kafka: AIOKafkaProducer,
    manifest: CargoManifest,
) -> None:
    """Set every PENDING item in the manifest to CLEARED and publish events."""
    pending_items = [
        item for item in manifest.items
        if item.customs_status == ItemCustomsStatus.PENDING
    ]
    for item in pending_items:
        item.customs_status = ItemCustomsStatus.CLEARED

    if pending_items:
        await db.flush()
        await _publish_container_release(kafka, manifest, pending_items)
        logger.info(
            "containers_released",
            manifest_number=manifest.manifest_number,
            count=len(pending_items),
        )


# =============================================================================
# Factory
# =============================================================================

def get_zatca_service() -> ZATCACustomsService | MockZATCACustomsService:
    """Return the appropriate ZATCA service based on runtime configuration.

    Rules:
    - ``ZATCA_USE_MOCK=true`` (default) → MockZATCACustomsService
    - ``ZATCA_USE_MOCK=false`` + non-empty ``ZATCA_CLIENT_ID`` → ZATCACustomsService
    - ``ZATCA_USE_MOCK=false`` + empty ``ZATCA_CLIENT_ID`` → MockZATCACustomsService
      (with a startup warning — prevents silent production misconfiguration)
    """
    if settings.ZATCA_USE_MOCK:
        return MockZATCACustomsService()

    if not settings.ZATCA_CLIENT_ID:
        logger.warning(
            "zatca_real_service_requested_but_no_credentials",
            hint="Set ZATCA_CLIENT_ID and ZATCA_CLIENT_SECRET in .env",
        )
        return MockZATCACustomsService()

    return ZATCACustomsService()
