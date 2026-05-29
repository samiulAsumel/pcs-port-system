"""Pydantic v2 schemas for vessel call request / response payloads.

Kept separate from ORM models so the API contract can evolve independently
of the database schema.  All schemas imported here for `from app.schemas.vessel
import ...` convenience.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.vessel import VesselPurpose, VesselStatus, VesselType


# =============================================================================
# Request schemas
# =============================================================================

class VesselCallCreate(BaseModel):
    """Payload a shipping agent submits when registering a pre-arrival notification.

    Saudi port regulations require this notification at least 72 hours before
    the vessel's ETA.  The system accepts updates to ETA/ETD via VesselCallUpdate
    after initial submission.
    """

    imo_number: str = Field(
        ...,
        description="IMO vessel identification number — exactly 7 digits (e.g., '9321483')",
        examples=["9321483"],
    )
    vessel_name: str = Field(..., min_length=1, max_length=100, examples=["EVER GIVEN"])
    vessel_type: VesselType
    # ISO 3166-1 alpha-2 flag state (2 uppercase letters)
    flag_state: str = Field(
        ...,
        min_length=2,
        max_length=2,
        description="ISO 3166-1 alpha-2 flag state code (e.g., 'PA', 'LR', 'SA')",
        examples=["PA"],
    )
    loa: Decimal = Field(
        ..., gt=0,
        description="Length Overall in metres",
        examples=[["400.00"]],
    )
    beam: Decimal = Field(..., gt=0, description="Breadth moulded in metres", examples=["59.00"])
    draft_max: Decimal = Field(..., gt=0, description="Structural maximum draft in metres", examples=["16.00"])
    draft_arrival: Decimal = Field(
        ..., gt=0,
        description="Actual laden draft at time of arrival in metres — must not exceed draft_max",
        examples=["14.50"],
    )
    gross_tonnage: int = Field(..., gt=0, examples=[220000])
    net_tonnage: int = Field(..., gt=0, examples=[110000])
    # The Stakeholder responsible for port coordination and dues settlement.
    # AGENT role users: must match their own stakeholder_id.
    # ADMIN / OPERATOR: may specify any registered shipping agent.
    shipping_agent_id: uuid.UUID
    eta: datetime = Field(
        ...,
        description="Estimated Time of Arrival in UTC.  Must be at least 24 hours from now.",
    )
    etd: datetime = Field(..., description="Estimated Time of Departure in UTC.")
    voyage_number: str = Field(..., min_length=1, max_length=20, examples=["0WB1JW8MA"])
    last_port: str = Field(
        ..., min_length=1, max_length=100,
        description="Previous port of call — UN LOCODE preferred (e.g., 'AEDXB')",
        examples=["AEDXB"],
    )
    next_port: str = Field(
        ..., min_length=1, max_length=100,
        description="Next port after departure — UN LOCODE preferred",
        examples=["CNSHA"],
    )
    purpose: VesselPurpose

    # ── Validators ───────────────────────────────────────────────────────────

    @field_validator("imo_number")
    @classmethod
    def validate_imo_number(cls, v: str) -> str:
        if not re.match(r"^\d{7}$", v.strip()):
            raise ValueError(
                "IMO number must be exactly 7 digits (e.g., '9321483'). "
                "رقم IMO يجب أن يتكون من 7 أرقام فقط"
            )
        return v.strip()

    @field_validator("flag_state")
    @classmethod
    def validate_flag_state(cls, v: str) -> str:
        if not re.match(r"^[A-Za-z]{2}$", v):
            raise ValueError(
                "Flag state must be a 2-letter ISO 3166-1 alpha-2 code (e.g., 'SA', 'PA'). "
                "رمز دولة العلم يجب أن يتكون من حرفين"
            )
        return v.upper()

    @field_validator("vessel_name")
    @classmethod
    def normalise_vessel_name(cls, v: str) -> str:
        return v.strip().upper()

    @model_validator(mode="after")
    def draft_within_structural_max(self) -> "VesselCallCreate":
        if self.draft_arrival is not None and self.draft_max is not None:
            if self.draft_arrival > self.draft_max:
                raise ValueError(
                    f"Arrival draft ({self.draft_arrival} m) cannot exceed the structural "
                    f"maximum draft ({self.draft_max} m). Verify the load condition. "
                    f"غاطس الوصول لا يمكن أن يتجاوز الحد الأقصى الهيكلي"
                )
        return self

    @model_validator(mode="after")
    def etd_must_follow_eta(self) -> "VesselCallCreate":
        if self.eta is not None and self.etd is not None:
            if self.etd <= self.eta:
                raise ValueError(
                    "Estimated departure (ETD) must be later than estimated arrival (ETA). "
                    "وقت المغادرة المقدر يجب أن يكون بعد وقت الوصول المقدر"
                )
        return self

    @model_validator(mode="after")
    def beam_less_than_loa(self) -> "VesselCallCreate":
        if self.beam is not None and self.loa is not None:
            if self.beam >= self.loa:
                raise ValueError(
                    "Vessel beam cannot equal or exceed its Length Overall (LOA). "
                    "عرض السفينة لا يمكن أن يساوي أو يتجاوز طولها الإجمالي"
                )
        return self


class VesselCallUpdate(BaseModel):
    """Fields a shipping agent may revise after the initial pre-arrival notification.

    All fields are optional — only the provided fields are updated.
    A vessel call in DEPARTED or CANCELLED status cannot be updated.
    """

    eta: Optional[datetime] = Field(
        None,
        description="Revised Estimated Time of Arrival (UTC). "
                    "Notify Port Authority VTS immediately on ETA changes > 2 hours.",
    )
    etd: Optional[datetime] = Field(None, description="Revised Estimated Time of Departure (UTC).")
    draft_arrival: Optional[Decimal] = Field(
        None, gt=0,
        description="Updated laden draft in metres — must not exceed the draft_max on record.",
    )
    berth_assigned: Optional[str] = Field(
        None, max_length=20,
        description="Berth code set by the port planner (e.g., 'N-12', 'SQ-4'). "
                    "Normally written by port staff, not the agent.",
    )

    @model_validator(mode="after")
    def at_least_one_field(self) -> "VesselCallUpdate":
        if all(v is None for v in self.model_dump().values()):
            raise ValueError(
                "At least one field must be provided for an update. "
                "يجب تقديم حقل واحد على الأقل للتحديث"
            )
        return self


class VesselStatusUpdate(BaseModel):
    """Payload for an operational status transition.

    Only port staff (OPERATOR, ADMIN) may call the status endpoint.
    The valid transition graph is::

        EXPECTED → AT_ANCHORAGE → BERTHED → DEPARTED
              ↘           ↘         ↘
              CANCELLED   CANCELLED  CANCELLED
    """

    status: VesselStatus = Field(..., description="Target status for this vessel call.")
    timestamp: datetime = Field(
        ...,
        description="UTC time when the physical event occurred "
                    "(e.g., pilot boarding, lines made fast).",
    )
    changed_by: str = Field(
        ..., min_length=1, max_length=100,
        description="Username or system identifier that triggered the change.",
    )
    notes: Optional[str] = Field(
        None, max_length=500,
        description="Operational note for the port log "
                    "(e.g., 'Lines made fast at 14:32, berth N-12 starboard side to').",
    )


# =============================================================================
# Response schemas
# =============================================================================

class VesselCallResponse(BaseModel):
    """Complete vessel call representation returned to all API consumers."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    imo_number: str
    vessel_name: str
    vessel_type: VesselType
    flag_state: str
    loa: Decimal
    beam: Decimal
    draft_max: Decimal
    draft_arrival: Decimal
    gross_tonnage: int
    net_tonnage: int
    shipping_agent_id: uuid.UUID
    eta: datetime
    ata: Optional[datetime] = None
    etd: datetime
    atd: Optional[datetime] = None
    berth_assigned: Optional[str] = None
    status: VesselStatus
    voyage_number: str
    last_port: str
    next_port: str
    purpose: VesselPurpose
    created_at: datetime
    updated_at: datetime


class VesselCallListResponse(BaseModel):
    """Paginated list of vessel calls."""

    items: list[VesselCallResponse]
    total: int = Field(..., description="Total number of vessel calls matching the filter.")
    page: int = Field(..., description="Current page number (1-based).")
    size: int = Field(..., description="Number of items per page.")
    pages: int = Field(..., description="Total number of pages.")
