"""Vessel call router — pre-arrival notifications and operational status management.

Endpoint summary
----------------
POST   /api/v1/vessels               Register new pre-arrival notification
GET    /api/v1/vessels/upcoming      Next 48-hour arrival schedule (Redis cached)
GET    /api/v1/vessels               Paginated list with ETA / status filters
GET    /api/v1/vessels/{id}          Single vessel call (Redis cached)
PUT    /api/v1/vessels/{id}          Update ETA, draft, or berth assignment
PATCH  /api/v1/vessels/{id}/status   Operational status transition
DELETE /api/v1/vessels/{id}          Cancel vessel call (ADMIN only)

Route ordering: /upcoming is registered before /{id} so FastAPI never tries to
parse the literal string "upcoming" as a UUID.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

import structlog
from aiokafka import AIOKafkaProducer
from fastapi import APIRouter, Depends, HTTPException, Query, status
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import RateLimiter, get_current_user, get_kafka, get_redis, require_roles
from app.models.user import User, UserRole
from app.models.vessel import VesselStatus
from app.schemas.vessel import (
    VesselCallCreate,
    VesselCallListResponse,
    VesselCallResponse,
    VesselCallUpdate,
    VesselStatusUpdate,
)
from app.services import vessel_service

logger = structlog.get_logger(__name__)
router = APIRouter()

# One shared rate-limiter instance reused across every vessel endpoint
_rate_limit = RateLimiter(max_requests=100, window_seconds=60)


# =============================================================================
# POST /  — Register pre-arrival notification
# =============================================================================

@router.post(
    "/",
    response_model=VesselCallResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register pre-arrival notification",
    description=(
        "Shipping agents submit this request **at least 72 hours before ETA** as required "
        "by MAWANI port regulations.  A `VESSEL_CALL_CREATED` event is published to the "
        "`vessel.arrivals` Kafka topic so downstream services (berth scheduler, "
        "notification service) react immediately.\n\n"
        "**Role access:** AGENT, OPERATOR, ADMIN\n\n"
        "AGENT users may only submit for their own stakeholder account."
    ),
    responses={
        201: {"description": "Vessel call registered successfully."},
        409: {"description": "Active call for this IMO + voyage already exists."},
        422: {"description": "Validation error — check IMO format, draft values, ETA/ETD order."},
    },
)
async def register_vessel_call(
    data: VesselCallCreate,
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
    kafka: AIOKafkaProducer = Depends(get_kafka),
    current_user: User = Depends(
        require_roles(UserRole.AGENT, UserRole.OPERATOR, UserRole.ADMIN)
    ),
    _rl: None = Depends(_rate_limit),
) -> VesselCallResponse:
    # AGENT role users are restricted to their own stakeholder
    if (
        current_user.role == UserRole.AGENT
        and data.shipping_agent_id != current_user.stakeholder_id
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "error": "forbidden",
                "message": (
                    "Agents may only submit vessel calls on behalf of their own "
                    "stakeholder account. "
                    "يمكن للوكيل تقديم طلبات لحساب شركته فقط"
                ),
            },
        )

    logger.info(
        "vessel_call_create_request",
        imo=data.imo_number,
        voyage=data.voyage_number,
        submitted_by=str(current_user.id),
    )
    return await vessel_service.create_vessel_call(db, kafka, redis, data)


# =============================================================================
# GET /upcoming  — Next 48-hour arrival schedule
# MUST be registered before GET /{vessel_call_id} to avoid path conflicts.
# =============================================================================

@router.get(
    "/upcoming",
    response_model=list[VesselCallResponse],
    summary="Next 48-hour arrival schedule",
    description=(
        "Returns vessels in `EXPECTED` or `AT_ANCHORAGE` status whose ETA falls within "
        "the next 48 hours, ordered by ETA ascending.  Results are cached in Redis for "
        "60 seconds — the berth planning dashboard polls this endpoint.\n\n"
        "**Role access:** All authenticated roles."
    ),
    responses={
        200: {"description": "Upcoming arrivals list (may be empty outside peak periods)."},
    },
)
async def list_upcoming_arrivals(
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
    current_user: User = Depends(get_current_user),
    _rl: None = Depends(_rate_limit),
) -> list[VesselCallResponse]:
    logger.debug("upcoming_arrivals_request", requested_by=str(current_user.id))
    return await vessel_service.get_upcoming_arrivals(db, redis)


# =============================================================================
# GET /  — Paginated vessel call list
# =============================================================================

@router.get(
    "/",
    response_model=VesselCallListResponse,
    summary="List vessel calls",
    description=(
        "Returns a paginated list of vessel calls.  Port planners typically filter by "
        "`status=EXPECTED` to see the inbound queue, or by `date_from`/`date_to` for "
        "shift handover reports.\n\n"
        "Results are ordered by ETA ascending (next arrival first).\n\n"
        "**Role access:** All authenticated roles."
    ),
    responses={
        200: {"description": "Paginated vessel call list."},
    },
)
async def list_vessel_calls(
    status_filter: Optional[VesselStatus] = Query(
        None,
        alias="status",
        description="Filter by vessel operational status.",
    ),
    date_from: Optional[datetime] = Query(
        None,
        description="Include calls with ETA on or after this UTC datetime.",
    ),
    date_to: Optional[datetime] = Query(
        None,
        description="Include calls with ETA on or before this UTC datetime.",
    ),
    page: int = Query(1, ge=1, description="Page number (1-based)."),
    size: int = Query(20, ge=1, le=100, description="Results per page (max 100)."),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _rl: None = Depends(_rate_limit),
) -> VesselCallListResponse:
    logger.debug(
        "vessel_calls_list_request",
        status=status_filter,
        page=page,
        size=size,
        requested_by=str(current_user.id),
    )
    return await vessel_service.list_vessel_calls(
        db,
        status_filter=status_filter,
        date_from=date_from,
        date_to=date_to,
        page=page,
        size=size,
    )


# =============================================================================
# GET /{vessel_call_id}  — Single vessel call
# =============================================================================

@router.get(
    "/{vessel_call_id}",
    response_model=VesselCallResponse,
    summary="Get vessel call details",
    description=(
        "Returns the full record for a single vessel call.  Results are cached in Redis "
        "for 300 seconds.  The cache is invalidated on any status change or field update.\n\n"
        "**Role access:** All authenticated roles."
    ),
    responses={
        200: {"description": "Vessel call found."},
        404: {"description": "No vessel call with this ID."},
    },
)
async def get_vessel_call(
    vessel_call_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
    current_user: User = Depends(get_current_user),
    _rl: None = Depends(_rate_limit),
) -> VesselCallResponse:
    logger.debug(
        "vessel_call_get_request",
        vessel_call_id=str(vessel_call_id),
        requested_by=str(current_user.id),
    )
    return await vessel_service.get_vessel_call(db, redis, vessel_call_id)


# =============================================================================
# PUT /{vessel_call_id}  — Update vessel call details
# =============================================================================

@router.put(
    "/{vessel_call_id}",
    response_model=VesselCallResponse,
    summary="Update vessel call details",
    description=(
        "Allows a shipping agent to revise the ETA, ETD, arrival draft, or berth "
        "assignment after the initial pre-arrival notification.\n\n"
        "Only the fields included in the request body are updated (partial update "
        "semantics despite using PUT).\n\n"
        "Cannot update a vessel call with status `DEPARTED` or `CANCELLED`.\n\n"
        "**Role access:** AGENT (own stakeholder only), OPERATOR, ADMIN"
    ),
    responses={
        200: {"description": "Vessel call updated."},
        404: {"description": "Vessel call not found."},
        422: {"description": "Invalid update — e.g., draft exceeds structural maximum."},
    },
)
async def update_vessel_call(
    vessel_call_id: uuid.UUID,
    data: VesselCallUpdate,
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
    current_user: User = Depends(
        require_roles(UserRole.AGENT, UserRole.OPERATOR, UserRole.ADMIN)
    ),
    _rl: None = Depends(_rate_limit),
) -> VesselCallResponse:
    logger.info(
        "vessel_call_update_request",
        vessel_call_id=str(vessel_call_id),
        updated_by=str(current_user.id),
    )
    return await vessel_service.update_vessel_call(db, redis, vessel_call_id, data)


# =============================================================================
# PATCH /{vessel_call_id}/status  — Operational status transition
# =============================================================================

@router.patch(
    "/{vessel_call_id}/status",
    response_model=VesselCallResponse,
    summary="Update vessel operational status",
    description=(
        "Executes a validated status transition.  Only port operations staff may call "
        "this endpoint — not shipping agents.\n\n"
        "**Valid transition graph:**\n"
        "```\n"
        "EXPECTED → AT_ANCHORAGE → BERTHED → DEPARTED\n"
        "       ↘           ↘         ↘\n"
        "    CANCELLED   CANCELLED  CANCELLED\n"
        "```\n"
        "Side effects:\n"
        "- `→ AT_ANCHORAGE` sets `ata` (Actual Time of Arrival)\n"
        "- `→ DEPARTED` sets `atd` (Actual Time of Departure)\n\n"
        "A `STATUS_CHANGED` event is published to `vessel.arrivals` Kafka topic.\n\n"
        "**Role access:** OPERATOR, ADMIN"
    ),
    responses={
        200: {"description": "Status updated."},
        404: {"description": "Vessel call not found."},
        422: {"description": "Invalid transition — see `valid_transitions` in the error body."},
    },
)
async def update_vessel_status(
    vessel_call_id: uuid.UUID,
    update: VesselStatusUpdate,
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
    kafka: AIOKafkaProducer = Depends(get_kafka),
    current_user: User = Depends(require_roles(UserRole.OPERATOR, UserRole.ADMIN)),
    _rl: None = Depends(_rate_limit),
) -> VesselCallResponse:
    logger.info(
        "vessel_status_update_request",
        vessel_call_id=str(vessel_call_id),
        new_status=update.status.value,
        changed_by=update.changed_by,
        operator=str(current_user.id),
    )
    return await vessel_service.update_vessel_status(
        db, kafka, redis, vessel_call_id, update
    )


# =============================================================================
# DELETE /{vessel_call_id}  — Cancel vessel call  (ADMIN only)
# =============================================================================

@router.delete(
    "/{vessel_call_id}",
    response_model=VesselCallResponse,
    summary="Cancel vessel call",
    description=(
        "Marks the vessel call as `CANCELLED`.  This is a soft delete — the record is "
        "retained for audit and reporting purposes.\n\n"
        "A vessel call that has already `DEPARTED` cannot be cancelled.\n\n"
        "A `VESSEL_CALL_CANCELLED` event is published to `vessel.arrivals` Kafka topic "
        "so berth planners and notification services can react.\n\n"
        "**Role access:** ADMIN only"
    ),
    responses={
        200: {"description": "Vessel call cancelled."},
        404: {"description": "Vessel call not found."},
        422: {"description": "Cannot cancel a departed vessel."},
    },
)
async def cancel_vessel_call(
    vessel_call_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
    kafka: AIOKafkaProducer = Depends(get_kafka),
    current_user: User = Depends(require_roles(UserRole.ADMIN)),
    _rl: None = Depends(_rate_limit),
) -> VesselCallResponse:
    logger.info(
        "vessel_call_cancel_request",
        vessel_call_id=str(vessel_call_id),
        cancelled_by=str(current_user.id),
    )
    return await vessel_service.cancel_vessel_call(
        db, kafka, redis, vessel_call_id,
        cancelled_by=current_user.username,
    )
