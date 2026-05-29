"""Container tracking router.

Endpoint summary
----------------
GET    /api/v1/containers/available           List containers ready for pickup
GET    /api/v1/containers/search              Search by B/L, manifest, or vessel
GET    /api/v1/containers/{number}            Current status (cached 120 s)
GET    /api/v1/containers/{number}/history    Full event history
POST   /api/v1/containers/{number}/status     Record status transition (OPERATOR)
POST   /api/v1/containers/{number}/notify     Send pickup notification to consignee

Route ordering: ``/available`` and ``/search`` are registered first so FastAPI
does not try to interpret them as container numbers.

Who can see what
----------------
All authenticated users can read container status — freight forwarders, customs
officers, and trucking companies all need visibility.  Only OPERATOR and ADMIN
may write status transitions.  The notify endpoint is open to all agents.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional

import structlog
from aiokafka import AIOKafkaProducer
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from redis.asyncio import Redis
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.dependencies import (
    RateLimiter,
    get_current_user,
    get_kafka,
    get_redis,
    require_roles,
)
from app.rate_limiting import limiter
from app.models.cargo import CargoItem, CargoManifest, ItemCustomsStatus
from app.models.container_event import ContainerStatus
from app.models.user import User, UserRole
from app.models.vessel import VesselCall, VesselStatus
from app.services.container_tracking import (
    ContainerStatusView,
    container_service,
    validate_iso6346,
)

logger = structlog.get_logger(__name__)
router = APIRouter()

_rate_limit = RateLimiter(max_requests=120, window_seconds=60)


# =============================================================================
# Request / response schemas
# =============================================================================

class StatusUpdateRequest(BaseModel):
    status: ContainerStatus
    location: Optional[str] = Field(
        None, max_length=200,
        description="Port location where the event occurred "
                    "(e.g. 'Berth 7', 'Block A Row 5', 'Gate 3 — Exit').",
    )
    notes: Optional[str] = Field(None, max_length=1000)
    event_time: Optional[datetime] = Field(
        None,
        description="UTC time when the physical event occurred. "
                    "Defaults to server receive time if omitted.",
    )


class NotifyRequest(BaseModel):
    message: Optional[str] = Field(
        None, max_length=500,
        description="Optional custom message appended to the standard pickup notification.",
    )


class NotifyResponse(BaseModel):
    container_number: str
    consignee_name: str
    notified_at: datetime
    message: str


class AvailableContainerItem(BaseModel):
    container_number: str
    cargo_item_id: uuid.UUID
    bill_of_lading_number: str
    consignee_name: str
    container_size: str
    cargo_type: str
    weight_kg: float
    manifest_number: str
    vessel_name: str
    available_since: datetime


class AvailableContainerList(BaseModel):
    items: list[AvailableContainerItem]
    total: int
    page: int
    size: int
    pages: int


class SearchResult(BaseModel):
    container_number: str
    cargo_item_id: uuid.UUID
    current_status: ContainerStatus
    customs_status: ItemCustomsStatus
    bill_of_lading_number: str
    consignee_name: str
    manifest_number: str
    vessel_name: str
    voyage_number: str


# =============================================================================
# Helpers
# =============================================================================

def _assert_valid_number(container_number: str) -> str:
    """Upper-case and validate; raises 400 on invalid ISO 6346."""
    cn = container_number.strip().upper()
    if not validate_iso6346(cn):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error": "invalid_container_number",
                "message": (
                    f"'{cn}' is not a valid ISO 6346 container number. "
                    "Format: 3 owner letters + 1 category (U/J/Z) + "
                    "6 serial digits + 1 check digit. "
                    "رقم الحاوية غير صالح وفق المعيار ISO 6346"
                ),
                "container_number": cn,
            },
        )
    return cn


def _not_found(container_number: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail={
            "error": "container_not_found",
            "message": (
                f"No active cargo record found for container '{container_number}'. "
                "لا يوجد سجل شحن نشط لهذه الحاوية"
            ),
            "container_number": container_number,
        },
    )


# =============================================================================
# GET /available — containers ready for pickup (MUST be before /{number})
# =============================================================================

@router.get(
    "/available",
    response_model=AvailableContainerList,
    summary="List containers available for pickup",
    description=(
        "Returns containers that have reached `AVAILABLE_FOR_PICKUP` status — "
        "customs cleared, duty paid, release order issued.  Freight forwarders "
        "and trucking companies poll this endpoint to know which containers their "
        "trucks should collect.\n\n"
        "**Role access:** All authenticated roles."
    ),
)
async def list_available_containers(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _rl: None = Depends(_rate_limit),
) -> AvailableContainerList:
    from sqlalchemy import func
    from app.models.container_event import ContainerEvent

    # Subquery: latest event per cargo_item_id
    latest_event_sq = (
        select(
            ContainerEvent.cargo_item_id,
            func.max(ContainerEvent.event_time).label("max_time"),
        )
        .group_by(ContainerEvent.cargo_item_id)
        .subquery("latest_event")
    )

    # Join to get only the latest event row, filtered to AVAILABLE_FOR_PICKUP
    q = (
        select(CargoItem, ContainerEvent)
        .join(
            ContainerEvent,
            and_(
                ContainerEvent.cargo_item_id == CargoItem.id,
                ContainerEvent.status == ContainerStatus.AVAILABLE_FOR_PICKUP,
            ),
        )
        .join(
            latest_event_sq,
            and_(
                latest_event_sq.c.cargo_item_id == ContainerEvent.cargo_item_id,
                latest_event_sq.c.max_time == ContainerEvent.event_time,
            ),
        )
        .options(
            selectinload(CargoItem.manifest).selectinload(CargoManifest.vessel_call)
        )
    )

    total: int = (
        await db.execute(select(func.count()).select_from(q.subquery()))
    ).scalar_one()

    rows = (
        await db.execute(q.offset((page - 1) * size).limit(size))
    ).all()

    items = [
        AvailableContainerItem(
            container_number=item.container_number,
            cargo_item_id=item.id,
            bill_of_lading_number=item.bill_of_lading_number,
            consignee_name=item.consignee_name,
            container_size=item.container_size.value,
            cargo_type=item.cargo_type.value,
            weight_kg=float(item.weight_kg),
            manifest_number=item.manifest.manifest_number,
            vessel_name=item.manifest.vessel_call.vessel_name,
            available_since=event.event_time,
        )
        for item, event in rows
    ]

    return AvailableContainerList(
        items=items,
        total=total,
        page=page,
        size=size,
        pages=max(1, (total + size - 1) // size),
    )


# =============================================================================
# GET /search
# =============================================================================

@router.get(
    "/search",
    response_model=list[SearchResult],
    summary="Search containers",
    description=(
        "Search by bill-of-lading number, cargo manifest number, or vessel name. "
        "At least one query parameter must be provided.  Returns up to 50 matches.\n\n"
        "**Role access:** All authenticated roles."
    ),
)
async def search_containers(
    bill_of_lading: Optional[str] = Query(None, description="Exact or partial B/L number."),
    manifest_number: Optional[str] = Query(None, description="Exact cargo manifest number."),
    vessel_name: Optional[str] = Query(None, description="Partial vessel name (case-insensitive)."),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _rl: None = Depends(_rate_limit),
) -> list[SearchResult]:
    from app.models.container_event import ContainerEvent
    from sqlalchemy import func

    if not any([bill_of_lading, manifest_number, vessel_name]):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error": "no_search_criteria",
                "message": (
                    "At least one search parameter is required: "
                    "bill_of_lading, manifest_number, or vessel_name. "
                    "يجب تقديم معيار بحث واحد على الأقل"
                ),
            },
        )

    conditions = []
    if bill_of_lading:
        conditions.append(CargoItem.bill_of_lading_number.ilike(f"%{bill_of_lading}%"))
    if manifest_number:
        conditions.append(CargoManifest.manifest_number == manifest_number)
    if vessel_name:
        conditions.append(VesselCall.vessel_name.ilike(f"%{vessel_name}%"))

    # Latest event per cargo_item subquery
    latest_sq = (
        select(
            ContainerEvent.cargo_item_id,
            ContainerEvent.status.label("latest_status"),
        )
        .distinct(ContainerEvent.cargo_item_id)
        .order_by(
            ContainerEvent.cargo_item_id,
            ContainerEvent.event_time.desc(),
        )
        .subquery("latest_status")
    )

    rows = (
        await db.execute(
            select(CargoItem, CargoManifest, VesselCall, latest_sq.c.latest_status)
            .join(CargoManifest, CargoItem.manifest_id == CargoManifest.id)
            .join(VesselCall, CargoManifest.vessel_call_id == VesselCall.id)
            .outerjoin(latest_sq, latest_sq.c.cargo_item_id == CargoItem.id)
            .where(and_(*conditions))
            .limit(50)
        )
    ).all()

    return [
        SearchResult(
            container_number=item.container_number,
            cargo_item_id=item.id,
            current_status=latest_status or ContainerStatus.MANIFESTED,
            customs_status=item.customs_status,
            bill_of_lading_number=item.bill_of_lading_number,
            consignee_name=item.consignee_name,
            manifest_number=manifest.manifest_number,
            vessel_name=vessel.vessel_name,
            voyage_number=vessel.voyage_number,
        )
        for item, manifest, vessel, latest_status in rows
    ]


# =============================================================================
# GET /{number} — current status (cached)
# =============================================================================

@router.get(
    "/{container_number}",
    response_model=ContainerStatusView,
    summary="Track container",
    # 60/minute per IP — freight forwarders and trucking companies poll this
    # endpoint frequently; IP-based limiting prevents a single integration
    # script from consuming all available DB connections.
    description=(
        "Returns the current physical port status and customs clearance status for "
        "a container.  Results are cached for 120 seconds.\n\n"
        "The container number must be a valid ISO 6346 identifier: "
        "3 owner letters + equipment category (U/J/Z) + 6 serial digits + "
        "1 check digit (e.g. `MSDU0000000`).\n\n"
        "**Role access:** All authenticated roles."
    ),
    responses={
        200: {"description": "Container found."},
        400: {"description": "Invalid ISO 6346 container number."},
        404: {"description": "No active cargo record for this container."},
    },
)
@limiter.limit("60/minute")
async def get_container_status(
    request: Request,
    container_number: str,
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
    current_user: User = Depends(get_current_user),
    _rl: None = Depends(_rate_limit),
) -> ContainerStatusView:
    cn = _assert_valid_number(container_number)
    try:
        view = await container_service.get_container_status(cn, db, redis)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail={"error": "invalid_container_number", "message": str(exc)})
    if view is None:
        raise _not_found(cn)
    return view


# =============================================================================
# GET /{number}/history — full event history
# =============================================================================

@router.get(
    "/{container_number}/history",
    response_model=ContainerStatusView,
    summary="Full container status history",
    description=(
        "Returns the complete list of status-transition events for a container, "
        "ordered chronologically.  Not cached — always reads from the database.\n\n"
        "**Role access:** All authenticated roles."
    ),
    responses={
        200: {"description": "Container history found."},
        400: {"description": "Invalid ISO 6346 container number."},
        404: {"description": "No active cargo record for this container."},
    },
)
async def get_container_history(
    container_number: str,
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
    current_user: User = Depends(get_current_user),
    _rl: None = Depends(_rate_limit),
) -> ContainerStatusView:
    cn = _assert_valid_number(container_number)
    try:
        view = await container_service.get_container_status(
            cn, db, redis, include_history=True
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail={"error": "invalid_container_number", "message": str(exc)})
    if view is None:
        raise _not_found(cn)
    return view


# =============================================================================
# POST /{number}/status — record status transition (OPERATOR / ADMIN)
# =============================================================================

@router.post(
    "/{container_number}/status",
    response_model=ContainerStatusView,
    status_code=status.HTTP_200_OK,
    summary="Record container status transition",
    description=(
        "Records a physical status change for a container.  Enforces the lifecycle "
        "order and rejects invalid transitions.\n\n"
        "**Lifecycle order:**\n"
        "`MANIFESTED → DISCHARGED → YARD_IN → CUSTOMS_CLEARED "
        "→ AVAILABLE_FOR_PICKUP → GATE_OUT → DELIVERED`\n\n"
        "Side effects:\n"
        "- `CUSTOMS_CLEARED` → sets `customs_status = CLEARED` on the cargo item\n"
        "- `AVAILABLE_FOR_PICKUP` → sets `customs_status = DUTY_PAID`\n"
        "- All transitions publish a `STATUS_UPDATED` event to `container.releases`\n\n"
        "**Role access:** OPERATOR, ADMIN"
    ),
    responses={
        200: {"description": "Transition applied; updated container view returned."},
        400: {"description": "Invalid container number or illegal status transition."},
        404: {"description": "Container not found."},
    },
)
async def update_container_status(
    container_number: str,
    body: StatusUpdateRequest,
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
    kafka: AIOKafkaProducer = Depends(get_kafka),
    current_user: User = Depends(
        require_roles(UserRole.OPERATOR, UserRole.ADMIN)
    ),
    _rl: None = Depends(_rate_limit),
) -> ContainerStatusView:
    cn = _assert_valid_number(container_number)
    log = logger.bind(
        container=cn,
        new_status=body.status.value,
        operator=str(current_user.id),
    )

    try:
        view = await container_service.update_container_status(
            cn,
            body.status,
            location=body.location,
            notes=body.notes,
            operator_id=current_user.id,
            event_time=body.event_time,
            db=db,
            redis=redis,
            kafka=kafka,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": "invalid_transition", "message": str(exc)},
        )
    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "container_not_found", "message": str(exc)},
        )

    log.info("container_status_updated", new_status=body.status.value)
    return view


# =============================================================================
# POST /{number}/notify — pickup notification to consignee
# =============================================================================

@router.post(
    "/{container_number}/notify",
    response_model=NotifyResponse,
    status_code=status.HTTP_200_OK,
    summary="Send pickup notification to consignee",
    description=(
        "Triggers a pickup notification for the consignee of a container that has "
        "reached `AVAILABLE_FOR_PICKUP` status.\n\n"
        "**Note:** Actual email/SMS delivery is handled by the notification service "
        "(Week 7 roadmap item). This endpoint validates the container state, "
        "logs the notification request, and returns an acknowledgement.\n\n"
        "**Role access:** AGENT, OPERATOR, ADMIN"
    ),
    responses={
        200: {"description": "Notification queued."},
        400: {"description": "Container is not yet available for pickup."},
        404: {"description": "Container not found."},
    },
)
async def notify_consignee(
    container_number: str,
    body: NotifyRequest,
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
    current_user: User = Depends(
        require_roles(UserRole.AGENT, UserRole.OPERATOR, UserRole.ADMIN)
    ),
    _rl: None = Depends(_rate_limit),
) -> NotifyResponse:
    cn = _assert_valid_number(container_number)

    try:
        view = await container_service.get_container_status(cn, db, redis)
    except ValueError as exc:
        raise HTTPException(status_code=400,
                            detail={"error": "invalid_container_number", "message": str(exc)})

    if view is None:
        raise _not_found(cn)

    if view.current_status != ContainerStatus.AVAILABLE_FOR_PICKUP:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error": "container_not_available",
                "message": (
                    f"Container '{cn}' is in '{view.current_status.value}' status. "
                    "Notifications can only be sent once the container is "
                    "AVAILABLE_FOR_PICKUP. "
                    "يمكن إرسال الإشعار فقط عندما تكون الحاوية جاهزة للاستلام"
                ),
                "current_status": view.current_status.value,
            },
        )

    # TODO (Week 7): dispatch actual email/SMS via notification service
    # For now: log the intent and return a confirmation.
    now = datetime.now(timezone.utc)
    logger.info(
        "container_notify_requested",
        container=cn,
        consignee=view.consignee_name,
        manifest=view.manifest_number,
        requested_by=str(current_user.id),
    )

    custom_note = f" | {body.message}" if body.message else ""
    return NotifyResponse(
        container_number=cn,
        consignee_name=view.consignee_name,
        notified_at=now,
        message=(
            f"Pickup notification queued for {view.consignee_name}. "
            f"Container {cn} is available at {view.current_location or 'the port terminal'}."
            f"{custom_note}"
        ),
    )
