"""Abstract base model shared by every PCS table."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class PCSBase(Base):
    """Abstract base for all PCS ORM models.

    Provides:
    - ``id``         UUID primary key, generated in Python so the application
                     knows the ID before the INSERT. This allows Kafka events
                     to carry the resource ID before the DB write completes.
    - ``created_at`` Server-set on INSERT; never changes.
    - ``updated_at`` Server-set on INSERT; SQLAlchemy updates it on every ORM
                     flush. Bulk Core-style UPDATEs must set it explicitly.
    """

    __abstract__ = True

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
