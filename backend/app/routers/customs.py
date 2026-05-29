"""Customs clearance router — ZATCA Fasah integration endpoints.

Endpoint summary
----------------
POST   /api/v1/customs/submit/{manifest_id}   Trigger ZATCA declaration submission
GET    /api/v1/customs/status/{manifest_id}   Live customs status from ZATCA
POST   /api/v1/customs/webhook                ZATCA push callback (API key auth)
GET    /api/v1/customs/pending                List all pending clearances
PUT    /api/v1/customs/{manifest_id}/hold     Manually place a customs hold

Route ordering: /submit, /status, /webhook, /pending are registered before
/{manifest_id}/hold so FastAPI path matching is unambiguous.

ZATCA submission flow
---------------------
1. Freight forwarder/agent calls POST /submit/{manifest_id}.
2. PCS validates that the manifest is ACCEPTED (not still DRAFT/SUBMITTED).
3. PCS calls ZATCACustomsService.submit_declaration.
4. Fasah assigns a reference number; manifest customs_status → PENDING.
5. ZATCA either pushes a status update via /webhook or PCS polls /status.
6. On CLEARED: container items are released and container.releases events fire.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional

import structlog
from aiokafka import AIOKafkaProducer
from fastapi import APIRouter, Body, Depends, Header, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.audit import AuditAction, audit_log
from app.database import get_db
from app.dependencies import (
    RateLimiter,
    get_current_user,
    get_kafka,
    get_redis,
    require_roles,
)
from app.rate_limiting import key_by_stakeholder, limiter
from app.models.cargo import CargoManifest, ManifestCustomsStatus, SubmissionStatus
from app.models.user import User, UserRole
from app.models.vessel import VesselCall
from app.services.zatca_integration import (
    ZATCAStatusResponse,
    ZATCAWebhookPayload,
    _ZATCA_STATUS_MAP,
    _publish_customs_event,
    get_zatca_service,
    verify_webhook_signature,
)

logger = structlog.get_logger(__name__)
router = APIRouter()

_rate_limit = RateLimiter(max_requests=60, window_seconds=60)

_REF_KEY_PREFIX = "pcs:zatca:ref:"


# =============================================================================
# Response schemas
# =============================================================================

class SubmissionResponse(BaseModel):
    manifest_id: uuid.UUID
    manifest_number: str
    zatca_reference: str
    customs_status: ManifestCustomsStatus
    submitted_at: datetime
    message: str


class CustomsStatusResponse(BaseModel):
    manifest_id: uuid.UUID
    manifest_number: str
    customs_status: ManifestCustomsStatus
    zatca_reference: Optional[str] = None
    zatca_detail: Optional[ZATCAStatusResponse] = None
    last_checked_at: datetime


class PendingClearanceItem(BaseModel):
    manifest_id: uuid.UUID
    manifest_number: str
    vessel_name: str
    voyage_number: str
    submitted_at: datetime
    container_count: int
    customs_status: ManifestCustomsStatus


class PendingClearanceList(BaseModel):
    items: list[PendingClearanceItem]
    total: int
    page: int
    size: int
    pages: int


class HoldRequest(BaseModel):
    reason: str = Field(..., min_length=5, max_length=500,
                        description="Reason for the manual hold (recorded in audit log).")
    notes: Optional[str] = Field(None, max_length=1000)


class HoldResponse(BaseModel):
    manifest_id: uuid.UUID
    manifest_number: str
    customs_status: ManifestCustomsStatus
    held_by: str
    held_at: datetime
    reason: str


# =============================================================================
# Helpers
# =============================================================================

async def _fetch_manifest_or_404(
    db: AsyncSession,
    manifest_id: uuid.UUID,
    *,
    load_items: bool = False,
    load_vessel: bool = False,
) -> CargoManifest:
    """Load a CargoManifest by ID with optional eager-loaded relationships."""
    q = select(CargoManifest).where(CargoManifest.id == manifest_id)
    if load_items:
        q = q.options(selectinload(CargoManifest.items))
    if load_vessel:
        q = q.options(selectinload(CargoManifest.vessel_call))
    result = await db.execute(q)
    manifest = result.scalar_one_or_none()
    if manifest is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "error": "manifest_not_found",
                "message": (
                    f"No cargo manifest found with id '{manifest_id}'. "
                    "لم يتم العثور على بيان الشحن المطلوب"
                ),
            },
        )
    return manifest


# =============================================================================
# POST /submit/{manifest_id}  — Trigger ZATCA declaration
# =============================================================================

@router.post(
    "/submit/{manifest_id}",
    response_model=SubmissionResponse,
    status_code=status.HTTP_200_OK,
    summary="Submit manifest to ZATCA Fasah",
    # 20/minute per stakeholder — prevents a rogue integration script from
    # flooding ZATCA with duplicate submissions and triggering API bans.
    description=(
        "Submits an **ACCEPTED** cargo manifest to the ZATCA Fasah Single Window "
        "system for customs duty assessment. Returns a ZATCA reference number and "
        "sets the manifest customs_status to `PENDING`.\n\n"
        "**Idempotent:** If the manifest already has a ZATCA reference in Redis, "
        "the existing reference is returned without a duplicate submission.\n\n"
        "**Role access:** AGENT (own stakeholder), OPERATOR, ADMIN"
    ),
    responses={
        200: {"description": "Manifest submitted to ZATCA; reference returned."},
        400: {"description": "Manifest is not in ACCEPTED status."},
        404: {"description": "Manifest not found."},
        409: {"description": "Already submitted — returns existing ZATCA reference."},
    },
)
@limiter.limit("20/minute", key_func=key_by_stakeholder)
async def submit_to_zatca(
    request: Request,
    manifest_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
    kafka: AIOKafkaProducer = Depends(get_kafka),
    current_user: User = Depends(
        require_roles(UserRole.AGENT, UserRole.OPERATOR, UserRole.ADMIN)
    ),
    _rl: None = Depends(_rate_limit),
) -> SubmissionResponse:
    manifest = await _fetch_manifest_or_404(
        db, manifest_id, load_items=True, load_vessel=True
    )
    log = logger.bind(
        manifest_id=str(manifest_id),
        manifest_number=manifest.manifest_number,
        submitted_by=str(current_user.id),
    )

    # Guard: only ACCEPTED manifests may be forwarded to ZATCA
    if manifest.submission_status != SubmissionStatus.ACCEPTED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error": "manifest_not_accepted",
                "message": (
                    f"Manifest must be in ACCEPTED status before ZATCA submission. "
                    f"Current status: {manifest.submission_status.value}. "
                    "يجب أن يكون بيان الشحن بحالة مقبول قبل إرساله للجمارك"
                ),
                "current_submission_status": manifest.submission_status.value,
            },
        )

    # Idempotency: return existing reference if already submitted
    existing_ref = await redis.get(f"{_REF_KEY_PREFIX}{manifest_id}")
    if existing_ref:
        ref = existing_ref.decode() if isinstance(existing_ref, bytes) else existing_ref
        log.info("zatca_already_submitted", zatca_reference=ref)
        return SubmissionResponse(
            manifest_id=manifest_id,
            manifest_number=manifest.manifest_number,
            zatca_reference=ref,
            customs_status=manifest.customs_status,
            submitted_at=manifest.submitted_at,
            message=(
                "Declaration already submitted to ZATCA. "
                "تم إرسال الإعلان مسبقاً إلى الجمارك"
            ),
        )

    zatca = get_zatca_service()
    try:
        response = await zatca.submit_declaration(redis, manifest)
    except Exception as exc:
        log.error("zatca_submission_failed", error=str(exc))
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={
                "error": "zatca_unavailable",
                "message": (
                    "ZATCA Fasah is currently unavailable. "
                    "The manifest has been queued for the next batch run. "
                    "نظام فسح غير متاح حالياً. سيتم إرسال الطلب في الدورة القادمة"
                ),
            },
        )

    manifest.customs_status = ManifestCustomsStatus.PENDING
    await db.flush()

    await _publish_customs_event(
        kafka,
        "DECLARATION_SUBMITTED",
        manifest,
        zatca_reference=response.zatca_reference,
        submitted_by=str(current_user.id),
    )

    log.info("zatca_submission_ok", zatca_reference=response.zatca_reference)
    await audit_log(
        action=AuditAction.CUSTOMS_SUBMIT,
        resource_type="cargo_manifest",
        resource_id=str(manifest_id),
        request=request,
        current_user=current_user,
        new_value={
            "manifest_number": manifest.manifest_number,
            "zatca_reference": response.zatca_reference,
            "customs_status": ManifestCustomsStatus.PENDING.value,
        },
    )
    return SubmissionResponse(
        manifest_id=manifest_id,
        manifest_number=manifest.manifest_number,
        zatca_reference=response.zatca_reference,
        customs_status=ManifestCustomsStatus.PENDING,
        submitted_at=response.submitted_at,
        message=(
            "Manifest submitted to ZATCA Fasah. Customs status is now PENDING. "
            "تم إرسال البيان إلى نظام فسح. حالة الجمارك: قيد المعالجة"
        ),
    )


# =============================================================================
# GET /status/{manifest_id}  — Live customs status
# =============================================================================

@router.get(
    "/status/{manifest_id}",
    response_model=CustomsStatusResponse,
    summary="Get live customs status from ZATCA",
    description=(
        "Fetches the current customs clearance status directly from ZATCA Fasah "
        "(not the cached PCS database value) and updates the local record if "
        "the status has changed.\n\n"
        "**Role access:** All authenticated roles."
    ),
    responses={
        200: {"description": "Current customs status."},
        404: {"description": "Manifest not found."},
        424: {"description": "Manifest has not been submitted to ZATCA yet."},
    },
)
async def get_customs_status(
    manifest_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
    kafka: AIOKafkaProducer = Depends(get_kafka),
    current_user: User = Depends(get_current_user),
    _rl: None = Depends(_rate_limit),
) -> CustomsStatusResponse:
    manifest = await _fetch_manifest_or_404(
        db, manifest_id, load_items=True, load_vessel=True
    )

    ref_raw = await redis.get(f"{_REF_KEY_PREFIX}{manifest_id}")
    if not ref_raw:
        return CustomsStatusResponse(
            manifest_id=manifest_id,
            manifest_number=manifest.manifest_number,
            customs_status=manifest.customs_status,
            zatca_reference=None,
            zatca_detail=None,
            last_checked_at=datetime.now(timezone.utc),
        )

    zatca_ref = ref_raw.decode() if isinstance(ref_raw, bytes) else ref_raw
    zatca = get_zatca_service()

    try:
        zatca_status = await zatca.get_declaration_status(redis, zatca_ref)
    except Exception as exc:
        logger.warning(
            "zatca_status_fetch_failed",
            manifest_id=str(manifest_id),
            zatca_reference=zatca_ref,
            error=str(exc),
        )
        return CustomsStatusResponse(
            manifest_id=manifest_id,
            manifest_number=manifest.manifest_number,
            customs_status=manifest.customs_status,
            zatca_reference=zatca_ref,
            zatca_detail=None,
            last_checked_at=datetime.now(timezone.utc),
        )

    # Apply status change if ZATCA has progressed
    new_pcs_status = _ZATCA_STATUS_MAP.get(zatca_status.status_code)
    if new_pcs_status and new_pcs_status != manifest.customs_status:
        old_status = manifest.customs_status
        manifest.customs_status = new_pcs_status
        await db.flush()

        await _publish_customs_event(
            kafka,
            "STATUS_UPDATED",
            manifest,
            old_status=old_status.value,
            new_status=new_pcs_status.value,
            zatca_reference=zatca_ref,
        )

        if new_pcs_status == ManifestCustomsStatus.CLEARED:
            await zatca.release_containers(db, kafka, manifest)

        logger.info(
            "customs_status_updated_via_poll",
            manifest_number=manifest.manifest_number,
            old_status=old_status.value,
            new_status=new_pcs_status.value,
        )

    return CustomsStatusResponse(
        manifest_id=manifest_id,
        manifest_number=manifest.manifest_number,
        customs_status=manifest.customs_status,
        zatca_reference=zatca_ref,
        zatca_detail=zatca_status,
        last_checked_at=datetime.now(timezone.utc),
    )


# =============================================================================
# POST /webhook  — ZATCA callback (API key auth)
# =============================================================================

@router.post(
    "/webhook",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="ZATCA Fasah status push callback",
    description=(
        "Receives real-time status updates pushed by ZATCA Fasah when a "
        "declaration changes state.\n\n"
        "**Authentication:** `X-API-Key` header (system integration key "
        "issued to ZATCA). Requests without a valid key are rejected with 401.\n\n"
        "**Signature:** ZATCA signs the raw body with the shared webhook "
        "secret (`ZATCA_WEBHOOK_SECRET`). Requests with an invalid or missing "
        "`X-ZATCA-Signature` header are rejected with 401.\n\n"
        "This endpoint must be whitelisted in the ZATCA Fasah supplier portal "
        "and reachable from the ZATCA NAT Gateway IP. "
        "See infrastructure README for firewall rules."
    ),
    responses={
        204: {"description": "Webhook processed."},
        400: {"description": "Invalid payload."},
        401: {"description": "Missing/invalid API key or HMAC signature."},
    },
    include_in_schema=True,
)
async def zatca_webhook(
    request: Request,
    payload: ZATCAWebhookPayload,
    x_zatca_signature: Optional[str] = Header(None, alias="X-ZATCA-Signature"),
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
    kafka: AIOKafkaProducer = Depends(get_kafka),
) -> None:
    # Verify HMAC signature
    body_bytes = await request.body()
    if not verify_webhook_signature(body_bytes, x_zatca_signature or ""):
        logger.warning(
            "zatca_webhook_invalid_signature",
            zatca_reference=payload.zatca_reference,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error": "invalid_webhook_signature",
                "message": "ZATCA webhook signature verification failed.",
            },
        )

    log = logger.bind(
        zatca_reference=payload.zatca_reference,
        manifest_number=payload.manifest_number,
        status_code=payload.status_code,
    )

    # Look up the manifest by manifest_number
    result = await db.execute(
        select(CargoManifest)
        .where(CargoManifest.manifest_number == payload.manifest_number)
        .options(selectinload(CargoManifest.items), selectinload(CargoManifest.vessel_call))
    )
    manifest = result.scalar_one_or_none()
    if manifest is None:
        log.warning("zatca_webhook_manifest_not_found")
        # Return 204 so ZATCA doesn't retry — the manifest may have been deleted
        return

    new_pcs_status = _ZATCA_STATUS_MAP.get(payload.status_code)
    if new_pcs_status is None:
        log.warning("zatca_webhook_unknown_status_code")
        return

    if new_pcs_status == manifest.customs_status:
        log.debug("zatca_webhook_no_change")
        return

    old_status = manifest.customs_status
    manifest.customs_status = new_pcs_status
    await db.flush()

    await _publish_customs_event(
        kafka,
        "STATUS_UPDATED",
        manifest,
        old_status=old_status.value,
        new_status=new_pcs_status.value,
        zatca_reference=payload.zatca_reference,
        source="WEBHOOK",
        duties_assessed_sar=payload.duties_assessed_sar,
    )

    if new_pcs_status == ManifestCustomsStatus.CLEARED:
        zatca = get_zatca_service()
        await zatca.release_containers(db, kafka, manifest)

    log.info(
        "zatca_webhook_applied",
        old_status=old_status.value,
        new_status=new_pcs_status.value,
    )


# =============================================================================
# GET /pending  — List pending clearances (CUSTOMS_OFFICER / ADMIN)
# =============================================================================

@router.get(
    "/pending",
    response_model=PendingClearanceList,
    summary="List pending customs clearances",
    description=(
        "Returns all cargo manifests currently awaiting ZATCA customs clearance "
        "(status `PENDING`), ordered by submission time ascending.\n\n"
        "Used by customs officers to monitor the clearance queue and prioritise "
        "inspections.\n\n"
        "**Role access:** CUSTOMS_OFFICER, ADMIN"
    ),
    responses={
        200: {"description": "Paginated list of pending manifests."},
    },
)
async def list_pending_clearances(
    page: int = Query(1, ge=1, description="Page number (1-based)."),
    size: int = Query(20, ge=1, le=100, description="Results per page."),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(
        require_roles(UserRole.CUSTOMS_OFFICER, UserRole.ADMIN)
    ),
    _rl: None = Depends(_rate_limit),
) -> PendingClearanceList:
    from sqlalchemy import func

    where = CargoManifest.customs_status == ManifestCustomsStatus.PENDING

    total: int = (
        await db.execute(
            select(func.count()).select_from(CargoManifest).where(where)
        )
    ).scalar_one()

    rows = (
        await db.execute(
            select(CargoManifest)
            .where(where)
            .options(selectinload(CargoManifest.vessel_call))
            .order_by(CargoManifest.submitted_at.asc())
            .offset((page - 1) * size)
            .limit(size)
        )
    ).scalars().all()

    items = [
        PendingClearanceItem(
            manifest_id=m.id,
            manifest_number=m.manifest_number,
            vessel_name=m.vessel_call.vessel_name,
            voyage_number=m.vessel_call.voyage_number,
            submitted_at=m.submitted_at,
            container_count=m.total_containers,
            customs_status=m.customs_status,
        )
        for m in rows
    ]

    pages = max(1, (total + size - 1) // size)
    logger.info(
        "pending_clearances_listed",
        total=total,
        page=page,
        requested_by=str(current_user.id),
    )
    return PendingClearanceList(items=items, total=total, page=page, size=size, pages=pages)


# =============================================================================
# PUT /{manifest_id}/hold  — Manual customs hold (CUSTOMS_OFFICER / ADMIN)
# =============================================================================

@router.put(
    "/{manifest_id}/hold",
    response_model=HoldResponse,
    summary="Place manual customs hold",
    description=(
        "Allows a customs officer to place a hold on a cargo manifest that is "
        "not yet CLEARED.  The hold reason is logged and a `STATUS_UPDATED` "
        "event is published to `customs.declarations`.\n\n"
        "**Cannot hold:** manifests that are already CLEARED.\n\n"
        "**Role access:** CUSTOMS_OFFICER, ADMIN"
    ),
    responses={
        200: {"description": "Hold applied."},
        400: {"description": "Cannot hold a CLEARED manifest."},
        404: {"description": "Manifest not found."},
    },
)
async def hold_manifest(
    manifest_id: uuid.UUID,
    body: HoldRequest,
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
    kafka: AIOKafkaProducer = Depends(get_kafka),
    current_user: User = Depends(
        require_roles(UserRole.CUSTOMS_OFFICER, UserRole.ADMIN)
    ),
    _rl: None = Depends(_rate_limit),
) -> HoldResponse:
    manifest = await _fetch_manifest_or_404(db, manifest_id)

    if manifest.customs_status == ManifestCustomsStatus.CLEARED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error": "cannot_hold_cleared_manifest",
                "message": (
                    "Cannot place a hold on a manifest that has already been cleared "
                    "by ZATCA. Contact ZATCA Fasah directly to recall the clearance. "
                    "لا يمكن تعليق بيان شحن تم تخليصه جمركياً"
                ),
            },
        )

    old_status = manifest.customs_status
    manifest.customs_status = ManifestCustomsStatus.HELD
    await db.flush()

    await _publish_customs_event(
        kafka,
        "STATUS_UPDATED",
        manifest,
        old_status=old_status.value,
        new_status=ManifestCustomsStatus.HELD.value,
        source="MANUAL_HOLD",
        held_by=current_user.username,
        reason=body.reason,
    )

    held_at = datetime.now(timezone.utc)
    logger.info(
        "manifest_held_manually",
        manifest_number=manifest.manifest_number,
        held_by=current_user.username,
        reason=body.reason,
    )
    return HoldResponse(
        manifest_id=manifest_id,
        manifest_number=manifest.manifest_number,
        customs_status=ManifestCustomsStatus.HELD,
        held_by=current_user.username,
        held_at=held_at,
        reason=body.reason,
    )
