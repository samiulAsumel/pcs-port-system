"""Notification service — email, SMS, and WhatsApp delivery for PCS stakeholders.

Architecture
------------
Three thin channel adapters handle the actual wire transport:

  _SESAdapter       AWS Simple Email Service (boto3 wrapped in asyncio.to_thread)
  _UnifonicAdapter  Unifonic REST API — dominant Saudi SMS / WhatsApp gateway
  _WhatsAppAdapter  Meta WhatsApp Business Cloud API (direct Graph API call)

NotificationService sits above them and provides:
  1. Template resolution  — DB lookup (10-min Redis cache) + hardcoded fallback
  2. Safe rendering       — missing {placeholders} left as-is, never raise
  3. Retry with backoff   — up to 3 attempts (5 s → 30 s delays)
  4. Notification log     — one DB row per send attempt (SENT or FAILED)

High-level event methods
------------------------
Callers (the Kafka consumer) call exactly one of:

  send_vessel_eta_update()
  send_vessel_call_approved()
  send_customs_clearance()       — covers CLEARED / HELD / INSPECTION
  send_container_available()
  send_delivery_order()          — email with PDF delivery order attachment

All methods are non-fatal: a delivery failure is logged and silently swallowed
so that notification errors never affect core port operations.

Delivery order PDF
------------------
Generated with reportlab.  The PDF includes container details, consignee,
release validity, and an official stamp placeholder.  Suitable for printing
and presenting at the port gate.

NOTIFICATIONS_ENABLED=false
----------------------------
Setting this flag skips all outbound sends but still writes the log row
(status=PENDING) so operators can track which events were suppressed.
"""

from __future__ import annotations

import asyncio
import io
import json
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

import boto3
import httpx
import structlog
from botocore.exceptions import BotoCoreError, ClientError
from redis.asyncio import Redis
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.notification import (
    NotificationChannel,
    NotificationLog,
    NotificationStatus,
    NotificationTemplate,
)

logger = structlog.get_logger(__name__)

# ─── Constants ────────────────────────────────────────────────────────────────

_TMPL_CACHE_PREFIX = "pcs:notif:tmpl:"
_TMPL_CACHE_TTL    = 600    # 10 minutes — templates change rarely
_MAX_RETRIES       = 3
_RETRY_DELAYS      = (5.0, 30.0)   # seconds before attempt 2 and 3

# Unifonic REST endpoint (Saudi Arabia SMS / WhatsApp gateway)
_UNIFONIC_SMS_URL      = "https://el.cloud.unifonic.com/rest/SMS/messages"
_UNIFONIC_WHATSAPP_URL = "https://el.cloud.unifonic.com/rest/WhatsApp/messages"

# Meta WhatsApp Business Cloud API
_WHATSAPP_API_BASE = "https://graph.facebook.com/v17.0"


# =============================================================================
# Hardcoded fallback templates
# Used when the DB has no matching active template.  Keyed by
# (event_type, channel_value, language).
# =============================================================================

_DEFAULT_TEMPLATES: dict[tuple[str, str, str], dict[str, str]] = {
    # ── Vessel ETA update ─────────────────────────────────────────────────────
    ("VESSEL_ETA_UPDATED", "EMAIL", "en"): {
        "subject": "ETA Update: {vessel_name} / Voyage {voyage_number}",
        "body": (
            "Dear {recipient_name},\n\n"
            "This is an automated notification from {port_name}.\n\n"
            "Vessel {vessel_name} (IMO {imo_number}, Voyage {voyage_number}) "
            "ETA has been updated:\n"
            "  Previous ETA: {old_eta}\n"
            "  New ETA:      {new_eta}\n"
            "  Source: AIS real-time feed\n\n"
            "Please update your operational planning accordingly.\n\n"
            "Port Operations Centre\n"
            "{port_name}\n"
            "Tel: {port_phone}"
        ),
    },
    ("VESSEL_ETA_UPDATED", "EMAIL", "ar"): {
        "subject": "تحديث وقت الوصول: {vessel_name} / الرحلة {voyage_number}",
        "body": (
            "عزيزي {recipient_name}،\n\n"
            "هذا إشعار آلي من {port_name}.\n\n"
            "تم تحديث وقت الوصول المتوقع للسفينة {vessel_name} "
            "(IMO {imo_number}، الرحلة {voyage_number}):\n"
            "  وقت الوصول السابق: {old_eta}\n"
            "  وقت الوصول الجديد: {new_eta}\n"
            "  المصدر: نظام تتبع السفن AIS\n\n"
            "يرجى تحديث خططكم التشغيلية وفقاً لذلك.\n\n"
            "مركز عمليات الميناء\n"
            "{port_name}\n"
            "هاتف: {port_phone}"
        ),
    },
    # ── Vessel call approved ──────────────────────────────────────────────────
    ("VESSEL_CALL_APPROVED", "EMAIL", "en"): {
        "subject": "Vessel Call Approved: {vessel_name} / Voyage {voyage_number}",
        "body": (
            "Dear {recipient_name},\n\n"
            "Your vessel call for {vessel_name} (Voyage {voyage_number}) "
            "has been approved.\n\n"
            "  ETA:   {eta}\n"
            "  Berth: {berth_assigned}\n\n"
            "All cargo manifests must be submitted at least 24 hours before arrival.\n\n"
            "Port Operations Centre\n"
            "{port_name}"
        ),
    },
    ("VESSEL_CALL_APPROVED", "EMAIL", "ar"): {
        "subject": "تم الموافقة على نداء السفينة: {vessel_name} / الرحلة {voyage_number}",
        "body": (
            "عزيزي {recipient_name}،\n\n"
            "تم الموافقة على نداء السفينة {vessel_name} (الرحلة {voyage_number}).\n\n"
            "  وقت الوصول المتوقع: {eta}\n"
            "  الرصيف: {berth_assigned}\n\n"
            "يجب تقديم جميع بيانات الشحن قبل 24 ساعة من الوصول.\n\n"
            "مركز عمليات الميناء\n"
            "{port_name}"
        ),
    },
    # ── Customs cleared ───────────────────────────────────────────────────────
    ("CUSTOMS_CLEARED", "EMAIL", "en"): {
        "subject": "Customs Cleared: Container {container_number}",
        "body": (
            "Dear {recipient_name},\n\n"
            "Container {container_number} (B/L {bl_number}) has been "
            "cleared by ZATCA Saudi Customs.\n\n"
            "  Clearance reference: {zatca_reference}\n"
            "  Duties assessed:     SAR {duties_sar}\n"
            "  Available at:        {port_name}\n\n"
            "The container is now available for pickup once the release order "
            "is issued.  You will receive a separate notification when "
            "it reaches AVAILABLE FOR PICKUP status.\n\n"
            "Port Operations Centre\n"
            "{port_name}\n"
            "Tel: {port_phone}"
        ),
    },
    ("CUSTOMS_CLEARED", "EMAIL", "ar"): {
        "subject": "تم التخليص الجمركي: الحاوية {container_number}",
        "body": (
            "عزيزي {recipient_name}،\n\n"
            "تم تخليص الحاوية {container_number} (بوليصة الشحن {bl_number}) "
            "من قِبَل هيئة الزكاة والضريبة والجمارك.\n\n"
            "  مرجع التخليص: {zatca_reference}\n"
            "  الرسوم الجمركية: {duties_sar} ريال سعودي\n"
            "  المتاحة في: {port_name}\n\n"
            "ستتمكن من استلام الحاوية بعد إصدار أمر التسليم.\n"
            "ستتلقى إشعاراً منفصلاً عندما تصبح الحاوية متاحة للاستلام.\n\n"
            "مركز عمليات الميناء\n"
            "{port_name}\n"
            "هاتف: {port_phone}"
        ),
    },
    ("CUSTOMS_CLEARED", "SMS", "ar"): {
        "subject": "",
        "body": (
            "ميناء {port_name}: تم تخليص الحاوية {container_number} جمركياً. "
            "مرجع: {zatca_reference}. "
            "ستتلقى إشعاراً عند توفرها للاستلام."
        ),
    },
    # ── Customs held ─────────────────────────────────────────────────────────
    ("CUSTOMS_HELD", "EMAIL", "en"): {
        "subject": "Customs Hold: Container {container_number} — Action Required",
        "body": (
            "Dear {recipient_name},\n\n"
            "Container {container_number} (B/L {bl_number}) has been placed "
            "on customs hold by ZATCA.\n\n"
            "  Reason:           {hold_reason}\n"
            "  ZATCA reference:  {zatca_reference}\n\n"
            "Please contact our customs liaison office immediately:\n"
            "  Tel: {port_phone}\n"
            "  Reference: {zatca_reference}\n\n"
            "يرجى التواصل مع مكتب الاتصال الجمركي بالميناء فوراً.\n\n"
            "Port Operations Centre\n"
            "{port_name}"
        ),
    },
    ("CUSTOMS_HELD", "SMS", "ar"): {
        "subject": "",
        "body": (
            "ميناء {port_name}: الحاوية {container_number} موقوفة جمركياً. "
            "يرجى الاتصال بـ {port_phone} مرجع {zatca_reference}."
        ),
    },
    # ── Customs inspection ────────────────────────────────────────────────────
    ("CUSTOMS_INSPECTION", "EMAIL", "en"): {
        "subject": "Physical Inspection Required: Container {container_number}",
        "body": (
            "Dear {recipient_name},\n\n"
            "Container {container_number} (B/L {bl_number}) has been "
            "selected by ZATCA for physical inspection.\n\n"
            "  Inspection location: {inspection_location}\n"
            "  ZATCA reference:     {zatca_reference}\n\n"
            "Please arrange for your customs broker to be present.\n"
            "Contact our customs desk: {port_phone}\n\n"
            "الحاوية {container_number} مطلوب تفتيشها جمركياً.\n"
            "الموقع: {inspection_location}\n\n"
            "Port Operations Centre\n"
            "{port_name}"
        ),
    },
    ("CUSTOMS_INSPECTION", "SMS", "ar"): {
        "subject": "",
        "body": (
            "ميناء {port_name}: الحاوية {container_number} مطلوب تفتيشها جمركياً "
            "في {inspection_location}. للاستفسار: {port_phone}."
        ),
    },
    # ── Container available for pickup ────────────────────────────────────────
    ("CONTAINER_AVAILABLE", "SMS", "ar"): {
        "subject": "",
        "body": (
            "ميناء {port_name}: الحاوية {container_number} متاحة للاستلام "
            "من بوابة {gate_number}. صالحة حتى {valid_until}. "
            "للاستفسار: {port_phone}."
        ),
    },
    ("CONTAINER_AVAILABLE", "SMS", "en"): {
        "subject": "",
        "body": (
            "{port_name}: Container {container_number} is ready for pickup "
            "at Gate {gate_number}. Valid until {valid_until}. "
            "Info: {port_phone}."
        ),
    },
    ("CONTAINER_AVAILABLE", "WHATSAPP", "ar"): {
        "subject": "",
        "body": (
            "مرحباً {consignee_name}،\n\n"
            "الحاوية *{container_number}* متاحة للاستلام من {port_name}.\n\n"
            "• البوابة: {gate_number}\n"
            "• صالحة حتى: {valid_until}\n"
            "• بوليصة الشحن: {bl_number}\n\n"
            "للاستفسار: {port_phone}"
        ),
    },
    ("CONTAINER_AVAILABLE", "EMAIL", "en"): {
        "subject": "Container {container_number} Available for Pickup",
        "body": (
            "Dear {consignee_name},\n\n"
            "Your container {container_number} (B/L {bl_number}) is now "
            "available for pickup at {port_name}.\n\n"
            "  Gate:       {gate_number}\n"
            "  Valid until: {valid_until}\n\n"
            "Please bring this notification and your delivery order to the gate.\n\n"
            "Port Operations Centre\n"
            "{port_name}\n"
            "Tel: {port_phone}"
        ),
    },
    # ── Delivery order ────────────────────────────────────────────────────────
    ("DELIVERY_ORDER", "EMAIL", "en"): {
        "subject": "Delivery Order: Container {container_number} / B/L {bl_number}",
        "body": (
            "Dear {consignee_name},\n\n"
            "Please find attached the Delivery Order for:\n\n"
            "  Container:   {container_number}\n"
            "  B/L Number:  {bl_number}\n"
            "  Release Date: {release_date}\n"
            "  Issuing Port: {port_name}\n\n"
            "Present this document at the port gate to collect your cargo.\n\n"
            "Port Operations Centre\n"
            "{port_name}"
        ),
    },
}


# =============================================================================
# Safe template renderer
# =============================================================================

class _DefaultDict(dict):
    """dict subclass that returns the key as a placeholder when missing.

    Prevents KeyError when a template uses a variable not present in the
    caller's variable dict.
    """
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def _render(template_body: str, variables: dict[str, Any]) -> str:
    """Substitute {placeholders} in *template_body* using *variables*.

    Missing keys are left as ``{key}`` rather than raising KeyError.
    """
    return template_body.format_map(_DefaultDict(variables))


# =============================================================================
# Channel adapters
# =============================================================================

class _SESAdapter:
    """AWS SES email delivery.

    boto3 is synchronous; we wrap it in asyncio.to_thread so it does not
    block the event loop.  A new boto3 client is created per call — boto3
    clients are thread-safe but not async-safe, so caching them across
    asyncio.to_thread calls is safe.
    """

    def _build_message(
        self,
        subject: str,
        body_text: str,
        attachment_bytes: Optional[bytes] = None,
        attachment_filename: Optional[str] = None,
    ) -> dict:
        """Build a boto3 send_email / send_raw_email payload."""
        if attachment_bytes is None:
            return {
                "Subject": {"Data": subject, "Charset": "UTF-8"},
                "Body": {
                    "Text": {"Data": body_text, "Charset": "UTF-8"},
                },
            }
        # Raw MIME for attachments
        import email.mime.application as mime_app
        import email.mime.multipart as mime_multi
        import email.mime.text as mime_text

        msg = mime_multi.MIMEMultipart("mixed")
        msg["Subject"] = subject
        msg.attach(mime_text.MIMEText(body_text, "plain", "utf-8"))
        part = mime_app.MIMEApplication(attachment_bytes, Name=attachment_filename)
        part["Content-Disposition"] = f'attachment; filename="{attachment_filename}"'
        msg.attach(part)
        return msg

    async def send(
        self,
        to_email: str,
        subject: str,
        body_text: str,
        attachment_bytes: Optional[bytes] = None,
        attachment_filename: Optional[str] = None,
    ) -> None:
        if not settings.SES_FROM_EMAIL:
            raise RuntimeError("SES_FROM_EMAIL is not configured")

        def _blocking() -> None:
            client = boto3.client("ses", region_name=settings.SES_AWS_REGION)
            msg_obj = self._build_message(
                subject, body_text, attachment_bytes, attachment_filename
            )
            if attachment_bytes is not None:
                import email.mime.multipart  # noqa: F401 — already imported
                msg_obj["From"] = settings.SES_FROM_EMAIL
                msg_obj["To"] = to_email
                client.send_raw_email(
                    Source=settings.SES_FROM_EMAIL,
                    Destinations=[to_email],
                    RawMessage={"Data": msg_obj.as_string()},
                )
            else:
                client.send_email(
                    Source=settings.SES_FROM_EMAIL,
                    Destination={"ToAddresses": [to_email]},
                    Message=msg_obj,
                )

        await asyncio.to_thread(_blocking)


class _UnifonicAdapter:
    """Unifonic REST API — Saudi Arabia SMS and WhatsApp gateway.

    Unifonic is the dominant Saudi telecom aggregator, natively supporting
    Arabic content and local number formats.  All Saudi mobile numbers must
    be submitted in E.164 format without the leading +, e.g. "966512345678".
    """

    async def send_sms(self, to_phone: str, body: str) -> None:
        if not settings.UNIFONIC_APP_SID:
            raise RuntimeError("UNIFONIC_APP_SID is not configured")

        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                _UNIFONIC_SMS_URL,
                data={
                    "AppSid":    settings.UNIFONIC_APP_SID,
                    "Recipient": to_phone.lstrip("+"),
                    "Body":      body,
                    "SenderID":  settings.UNIFONIC_SENDER_ID,
                },
            )
            resp.raise_for_status()
            result = resp.json()
            if not result.get("success"):
                raise RuntimeError(
                    f"Unifonic SMS rejected: {result.get('message', resp.text)}"
                )

    async def send_whatsapp(self, to_phone: str, body: str) -> None:
        if not settings.UNIFONIC_APP_SID:
            raise RuntimeError("UNIFONIC_APP_SID is not configured")

        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                _UNIFONIC_WHATSAPP_URL,
                data={
                    "AppSid":    settings.UNIFONIC_APP_SID,
                    "Recipient": to_phone.lstrip("+"),
                    "Body":      body,
                    "SenderID":  settings.UNIFONIC_SENDER_ID,
                },
            )
            resp.raise_for_status()
            result = resp.json()
            if not result.get("success"):
                raise RuntimeError(
                    f"Unifonic WhatsApp rejected: {result.get('message', resp.text)}"
                )


class _WhatsAppAdapter:
    """Meta WhatsApp Business Cloud API (direct Graph API call).

    Used as an alternative when Unifonic WhatsApp is not configured.
    Requires a Meta Business Manager account with an approved phone number.
    """

    async def send(self, to_phone: str, body: str) -> None:
        if not settings.WHATSAPP_API_TOKEN or not settings.WHATSAPP_PHONE_NUMBER_ID:
            raise RuntimeError(
                "WHATSAPP_API_TOKEN or WHATSAPP_PHONE_NUMBER_ID is not configured"
            )

        url = f"{_WHATSAPP_API_BASE}/{settings.WHATSAPP_PHONE_NUMBER_ID}/messages"
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                url,
                headers={
                    "Authorization": f"Bearer {settings.WHATSAPP_API_TOKEN}",
                    "Content-Type": "application/json",
                },
                json={
                    "messaging_product": "whatsapp",
                    "recipient_type": "individual",
                    "to": to_phone.lstrip("+"),
                    "type": "text",
                    "text": {"body": body},
                },
            )
            resp.raise_for_status()


# =============================================================================
# Delivery order PDF generation
# =============================================================================

def _generate_delivery_order_pdf(
    *,
    container_number: str,
    bl_number: str,
    consignee_name: str,
    release_date: datetime,
    do_number: str,
) -> bytes:
    """Generate a basic Delivery Order PDF using reportlab.

    Returns raw PDF bytes suitable for attaching to an email.
    The layout is designed for A4 printing at the port gate.
    """
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import (
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        rightMargin=2 * cm,
        leftMargin=2 * cm,
        topMargin=2 * cm,
        bottomMargin=2 * cm,
    )
    styles = getSampleStyleSheet()
    elements = []

    # Header
    elements.append(Paragraph(
        f"<b>{settings.PORT_NAME}</b>",
        styles["Title"],
    ))
    elements.append(Paragraph(
        "DELIVERY ORDER — أمر التسليم",
        styles["h2"],
    ))
    elements.append(Spacer(1, 0.5 * cm))

    # Reference block
    ref_data = [
        ["DO Number / رقم أمر التسليم", do_number],
        ["Issue Date / تاريخ الإصدار",  release_date.strftime("%Y-%m-%d")],
        ["Issuing Authority / جهة الإصدار", settings.PORT_NAME],
    ]
    ref_table = Table(ref_data, colWidths=[9 * cm, 9 * cm])
    ref_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), colors.lightgrey),
        ("FONTNAME",   (0, 0), (-1, -1), "Helvetica-Bold"),
        ("FONTSIZE",   (0, 0), (-1, -1), 10),
        ("ROWBACKGROUNDS", (0, 0), (-1, -1), [colors.whitesmoke, colors.white]),
        ("GRID",       (0, 0), (-1, -1), 0.5, colors.grey),
        ("PADDING",    (0, 0), (-1, -1), 6),
    ]))
    elements.append(ref_table)
    elements.append(Spacer(1, 0.5 * cm))

    # Cargo details
    cargo_data = [
        ["Field / الحقل", "Value / القيمة"],
        ["Container No. / رقم الحاوية",     container_number],
        ["Bill of Lading / بوليصة الشحن",   bl_number],
        ["Consignee / المستلم",             consignee_name],
        ["Release Valid Until / صالح حتى",  release_date.strftime("%Y-%m-%d %H:%M UTC")],
        ["Port / الميناء",                  settings.PORT_NAME],
        ["Contact / للاتصال",               settings.PORT_PHONE],
    ]
    cargo_table = Table(cargo_data, colWidths=[9 * cm, 9 * cm])
    cargo_table.setStyle(TableStyle([
        ("BACKGROUND",    (0, 0), (-1, 0), colors.HexColor("#1a3c5e")),
        ("TEXTCOLOR",     (0, 0), (-1, 0), colors.white),
        ("FONTNAME",      (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE",      (0, 0), (-1, -1), 10),
        ("ROWBACKGROUNDS",(0, 1), (-1, -1), [colors.whitesmoke, colors.white]),
        ("GRID",          (0, 0), (-1, -1), 0.5, colors.grey),
        ("PADDING",       (0, 0), (-1, -1), 6),
    ]))
    elements.append(cargo_table)
    elements.append(Spacer(1, 1 * cm))

    # Signature / stamp block
    sig_data = [
        ["Authorised Signature / التوقيع المعتمد", "Official Stamp / الختم الرسمي"],
        ["\n\n\n", "\n\n\n"],
    ]
    sig_table = Table(sig_data, colWidths=[9 * cm, 9 * cm])
    sig_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
        ("FONTNAME",   (0, 0), (-1, 0), "Helvetica-Bold"),
        ("GRID",       (0, 0), (-1, -1), 0.5, colors.grey),
        ("PADDING",    (0, 0), (-1, -1), 6),
        ("ALIGN",      (0, 0), (-1, -1), "CENTER"),
    ]))
    elements.append(sig_table)
    elements.append(Spacer(1, 0.5 * cm))
    elements.append(Paragraph(
        "<font size=8>This document is electronically generated by the Port Community "
        "System (PCS). It is valid only when presented with valid ID at the designated "
        "port gate. Tampering with this document is a criminal offence under Saudi law."
        "</font>",
        styles["Normal"],
    ))

    doc.build(elements)
    return buf.getvalue()


# =============================================================================
# Notification service
# =============================================================================

class NotificationService:
    """Orchestrates template resolution, rendering, channel dispatch, and logging."""

    def __init__(self) -> None:
        self._ses       = _SESAdapter()
        self._unifonic  = _UnifonicAdapter()
        self._whatsapp  = _WhatsAppAdapter()

    # ── Template resolution ───────────────────────────────────────────────────

    async def _resolve_template(
        self,
        event_type: str,
        channel: NotificationChannel,
        language: str,
        redis: Redis,
        db: AsyncSession,
    ) -> dict[str, str]:
        """Return {subject, body} for the given event/channel/language combo.

        Lookup order:
          1. Redis cache (pcs:notif:tmpl:{event}:{channel}:{lang})
          2. PostgreSQL notification_templates table
          3. Hardcoded _DEFAULT_TEMPLATES dict
          4. Empty subject + body with just the event name (last resort)
        """
        cache_key = f"{_TMPL_CACHE_PREFIX}{event_type}:{channel.value}:{language}"
        cached = await redis.get(cache_key)
        if cached:
            return json.loads(cached)

        result = await db.execute(
            select(NotificationTemplate).where(
                and_(
                    NotificationTemplate.event_type == event_type,
                    NotificationTemplate.channel    == channel,
                    NotificationTemplate.language   == language,
                    NotificationTemplate.is_active.is_(True),
                )
            )
        )
        tmpl = result.scalar_one_or_none()

        if tmpl is not None:
            entry = {"subject": tmpl.subject or "", "body": tmpl.body, "id": str(tmpl.id)}
            await redis.set(cache_key, json.dumps(entry), ex=_TMPL_CACHE_TTL)
            return entry

        # Hardcoded fallback
        fallback = _DEFAULT_TEMPLATES.get((event_type, channel.value, language))
        if fallback:
            return {"subject": fallback.get("subject", ""), "body": fallback["body"], "id": ""}

        logger.warning(
            "notification_template_missing",
            event_type=event_type, channel=channel.value, language=language,
        )
        return {"subject": event_type.replace("_", " ").title(), "body": event_type, "id": ""}

    # ── Logging ───────────────────────────────────────────────────────────────

    async def _log(
        self,
        db: AsyncSession,
        *,
        recipient: str,
        channel: NotificationChannel,
        event_type: str,
        template_id: Optional[str],
        status: NotificationStatus,
        error_message: Optional[str],
        retry_count: int,
        payload: dict,
    ) -> None:
        """Write one row to notification_log (non-fatal)."""
        try:
            log_entry = NotificationLog(
                recipient=recipient,
                channel=channel,
                event_type=event_type,
                template_id=uuid.UUID(template_id) if template_id else None,
                status=status,
                sent_at=datetime.now(timezone.utc) if status == NotificationStatus.SENT else None,
                error_message=error_message,
                retry_count=retry_count,
                payload_json=payload,
            )
            db.add(log_entry)
            await db.flush()
        except Exception as exc:
            logger.error("notification_log_failed", error=str(exc))

    # ── Retry wrapper ─────────────────────────────────────────────────────────

    async def _with_retry(self, coro_fn, *, label: str) -> Optional[Exception]:
        """Call coro_fn() up to _MAX_RETRIES times with backoff.

        Returns None on success, or the last exception after all retries.
        """
        last_exc: Optional[Exception] = None
        for attempt in range(_MAX_RETRIES):
            try:
                await coro_fn()
                return None
            except (BotoCoreError, ClientError, httpx.HTTPError, RuntimeError) as exc:
                last_exc = exc
                logger.warning(
                    "notification_attempt_failed",
                    label=label, attempt=attempt + 1, error=str(exc),
                )
                if attempt < _MAX_RETRIES - 1:
                    await asyncio.sleep(_RETRY_DELAYS[attempt])
        return last_exc

    # ── Core channel dispatch ─────────────────────────────────────────────────

    async def _send_email(
        self,
        *,
        to: str,
        event_type: str,
        variables: dict,
        language: str,
        db: AsyncSession,
        redis: Redis,
        attachment_bytes: Optional[bytes] = None,
        attachment_filename: Optional[str] = None,
    ) -> None:
        if not settings.NOTIFICATIONS_ENABLED:
            await self._log(
                db, recipient=to, channel=NotificationChannel.EMAIL,
                event_type=event_type, template_id=None,
                status=NotificationStatus.PENDING, error_message="notifications disabled",
                retry_count=0, payload=variables,
            )
            return

        tmpl = await self._resolve_template(
            event_type, NotificationChannel.EMAIL, language, redis, db
        )
        subject = _render(tmpl["subject"], variables)
        body    = _render(tmpl["body"],    variables)

        exc = await self._with_retry(
            lambda: self._ses.send(
                to, subject, body, attachment_bytes, attachment_filename
            ),
            label=f"email/{event_type}",
        )

        await self._log(
            db, recipient=to, channel=NotificationChannel.EMAIL,
            event_type=event_type, template_id=tmpl.get("id"),
            status=NotificationStatus.FAILED if exc else NotificationStatus.SENT,
            error_message=str(exc) if exc else None,
            retry_count=_MAX_RETRIES - 1 if exc else 0,
            payload={**variables, "subject": subject},
        )
        if exc:
            logger.error(
                "notification_email_failed", to=to, event_type=event_type, error=str(exc)
            )

    async def _send_sms(
        self,
        *,
        to: str,
        event_type: str,
        variables: dict,
        language: str,
        db: AsyncSession,
        redis: Redis,
    ) -> None:
        if not settings.NOTIFICATIONS_ENABLED:
            await self._log(
                db, recipient=to, channel=NotificationChannel.SMS,
                event_type=event_type, template_id=None,
                status=NotificationStatus.PENDING, error_message="notifications disabled",
                retry_count=0, payload=variables,
            )
            return

        tmpl = await self._resolve_template(
            event_type, NotificationChannel.SMS, language, redis, db
        )
        body = _render(tmpl["body"], variables)

        exc = await self._with_retry(
            lambda: self._unifonic.send_sms(to, body),
            label=f"sms/{event_type}",
        )

        await self._log(
            db, recipient=to, channel=NotificationChannel.SMS,
            event_type=event_type, template_id=tmpl.get("id"),
            status=NotificationStatus.FAILED if exc else NotificationStatus.SENT,
            error_message=str(exc) if exc else None,
            retry_count=_MAX_RETRIES - 1 if exc else 0,
            payload={**variables},
        )
        if exc:
            logger.error(
                "notification_sms_failed", to=to, event_type=event_type, error=str(exc)
            )

    async def _send_whatsapp(
        self,
        *,
        to: str,
        event_type: str,
        variables: dict,
        language: str,
        db: AsyncSession,
        redis: Redis,
    ) -> None:
        if not settings.NOTIFICATIONS_ENABLED:
            await self._log(
                db, recipient=to, channel=NotificationChannel.WHATSAPP,
                event_type=event_type, template_id=None,
                status=NotificationStatus.PENDING, error_message="notifications disabled",
                retry_count=0, payload=variables,
            )
            return

        tmpl = await self._resolve_template(
            event_type, NotificationChannel.WHATSAPP, language, redis, db
        )
        body = _render(tmpl["body"], variables)

        # Prefer Unifonic WhatsApp; fall back to Meta Graph API
        async def _dispatch() -> None:
            if settings.UNIFONIC_APP_SID:
                await self._unifonic.send_whatsapp(to, body)
            else:
                await self._whatsapp.send(to, body)

        exc = await self._with_retry(_dispatch, label=f"whatsapp/{event_type}")

        await self._log(
            db, recipient=to, channel=NotificationChannel.WHATSAPP,
            event_type=event_type, template_id=tmpl.get("id"),
            status=NotificationStatus.FAILED if exc else NotificationStatus.SENT,
            error_message=str(exc) if exc else None,
            retry_count=_MAX_RETRIES - 1 if exc else 0,
            payload={**variables},
        )
        if exc:
            logger.error(
                "notification_whatsapp_failed", to=to, event_type=event_type, error=str(exc)
            )

    # ── High-level event methods ───────────────────────────────────────────────

    async def send_vessel_eta_update(
        self,
        *,
        recipient_email: str,
        recipient_name: str,
        vessel_name: str,
        imo_number: str,
        voyage_number: str,
        old_eta: datetime,
        new_eta: datetime,
        db: AsyncSession,
        redis: Redis,
    ) -> None:
        """Email the shipping agent when AIS reports an ETA change."""
        variables = {
            "recipient_name": recipient_name,
            "vessel_name":    vessel_name,
            "imo_number":     imo_number,
            "voyage_number":  voyage_number,
            "old_eta":        old_eta.strftime("%Y-%m-%d %H:%M UTC"),
            "new_eta":        new_eta.strftime("%Y-%m-%d %H:%M UTC"),
            "port_name":      settings.PORT_NAME,
            "port_phone":     settings.PORT_PHONE,
        }
        await asyncio.gather(
            self._send_email(
                to=recipient_email, event_type="VESSEL_ETA_UPDATED",
                variables=variables, language="en", db=db, redis=redis,
            ),
            self._send_email(
                to=recipient_email, event_type="VESSEL_ETA_UPDATED",
                variables=variables, language="ar", db=db, redis=redis,
            ),
            return_exceptions=True,
        )

    async def send_vessel_call_approved(
        self,
        *,
        recipient_email: str,
        recipient_name: str,
        vessel_name: str,
        voyage_number: str,
        berth_assigned: str,
        eta: datetime,
        db: AsyncSession,
        redis: Redis,
    ) -> None:
        """Email the shipping agent when their vessel call is approved."""
        variables = {
            "recipient_name": recipient_name,
            "vessel_name":    vessel_name,
            "voyage_number":  voyage_number,
            "berth_assigned": berth_assigned,
            "eta":            eta.strftime("%Y-%m-%d %H:%M UTC"),
            "port_name":      settings.PORT_NAME,
            "port_phone":     settings.PORT_PHONE,
        }
        await asyncio.gather(
            self._send_email(
                to=recipient_email, event_type="VESSEL_CALL_APPROVED",
                variables=variables, language="en", db=db, redis=redis,
            ),
            self._send_email(
                to=recipient_email, event_type="VESSEL_CALL_APPROVED",
                variables=variables, language="ar", db=db, redis=redis,
            ),
            return_exceptions=True,
        )

    async def send_customs_clearance(
        self,
        *,
        recipient_email: str,
        recipient_name: str,
        recipient_phone: str,
        container_number: str,
        bl_number: str,
        customs_status: str,            # "CLEARED", "HELD", "INSPECTION"
        zatca_reference: str,
        duties_sar: Optional[float],
        inspection_location: Optional[str],
        hold_reason: Optional[str],
        db: AsyncSession,
        redis: Redis,
    ) -> None:
        """Notify freight forwarder of ZATCA customs decision for their container."""
        variables = {
            "recipient_name":      recipient_name,
            "container_number":    container_number,
            "bl_number":           bl_number,
            "zatca_reference":     zatca_reference,
            "duties_sar":          f"{duties_sar:,.2f}" if duties_sar is not None else "N/A",
            "inspection_location": inspection_location or settings.PORT_NAME,
            "hold_reason":         hold_reason or "Random inspection selected by ZATCA",
            "port_name":           settings.PORT_NAME,
            "port_phone":          settings.PORT_PHONE,
        }
        event_type_map = {
            "CLEARED":    "CUSTOMS_CLEARED",
            "HELD":       "CUSTOMS_HELD",
            "INSPECTION": "CUSTOMS_INSPECTION",
        }
        event_type = event_type_map.get(customs_status, "CUSTOMS_CLEARED")

        tasks: list = [
            self._send_email(
                to=recipient_email, event_type=event_type,
                variables=variables, language="en", db=db, redis=redis,
            ),
        ]
        # SMS to agent for HELD/INSPECTION (time-critical, needs immediate attention)
        if customs_status in ("HELD", "INSPECTION") and recipient_phone:
            tasks.append(
                self._send_sms(
                    to=recipient_phone, event_type=event_type,
                    variables=variables, language="ar", db=db, redis=redis,
                )
            )
        elif customs_status == "CLEARED" and recipient_phone:
            tasks.append(
                self._send_sms(
                    to=recipient_phone, event_type=event_type,
                    variables=variables, language="ar", db=db, redis=redis,
                )
            )

        await asyncio.gather(*tasks, return_exceptions=True)

    async def send_container_available(
        self,
        *,
        consignee_name: str,
        recipient_email: Optional[str],
        recipient_phone: str,
        container_number: str,
        bl_number: str,
        gate_number: str,
        valid_until: datetime,
        db: AsyncSession,
        redis: Redis,
    ) -> None:
        """Notify consignee (via freight forwarder contact) that cargo is ready."""
        variables = {
            "consignee_name":   consignee_name,
            "container_number": container_number,
            "bl_number":        bl_number,
            "gate_number":      gate_number,
            "valid_until":      valid_until.strftime("%Y-%m-%d %H:%M UTC"),
            "port_name":        settings.PORT_NAME,
            "port_phone":       settings.PORT_PHONE,
        }
        tasks: list = [
            self._send_sms(
                to=recipient_phone, event_type="CONTAINER_AVAILABLE",
                variables=variables, language="ar", db=db, redis=redis,
            ),
            self._send_whatsapp(
                to=recipient_phone, event_type="CONTAINER_AVAILABLE",
                variables=variables, language="ar", db=db, redis=redis,
            ),
        ]
        if recipient_email:
            tasks.append(
                self._send_email(
                    to=recipient_email, event_type="CONTAINER_AVAILABLE",
                    variables=variables, language="en", db=db, redis=redis,
                )
            )
        await asyncio.gather(*tasks, return_exceptions=True)

    async def send_delivery_order(
        self,
        *,
        recipient_email: str,
        consignee_name: str,
        container_number: str,
        bl_number: str,
        release_date: datetime,
        db: AsyncSession,
        redis: Redis,
    ) -> None:
        """Email a PDF delivery order to the freight forwarder / consignee.

        The DO number is ``DO-{container_number}-{date}`` — simple and unique
        enough for port gate reference within a 24-hour window.
        """
        do_number = f"DO-{container_number}-{release_date.strftime('%Y%m%d')}"

        try:
            pdf_bytes = _generate_delivery_order_pdf(
                container_number=container_number,
                bl_number=bl_number,
                consignee_name=consignee_name,
                release_date=release_date,
                do_number=do_number,
            )
        except Exception as exc:
            logger.error(
                "delivery_order_pdf_failed",
                container=container_number, error=str(exc),
            )
            pdf_bytes = None

        variables = {
            "consignee_name":   consignee_name,
            "container_number": container_number,
            "bl_number":        bl_number,
            "release_date":     release_date.strftime("%Y-%m-%d"),
            "do_number":        do_number,
            "port_name":        settings.PORT_NAME,
            "port_phone":       settings.PORT_PHONE,
        }
        await self._send_email(
            to=recipient_email,
            event_type="DELIVERY_ORDER",
            variables=variables,
            language="en",
            db=db,
            redis=redis,
            attachment_bytes=pdf_bytes,
            attachment_filename=f"{do_number}.pdf" if pdf_bytes else None,
        )


# Module-level singleton — instantiated once, all I/O injected at call time
notification_service = NotificationService()
