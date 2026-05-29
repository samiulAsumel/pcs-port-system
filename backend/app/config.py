from __future__ import annotations

from enum import Enum
from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class AISProvider(str, Enum):
    MARINETRAFFIC = "MARINETRAFFIC"
    AISHUB        = "AISHUB"
    SPIRE         = "SPIRE"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── Database ────────────────────────────────────────────────────────────
    DATABASE_URL: str
    # pcs_audit DB — separate instance, INSERT-only role, 7-year retention.
    # Defaults to replacing the database name in DATABASE_URL for local dev.
    AUDIT_DATABASE_URL: str = ""

    # ── Redis ───────────────────────────────────────────────────────────────
    REDIS_URL: str

    # ── Kafka ───────────────────────────────────────────────────────────────
    KAFKA_BROKERS: str          # comma-separated broker addresses
    KAFKA_USERNAME: str
    KAFKA_PASSWORD: str
    KAFKA_SECURITY_PROTOCOL: str = "SASL_SSL"
    KAFKA_SASL_MECHANISM: str = "SCRAM-SHA-512"

    # ── JWT ─────────────────────────────────────────────────────────────────
    SECRET_KEY: str
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

    # ── AIS integration ─────────────────────────────────────────────────────
    AIS_API_KEY: str = ""
    AIS_UPDATE_INTERVAL_MINUTES: int = 15
    AIS_ETA_DEVIATION_THRESHOLD_MINUTES: int = 30
    AIS_PROVIDER: AISProvider = AISProvider.MARINETRAFFIC

    # ── ZATCA / Fasah integration ────────────────────────────────────────────
    ZATCA_CLIENT_ID: str = ""
    ZATCA_CLIENT_SECRET: str = ""
    # Saudi National ID of the authorised submitter — required on every request
    ZATCA_SAUDI_NIC: str = ""
    # Shared secret ZATCA uses to sign webhook callbacks (HMAC-SHA256)
    ZATCA_WEBHOOK_SECRET: str = ""
    # True → MockZATCACustomsService (no outbound HTTP); set False in production
    ZATCA_USE_MOCK: bool = True

    # ── AWS SES email ────────────────────────────────────────────────────────
    # "noreply@port.sa" or the SES-verified domain identity
    SES_FROM_EMAIL: str = ""
    SES_AWS_REGION: str = "me-south-1"

    # ── Unifonic SMS / WhatsApp (Saudi Arabia gateway) ────────────────────────
    # App SID from https://portal.unifonic.com — required for both SMS and WA
    UNIFONIC_APP_SID:    str = ""
    UNIFONIC_SENDER_ID:  str = "PORTPCS"   # registered sender name (≤ 11 chars)

    # ── Meta WhatsApp Business Cloud API (fallback if Unifonic not configured) ──
    WHATSAPP_API_TOKEN:        str = ""   # permanent system-user access token
    WHATSAPP_PHONE_NUMBER_ID:  str = ""   # numeric ID from Meta Business Manager

    # ── Port contact info — injected into notification templates ──────────────
    PORT_NAME:  str = "King Abdulaziz Port, Dammam"
    PORT_PHONE: str = "+96638123456"

    # ── Notification feature flag ─────────────────────────────────────────────
    # False → no outbound sends; log entries written with status=PENDING
    NOTIFICATIONS_ENABLED: bool = True

    # ── Application ─────────────────────────────────────────────────────────
    ENVIRONMENT: Literal["development", "staging", "production"] = "development"
    LOG_LEVEL: str = "INFO"
    CORS_ORIGINS: str = "http://localhost:3000"  # comma-separated

    # ── Derived helpers ──────────────────────────────────────────────────────

    @property
    def audit_database_url(self) -> str:
        """Return the audit DB URL with asyncpg driver.

        Falls back to DATABASE_URL with 'pcs_core' replaced by 'pcs_audit'
        for local development where a single Postgres instance holds both DBs.
        """
        url = self.AUDIT_DATABASE_URL or self.DATABASE_URL.replace(
            "/pcs_core", "/pcs_audit"
        )
        if url.startswith("postgresql://"):
            url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
        return url

    @property
    def zatca_base_url(self) -> str:
        """Return the live or sandbox ZATCA Fasah API base URL."""
        if self.ENVIRONMENT == "production":
            return "https://api.fasah.sa/api/v1"
        return "https://sandbox.fasah.sa/api/v1"

    @property
    def async_database_url(self) -> str:
        """Return DATABASE_URL with the asyncpg driver scheme."""
        url = self.DATABASE_URL
        if url.startswith("postgresql://"):
            return url.replace("postgresql://", "postgresql+asyncpg://", 1)
        return url  # already uses postgresql+asyncpg:// or a test DSN

    @property
    def kafka_brokers_list(self) -> list[str]:
        return [b.strip() for b in self.KAFKA_BROKERS.split(",")]

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",")]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
