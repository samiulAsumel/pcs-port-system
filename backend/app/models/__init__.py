"""SQLAlchemy ORM models for the PCS Port Community System.

Import order matters: models with circular FKs (Stakeholder ↔ User) must all
be imported before Alembic autogenerate or Base.metadata.create_all() runs.
Importing this package guarantees all mappers are registered.
"""

from app.models.base import PCSBase
from app.models.stakeholder import Stakeholder, StakeholderType
from app.models.user import User, UserRole
from app.models.vessel import VesselCall, VesselPurpose, VesselStatus, VesselType
from app.models.cargo import (
    CargoItem,
    CargoManifest,
    CargoType,
    ContainerSize,
    ItemCustomsStatus,
    ManifestCustomsStatus,
    SubmissionMethod,
    SubmissionStatus,
)
from app.models.container_event import ContainerEvent, ContainerStatus
from app.models.notification import (
    NotificationChannel,
    NotificationLog,
    NotificationStatus,
    NotificationTemplate,
)

__all__ = [
    "PCSBase",
    "Stakeholder",
    "StakeholderType",
    "User",
    "UserRole",
    "VesselCall",
    "VesselType",
    "VesselStatus",
    "VesselPurpose",
    "CargoManifest",
    "CargoItem",
    "SubmissionMethod",
    "SubmissionStatus",
    "ManifestCustomsStatus",
    "ContainerSize",
    "CargoType",
    "ItemCustomsStatus",
    "ContainerEvent",
    "ContainerStatus",
    "NotificationChannel",
    "NotificationStatus",
    "NotificationTemplate",
    "NotificationLog",
]
