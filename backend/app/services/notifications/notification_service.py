"""Notification, Reminder Scheduling, Consent, Retry & Escalation Service (Step 21)."""

import asyncio
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal
from email.message import EmailMessage
import html
import logging
import smtplib
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode
import uuid
from zoneinfo import ZoneInfo

from sqlalchemy import and_, desc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.errors import AppException, NotFoundError
from app.db.base import generate_uuid
from app.models.appointment import Appointment, AppointmentService as DBAppointmentService
from app.models.customer import Customer
from app.models.notification import Notification
from app.models.payment import Payment
from app.models.tenancy import Branch
from app.schemas.customer import normalize_phone_e164
from app.schemas.notification import ProcessRemindersResponse
from app.services.settings_service import SettingsService
from app.services.whatsapp.provider import WhatsAppProvider, mask_phone_for_log
from app.services.whatsapp.template_registry import validate_and_build_components
from app.services.whatsapp.whatsapp_service import WhatsAppService

logger = logging.getLogger(__name__)

PERMANENT_WA_ERROR_CODES = {
    "META_NOT_CONFIGURED",
    "OUTSIDE_24H_WINDOW",
    "UNKNOWN_TEMPLATE",
    "MISSING_TEMPLATE_PARAMS",
    "INVALID_INTERACTIVE",
    "131026",  # Message undeliverable / invalid recipient
    "131047",  # Outside 24h window
    "132000",  # Template param count mismatch
    "132001",  # Template does not exist / unapproved
}

WA_DELIVERY_RANK = {
    "scheduled": 0,
    "queued": 1,
    "sent": 2,
    "delivered": 3,
    "read": 4,
    "failed": 99,
    "skipped": 99,
    "cancelled": 99,
}


def _parse_hhmm(raw: Any, fallback: time) -> time:
    try:
        parts = str(raw).strip().split(":")
        return time(hour=int(parts[0]), minute=int(parts[1]))
    except Exception:
        return fallback


def _is_within_quiet_hours(now_local: datetime, quiet_start: time, quiet_end: time) -> bool:
    t = now_local.time()
    if quiet_start <= quiet_end:
        return quiet_start <= t < quiet_end
    # Wraps midnight (e.g., 21:00 -> 09:00)
    return t >= quiet_start or t < quiet_end


def _format_local_dt(dt_utc: datetime, tz_name: Optional[str]) -> str:
    try:
        tz = ZoneInfo(tz_name or "Asia/Kolkata")
    except Exception:
        tz = ZoneInfo("Asia/Kolkata")
    return dt_utc.astimezone(tz).strftime("%d %b %Y, %I:%M %p")


class NotificationService:
    """
    Centralizes booking confirmations, payment-status notices, timezone-aware reminders,
    cancellation/rescheduling updates, staff escalation alerts, retries, and delivery sync.
    """

    @staticmethod
    async def _get_or_create_notification(
        db: AsyncSession,
        *,
        organization_id: uuid.UUID,
        branch_id: Optional[uuid.UUID],
        customer_id: Optional[uuid.UUID],
        appointment_id: Optional[uuid.UUID] = None,
        payment_id: Optional[uuid.UUID] = None,
        conversation_id: Optional[uuid.UUID] = None,
        recipient_phone: Optional[str],
        channel: str = "whatsapp",
        category: str = "transactional",
        notification_type: str,
        template_key: Optional[str],
        template_vars: Optional[Dict[str, Any]],
        body_preview: Optional[str],
        dedupe_key: str,
        scheduled_for: Optional[datetime] = None,
        appointment_version: Optional[int] = None,
        status: str = "scheduled",
    ) -> tuple[Notification, bool]:
        """Idempotently fetches or inserts a Notification by `(organization_id, dedupe_key)`."""
        res = await db.execute(
            select(Notification).where(
                Notification.organization_id == organization_id,
                Notification.dedupe_key == dedupe_key,
            )
        )
        existing = res.scalar_one_or_none()
        if existing:
            return existing, False

        now_utc = datetime.now(timezone.utc)
        row = Notification(
            id=generate_uuid(),
            organization_id=organization_id,
            branch_id=branch_id,
            customer_id=customer_id,
            appointment_id=appointment_id,
            payment_id=payment_id,
            conversation_id=conversation_id,
            recipient_phone=recipient_phone,
            channel=channel,
            category=category,
            notification_type=notification_type,
            template_key=template_key,
            template_vars=dict(template_vars or {}),
            body_preview=body_preview,
            dedupe_key=dedupe_key,
            status=status,
            retry_count=0,
            max_retries=3,
            scheduled_for=scheduled_for or now_utc,
            appointment_version=appointment_version,
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(row)
        await db.flush()
        return row, True

    @staticmethod
    async def _evaluate_consent_and_rules(
        db: AsyncSession,
        notif: Notification,
        as_of: Optional[datetime] = None,
    ) -> Optional[str]:
        """
        Validates customer opt-in/out preferences, quiet hours (for marketing), and
        template registration before attempting provider dispatch. Returns skip reason or None.
        """
        now_utc = as_of or datetime.now(timezone.utc)
        if not notif.recipient_phone:
            return "MISSING_RECIPIENT_PHONE"

        if notif.customer_id:
            c_res = await db.execute(
                select(Customer).where(
                    Customer.id == notif.customer_id,
                    Customer.organization_id == notif.organization_id,
                )
            )
            cust = c_res.scalar_one_or_none()
            if cust and cust.deleted_at is not None:
                return "CUSTOMER_DELETED"
            if cust and notif.category == "marketing":
                if not cust.whatsapp_opt_in or not cust.marketing_opt_in:
                    return "CUSTOMER_MARKETING_OPTED_OUT"
            elif cust and notif.category == "transactional":
                if not cust.whatsapp_opt_in:
                    return "CUSTOMER_WHATSAPP_OPTED_OUT"

        if notif.category == "marketing" and notif.branch_id:
            settings = await SettingsService.get_effective_settings(
                db=db, organization_id=notif.organization_id, branch_id=notif.branch_id
            )
            br_res = await db.execute(select(Branch).where(Branch.id == notif.branch_id))
            branch = br_res.scalar_one_or_none()
            tz = ZoneInfo((branch.timezone if branch else None) or "Asia/Kolkata")
            q_start = _parse_hhmm(settings.get("notifications.quiet_hours_start"), time(21, 0))
            q_end = _parse_hhmm(settings.get("notifications.quiet_hours_end"), time(9, 0))
            if _is_within_quiet_hours(now_utc.astimezone(tz), q_start, q_end):
                return "QUIET_HOURS_ACTIVE"

        if notif.template_key:
            validate_and_build_components(notif.template_key, notif.template_vars or {})

        return None

    @staticmethod
    async def dispatch_notification(
        db: AsyncSession,
        notif: Notification,
        provider: Optional[WhatsAppProvider] = None,
        as_of: Optional[datetime] = None,
    ) -> Notification:
        """
        Dispatches one Notification through WhatsAppService (or staff dashboard channel),
        enforcing consent rules, approved templates, exponential retry backoff, and PII-safe logging.
        """
        now_utc = as_of or datetime.now(timezone.utc)

        if notif.status in ("sent", "delivered", "read", "cancelled", "skipped"):
            return notif

        if notif.channel == "staff_dashboard":
            notif.status = "sent"
            notif.sent_at = now_utc
            notif.updated_at = now_utc
            await db.commit()
            await db.refresh(notif)
            return notif

        if not notif.branch_id:
            notif.status = "failed"
            notif.error_code = "MISSING_BRANCH"
            notif.skip_or_error_reason = "Branch context required for WhatsApp dispatch."
            notif.failed_at = now_utc
            await db.commit()
            await db.refresh(notif)
            return notif

        # Consent, opt-out & template parameter check
        try:
            skip_reason = await NotificationService._evaluate_consent_and_rules(db, notif, as_of=now_utc)
        except AppException as exc:
            notif.status = "failed"
            notif.error_code = exc.code
            notif.skip_or_error_reason = exc.message
            notif.failed_at = now_utc
            notif.next_retry_at = None
            notif.updated_at = now_utc
            await db.commit()
            await db.refresh(notif)
            return notif

        if skip_reason:
            notif.status = "skipped"
            notif.skip_or_error_reason = skip_reason
            notif.next_retry_at = None
            notif.updated_at = now_utc
            logger.info(
                "Skipped notification id=%s type=%s reason=%s",
                notif.id,
                notif.notification_type,
                skip_reason,
            )
            await db.commit()
            await db.refresh(notif)
            return notif

        attempt_idx = notif.retry_count
        idem_key = f"notif:{notif.id}:try{attempt_idx}"

        try:
            wa_msg = await WhatsAppService.send_message(
                db=db,
                organization_id=notif.organization_id,
                branch_id=notif.branch_id,
                to_phone=notif.recipient_phone or "",
                msg_type="template" if notif.template_key else "text",
                body=notif.body_preview,
                template_key=notif.template_key,
                template_vars=notif.template_vars,
                idempotency_key=idem_key,
                provider=provider,
                max_retries=0,  # Retry scheduling tracked persistently on Notification
                retry_backoff_seconds=0.0,
                as_of=now_utc,
            )
        except AppException as exc:
            notif.status = "failed"
            notif.error_code = exc.code
            notif.skip_or_error_reason = exc.message
            notif.failed_at = now_utc
            notif.next_retry_at = None
            notif.updated_at = now_utc
            await db.commit()
            await db.refresh(notif)
            return notif

        if wa_msg.status in ("sent", "delivered", "read"):
            notif.status = wa_msg.status
            notif.wa_message_id = wa_msg.wa_message_id
            notif.sent_at = wa_msg.sent_at or now_utc
            notif.error_code = None
            notif.skip_or_error_reason = None
            notif.next_retry_at = None
            notif.updated_at = now_utc
            logger.info(
                "Dispatched notification id=%s type=%s recipient=%s wa_message_id=%s",
                notif.id,
                notif.notification_type,
                mask_phone_for_log(notif.recipient_phone or ""),
                notif.wa_message_id,
            )
        else:
            err_code = wa_msg.error_code or "SEND_FAILED"
            err_msg = wa_msg.error_message or "WhatsApp provider rejected delivery."
            is_permanent = (err_code in PERMANENT_WA_ERROR_CODES) or (notif.retry_count >= notif.max_retries)
            notif.error_code = err_code
            notif.skip_or_error_reason = err_msg
            notif.updated_at = now_utc

            if is_permanent:
                notif.status = "failed"
                notif.failed_at = now_utc
                notif.next_retry_at = None
            else:
                notif.retry_count += 1
                backoff_minutes = 2 ** (notif.retry_count - 1)  # 1m, 2m, 4m
                notif.status = "queued"
                notif.next_retry_at = now_utc + timedelta(minutes=backoff_minutes)

            logger.warning(
                "Notification dispatch failed id=%s code=%s retry=%s/%s next_status=%s",
                notif.id,
                err_code,
                notif.retry_count,
                notif.max_retries,
                notif.status,
            )

        await db.commit()
        await db.refresh(notif)
        return notif

    @staticmethod
    async def schedule_appointment_reminders(
        db: AsyncSession,
        appointment: Appointment,
        customer_name: Optional[str] = None,
        service_name: Optional[str] = None,
        branch_name: Optional[str] = None,
        branch_timezone: Optional[str] = None,
        recipient_phone: Optional[str] = None,
        as_of: Optional[datetime] = None,
    ) -> List[Notification]:
        """
        Schedules timezone-aware WhatsApp reminders (default `[24, 2]` hours before start)
        converted cleanly from branch local time to UTC, keyed by `(appt_id, version, offset)`.
        """
        now_utc = as_of or datetime.now(timezone.utc)
        if appointment.status not in ("confirmed", "pending_payment"):
            return []

        br_tz = branch_timezone
        b_name = branch_name
        if not br_tz or not b_name:
            br_res = await db.execute(select(Branch).where(Branch.id == appointment.branch_id))
            br = br_res.scalar_one_or_none()
            br_tz = (br.timezone if br else None) or "Asia/Kolkata"
            b_name = (br.name if br else None) or "Salon Branch"

        c_name = customer_name
        phone = recipient_phone
        if not c_name or not phone:
            c_res = await db.execute(select(Customer).where(Customer.id == appointment.customer_id))
            cust = c_res.scalar_one_or_none()
            c_name = c_name or (cust.full_name if cust else "Valued Guest")
            phone = phone or (cust.phone_e164 if cust else None)

        s_name = service_name
        if not s_name:
            if appointment.services and getattr(appointment.services[0], "service", None):
                s_name = appointment.services[0].service.name
            else:
                s_name = "Salon Service"

        settings = await SettingsService.get_effective_settings(
            db=db, organization_id=appointment.organization_id, branch_id=appointment.branch_id
        )
        offsets = settings.get("notifications.reminder_offsets_hours") or [24, 2]
        if not isinstance(offsets, list):
            offsets = [24, 2]

        try:
            tz = ZoneInfo(br_tz or "Asia/Kolkata")
        except Exception:
            tz = ZoneInfo("Asia/Kolkata")

        local_start = appointment.start_at.astimezone(tz)
        local_time_label = local_start.strftime("%d %b %Y, %I:%M %p")
        appt_ver = appointment.version or 1

        scheduled_rows: List[Notification] = []
        for raw_offset in offsets:
            try:
                hours = int(raw_offset)
            except (TypeError, ValueError):
                continue
            if hours <= 0:
                continue

            # Compute reminder wall-clock time in branch timezone before normalizing to UTC
            scheduled_local = local_start - timedelta(hours=hours)
            scheduled_utc = scheduled_local.astimezone(timezone.utc)
            if scheduled_utc <= now_utc:
                # Offset already passed (e.g. same-day booking skips 24h reminder)
                continue

            tpl_key = "appointment_reminder_24h" if hours >= 12 else "appointment_reminder_2h"
            tpl_vars: Dict[str, Any] = {
                "customer_name": c_name,
                "service_name": s_name,
                "appointment_time": local_time_label,
            }
            if tpl_key == "appointment_reminder_24h":
                tpl_vars["branch_name"] = b_name

            dedupe_key = f"reminder:{appointment.id}:v{appt_ver}:{hours}h"
            notif, _ = await NotificationService._get_or_create_notification(
                db=db,
                organization_id=appointment.organization_id,
                branch_id=appointment.branch_id,
                customer_id=appointment.customer_id,
                appointment_id=appointment.id,
                recipient_phone=phone,
                channel="whatsapp",
                category="transactional",
                notification_type=f"reminder_{hours}h",
                template_key=tpl_key,
                template_vars=tpl_vars,
                body_preview=f"Reminder ({hours}h): {s_name} at {local_time_label}",
                dedupe_key=dedupe_key,
                scheduled_for=scheduled_utc,
                appointment_version=appt_ver,
                status="scheduled",
            )
            scheduled_rows.append(notif)

        if scheduled_rows:
            await db.commit()
        return scheduled_rows

    @staticmethod
    async def cancel_appointment_reminders(
        db: AsyncSession,
        organization_id: uuid.UUID,
        appointment_id: uuid.UUID,
        reason: str = "Appointment changed or cancelled",
        as_of: Optional[datetime] = None,
    ) -> int:
        """Cancels any pending/queued reminders for an appointment when rescheduled or cancelled."""
        now_utc = as_of or datetime.now(timezone.utc)
        res = await db.execute(
            select(Notification).where(
                Notification.organization_id == organization_id,
                Notification.appointment_id == appointment_id,
                Notification.notification_type.like("reminder_%"),
                Notification.status.in_(("scheduled", "queued")),
            )
        )
        rows = res.scalars().all()
        count = 0
        for r in rows:
            r.status = "cancelled"
            r.cancelled_at = now_utc
            r.skip_or_error_reason = reason[:500]
            r.next_retry_at = None
            r.updated_at = now_utc
            count += 1
        if count:
            await db.commit()
        return count

    @staticmethod
    async def _load_appt_context(
        db: AsyncSession, organization_id: uuid.UUID, appointment_id: uuid.UUID
    ) -> Optional[Appointment]:
        res = await db.execute(
            select(Appointment)
            .options(
                selectinload(Appointment.customer),
                selectinload(Appointment.branch),
                selectinload(Appointment.services).selectinload(DBAppointmentService.service),
                selectinload(Appointment.services).selectinload(DBAppointmentService.staff),
            )
            .where(
                Appointment.id == appointment_id,
                Appointment.organization_id == organization_id,
            )
        )
        return res.scalar_one_or_none()

    @staticmethod
    def _build_ics_content(
        summary: str,
        description: str,
        location: str,
        start_dt: datetime,
        end_dt: datetime,
        uid: str,
    ) -> str:
        def _fmt(dt_val: datetime) -> str:
            return dt_val.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

        now_str = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        safe_desc = description.replace("\n", "\\n")
        return "\r\n".join(
            [
                "BEGIN:VCALENDAR",
                "VERSION:2.0",
                "PRODID:-//Salon360//Booking Engine//EN",
                "CALSCALE:GREGORIAN",
                "METHOD:PUBLISH",
                "BEGIN:VEVENT",
                f"UID:{uid}@salon360",
                f"DTSTAMP:{now_str}",
                f"DTSTART:{_fmt(start_dt)}",
                f"DTEND:{_fmt(end_dt)}",
                f"SUMMARY:{summary}",
                f"DESCRIPTION:{safe_desc}",
                f"LOCATION:{location}",
                "STATUS:CONFIRMED",
                "END:VEVENT",
                "END:VCALENDAR",
            ]
        )

    @staticmethod
    def _send_smtp_booking_email_sync(
        recipient_email: str,
        customer_name: str,
        service_name: str,
        stylist_name: str,
        branch_name: str,
        branch_address: str,
        branch_phone: str,
        appointment_time: str,
        duration_min: int,
        booking_ref: str,
        status_label: str,
        subtotal: str,
        discount_total: str,
        wallet_applied: str,
        grand_total: str,
        balance_due: str,
        appointment_id: str,
        start_at: datetime,
        end_at: datetime,
    ) -> bool:
        app_settings = get_settings()
        host = (app_settings.SMTP_HOST or "").strip()
        if not host:
            return False

        store_phone = branch_phone or app_settings.WHATSAPP_COMPANY_PHONE
        gcal_dates = f"{start_at.astimezone(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}/{end_at.astimezone(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
        gcal_url = "https://calendar.google.com/calendar/render?" + urlencode(
            {
                "action": "TEMPLATE",
                "text": f"{service_name} at {branch_name}",
                "dates": gcal_dates,
                "details": f"Booking Ref: {booking_ref}\nStylist: {stylist_name}\nStore Phone: {store_phone}",
                "location": f"{branch_name}, {branch_address}",
            }
        )
        ics_download_url = f"{app_settings.API_BASE_URL.rstrip('/')}/api/v1/public/bookings/{appointment_id}/calendar.ics"
        portal_url = f"{app_settings.APP_BASE_URL.rstrip('/')}/account"

        ics_bytes = NotificationService._build_ics_content(
            summary=f"{service_name} at {branch_name}",
            description=f"Ref: {booking_ref}\nStylist: {stylist_name}\nStore Phone: {store_phone}",
            location=f"{branch_name}, {branch_address}",
            start_dt=start_at,
            end_dt=end_at,
            uid=appointment_id,
        ).encode("utf-8")

        plain_text = (
            f"Hi {customer_name},\n\n"
            f"Your appointment at {branch_name} is {status_label}!\n\n"
            f"Booking Reference: {booking_ref}\n"
            f"Service: {service_name} ({duration_min} mins)\n"
            f"Stylist: {stylist_name}\n"
            f"Date & Time: {appointment_time}\n"
            f"Studio: {branch_name}, {branch_address}\n"
            f"Store Phone: {store_phone}\n\n"
            f"--- Receipt Summary ---\n"
            f"Subtotal: INR {subtotal}\n"
            f"Discount: -INR {discount_total}\n"
            f"Wallet Applied: -INR {wallet_applied}\n"
            f"Total: INR {grand_total}\n"
            f"Balance Due at Salon: INR {balance_due}\n\n"
            f"Add to Google Calendar: {gcal_url}\n"
            f"Download Calendar (.ics): {ics_download_url}\n"
            f"View & Download Receipt: {portal_url}\n\n"
            f"Warm regards,\n{app_settings.APP_NAME}"
        )

        esc = html.escape
        html_body = f"""<!DOCTYPE html>
<html>
<body style="margin:0;padding:24px;background:#FAF7F2;font-family:Arial,Helvetica,sans-serif;color:#231F20;">
  <div style="max-width:600px;margin:0 auto;background:#FFFFFF;border:1px solid #E8DFD5;border-radius:8px;overflow:hidden;">
    <div style="background:#DFC5C0;padding:20px 24px;text-align:center;">
      <p style="margin:0;font-size:11px;letter-spacing:2px;text-transform:uppercase;color:#4C3B38;">{esc(app_settings.APP_NAME)}</p>
      <h1 style="margin:6px 0 0;font-family:Georgia,serif;font-size:26px;font-weight:600;color:#231F20;">{esc(status_label)}</h1>
      <p style="margin:6px 0 0;font-size:13px;color:#3B2D2B;">Booking Ref: <strong>{esc(booking_ref)}</strong></p>
    </div>

    <div style="padding:24px;">
      <p style="margin:0 0 16px;font-size:14px;">Hi <strong>{esc(customer_name)}</strong>, thank you for booking with us. Here are your appointment details and receipt:</p>

      <table style="width:100%;border-collapse:collapse;font-size:13px;margin-bottom:20px;background:#FAF7F2;border:1px solid #E8DFD5;">
        <tr><td style="padding:10px 14px;color:#6E6560;">Treatment</td><td style="padding:10px 14px;font-weight:600;text-align:right;">{esc(service_name)} ({duration_min} mins)</td></tr>
        <tr><td style="padding:10px 14px;color:#6E6560;border-top:1px solid #E8DFD5;">Stylist</td><td style="padding:10px 14px;font-weight:600;text-align:right;border-top:1px solid #E8DFD5;">{esc(stylist_name)}</td></tr>
        <tr><td style="padding:10px 14px;color:#6E6560;border-top:1px solid #E8DFD5;">Date &amp; Time</td><td style="padding:10px 14px;font-weight:600;text-align:right;border-top:1px solid #E8DFD5;">{esc(appointment_time)}</td></tr>
        <tr><td style="padding:10px 14px;color:#6E6560;border-top:1px solid #E8DFD5;">Studio</td><td style="padding:10px 14px;text-align:right;border-top:1px solid #E8DFD5;"><strong>{esc(branch_name)}</strong><br/><span style="font-size:12px;color:#5F5753;">{esc(branch_address)}</span></td></tr>
        <tr><td style="padding:10px 14px;color:#6E6560;border-top:1px solid #E8DFD5;">Store Phone</td><td style="padding:10px 14px;font-weight:600;text-align:right;border-top:1px solid #E8DFD5;"><a href="tel:{esc(store_phone)}" style="color:#B87C76;text-decoration:none;">{esc(store_phone)}</a></td></tr>
      </table>

      <h3 style="margin:0 0 10px;font-family:Georgia,serif;font-size:18px;color:#231F20;">Receipt Summary</h3>
      <table style="width:100%;border-collapse:collapse;font-size:13px;margin-bottom:22px;border:1px solid #E8DFD5;">
        <tr><td style="padding:8px 14px;color:#6E6560;">Subtotal</td><td style="padding:8px 14px;text-align:right;">₹{esc(subtotal)}</td></tr>
        <tr><td style="padding:8px 14px;color:#6E6560;border-top:1px solid #E8DFD5;">Discount</td><td style="padding:8px 14px;text-align:right;color:#15803D;">-₹{esc(discount_total)}</td></tr>
        <tr><td style="padding:8px 14px;color:#6E6560;border-top:1px solid #E8DFD5;">Wallet Applied</td><td style="padding:8px 14px;text-align:right;color:#15803D;">-₹{esc(wallet_applied)}</td></tr>
        <tr><td style="padding:10px 14px;font-weight:700;border-top:1px solid #E8DFD5;">Total</td><td style="padding:10px 14px;font-weight:700;text-align:right;border-top:1px solid #E8DFD5;">₹{esc(grand_total)}</td></tr>
        <tr><td style="padding:10px 14px;font-weight:700;background:#FDF1EC;border-top:1px solid #EED6CC;">Balance Due at Salon</td><td style="padding:10px 14px;font-weight:700;text-align:right;background:#FDF1EC;border-top:1px solid #EED6CC;">₹{esc(balance_due)}</td></tr>
      </table>

      <div style="text-align:center;margin:20px 0;">
        <a href="{esc(gcal_url)}" style="display:inline-block;margin:4px 6px;padding:11px 18px;background:#231F20;color:#FFFFFF;text-decoration:none;font-size:12px;font-weight:600;border-radius:4px;">+ Add to Google Calendar</a>
        <a href="{esc(portal_url)}" style="display:inline-block;margin:4px 6px;padding:11px 18px;background:#DFC5C0;color:#231F20;text-decoration:none;font-size:12px;font-weight:600;border-radius:4px;">View Booking &amp; Receipt</a>
      </div>
      <p style="margin:12px 0 0;font-size:11px;color:#7A6F6A;text-align:center;">
        Attached: Calendar invite (<code>.ics</code>) and downloadable HTML receipt. Need help? Call {esc(store_phone)}.
      </p>
    </div>
  </div>
</body>
</html>"""

        msg = EmailMessage()
        msg["Subject"] = f"{app_settings.APP_NAME} — Appointment Confirmed ({booking_ref})"
        msg["From"] = app_settings.EMAIL_FROM or app_settings.COMPANY_EMAIL
        msg["To"] = recipient_email
        msg.set_content(plain_text)
        msg.add_alternative(html_body, subtype="html")
        msg.add_attachment(
            ics_bytes,
            maintype="text",
            subtype="calendar",
            filename=f"salon360-appointment-{booking_ref}.ics",
        )
        msg.add_attachment(
            html_body.encode("utf-8"),
            maintype="text",
            subtype="html",
            filename=f"salon360-receipt-{booking_ref}.html",
        )

        if app_settings.SMTP_PORT == 465:
            with smtplib.SMTP_SSL(host, app_settings.SMTP_PORT, timeout=7) as server:
                if app_settings.SMTP_USERNAME and app_settings.SMTP_PASSWORD:
                    server.login(app_settings.SMTP_USERNAME, app_settings.SMTP_PASSWORD)
                server.send_message(msg)
        else:
            with smtplib.SMTP(host, app_settings.SMTP_PORT, timeout=7) as server:
                if app_settings.SMTP_USE_TLS and app_settings.SMTP_PORT != 1025:
                    server.starttls()
                if app_settings.SMTP_USERNAME and app_settings.SMTP_PASSWORD:
                    server.login(app_settings.SMTP_USERNAME, app_settings.SMTP_PASSWORD)
                server.send_message(msg)
        return True

    @staticmethod
    async def send_booking_confirmation_email(
        db: AsyncSession,
        *,
        organization_id: uuid.UUID,
        branch_id: uuid.UUID,
        customer_id: uuid.UUID,
        appointment_id: uuid.UUID,
        recipient_email: Optional[str],
        customer_name: str,
        service_name: str,
        stylist_name: str,
        branch_name: str,
        branch_address: str,
        branch_phone: str,
        appointment_time: str,
        duration_min: int,
        booking_ref: str,
        status_label: str,
        subtotal: str,
        discount_total: str,
        wallet_applied: str,
        grand_total: str,
        balance_due: str,
        start_at: datetime,
        end_at: datetime,
        appointment_version: int = 1,
    ) -> bool:
        """Sends (or demo-logs) booking confirmation email with receipt + calendar from COMPANY_EMAIL."""
        if not recipient_email:
            return False

        app_settings = get_settings()
        sender_email = app_settings.COMPANY_EMAIL or app_settings.EMAIL_FROM

        try:
            sent_via_smtp = await asyncio.wait_for(
                asyncio.to_thread(
                    NotificationService._send_smtp_booking_email_sync,
                    recipient_email,
                    customer_name,
                    service_name,
                    stylist_name,
                    branch_name,
                    branch_address,
                    branch_phone,
                    appointment_time,
                    duration_min,
                    booking_ref,
                    status_label,
                    subtotal,
                    discount_total,
                    wallet_applied,
                    grand_total,
                    balance_due,
                    str(appointment_id),
                    start_at,
                    end_at,
                ),
                timeout=8.0,
            )
            if sent_via_smtp:
                logger.info(
                    "[SMTP EMAIL SENT] From: %s -> To: %s | Ref: %s",
                    sender_email,
                    recipient_email,
                    booking_ref,
                )
            else:
                logger.info(
                    "[DEMO EMAIL] From: %s -> To: %s | Ref: %s | %s at %s (%s)",
                    sender_email,
                    recipient_email,
                    booking_ref,
                    service_name,
                    branch_name,
                    appointment_time,
                )
            return True
        except Exception as exc:
            logger.warning("Booking confirmation email dispatch failed: %s", exc)
            return False

    @staticmethod
    async def on_booking_confirmed(
        db: AsyncSession,
        organization_id: uuid.UUID,
        appointment_id: uuid.UUID,
        provider: Optional[WhatsAppProvider] = None,
        as_of: Optional[datetime] = None,
        skip_email: bool = False,
    ) -> Optional[Notification]:
        """
        Dispatches booking confirmation template AND schedules timezone-aware reminders
        ONLY when the appointment status is verified `confirmed`.
        """
        appt = await NotificationService._load_appt_context(db, organization_id, appointment_id)
        if not appt or appt.status not in ("confirmed", "pending_payment"):
            return None

        settings = await SettingsService.get_effective_settings(
            db=db, organization_id=organization_id, branch_id=appt.branch_id
        )
        if not settings.get("notifications.enable_booking_notifications", True):
            return None

        app_settings = get_settings()
        cust = appt.customer
        br = appt.branch
        c_name = cust.full_name if cust else "Valued Guest"
        phone = cust.phone_e164 if cust else None
        email = cust.email if cust else None
        s_name = (
            appt.services[0].service.name
            if appt.services and appt.services[0].service
            else "Salon Service"
        )
        stylist_name = (
            appt.services[0].staff.display_name
            if appt.services and getattr(appt.services[0], "staff", None)
            else "Assigned Stylist"
        )
        duration_min = sum((getattr(sv, "duration_min", 0) or 0) for sv in (appt.services or [])) or 30
        b_name = br.name if br else "Salon Branch"
        b_code = br.code if br else "S360"
        addr_parts = [p for p in [getattr(br, "address", None), getattr(br, "city", None)] if p] if br else []
        b_address = ", ".join(addr_parts) if addr_parts else b_name
        b_phone = (getattr(br, "phone", None) or "") if br else ""
        tz_name = br.timezone if br else "Asia/Kolkata"
        local_time_label = _format_local_dt(appt.start_at, tz_name)
        booking_ref = f"S360-{b_code}-{str(appt.id)[:8].upper()}"
        status_label = "Pending Advance Deposit" if appt.status == "pending_payment" else "Booking Confirmed"

        notif, _ = await NotificationService._get_or_create_notification(
            db=db,
            organization_id=organization_id,
            branch_id=appt.branch_id,
            customer_id=appt.customer_id,
            appointment_id=appt.id,
            recipient_phone=phone,
            channel="whatsapp",
            category="transactional",
            notification_type="booking_confirmation",
            template_key="booking_confirmation",
            template_vars={
                "sender_phone": app_settings.WHATSAPP_COMPANY_PHONE,
                "email_from": app_settings.COMPANY_EMAIL,
                "email_to": email,
                "customer_name": c_name,
                "service_name": s_name,
                "appointment_time": local_time_label,
                "branch_name": b_name,
                "booking_ref": booking_ref,
            },
            body_preview=f"WhatsApp from {app_settings.WHATSAPP_COMPANY_PHONE}: Confirmed {s_name} at {b_name} on {local_time_label} (Ref: {booking_ref})",
            dedupe_key=f"booking_confirmation:{appt.id}:v{appt.version or 1}",
            appointment_version=appt.version or 1,
            status="scheduled",
        )
        logger.info(
            "[AUTO WHATSAPP] From: %s -> To: %s | Ref: %s | %s at %s (%s)",
            app_settings.WHATSAPP_COMPANY_PHONE,
            phone,
            booking_ref,
            s_name,
            b_name,
            local_time_label,
        )
        sent_notif = await NotificationService.dispatch_notification(db, notif, provider=provider, as_of=as_of)

        if not skip_email:
            await NotificationService.send_booking_confirmation_email(
                db=db,
                organization_id=organization_id,
                branch_id=appt.branch_id,
                customer_id=appt.customer_id,
                appointment_id=appt.id,
                recipient_email=email,
                customer_name=c_name,
                service_name=s_name,
                stylist_name=stylist_name,
                branch_name=b_name,
                branch_address=b_address,
                branch_phone=b_phone,
                appointment_time=local_time_label,
                duration_min=duration_min,
                booking_ref=booking_ref,
                status_label=status_label,
                subtotal=str(appt.subtotal or Decimal("0.00")),
                discount_total=str(appt.discount_total or Decimal("0.00")),
                wallet_applied=str(appt.wallet_applied or Decimal("0.00")),
                grand_total=str(appt.grand_total or appt.subtotal or Decimal("0.00")),
                balance_due=str(appt.balance_due or Decimal("0.00")),
                start_at=appt.start_at,
                end_at=appt.end_at,
                appointment_version=appt.version or 1,
            )

        if appt.status == "confirmed":
            await NotificationService.schedule_appointment_reminders(
                db=db,
                appointment=appt,
                customer_name=c_name,
                service_name=s_name,
                branch_name=b_name,
                branch_timezone=tz_name,
                recipient_phone=phone,
                as_of=as_of,
            )
        return sent_notif

    @staticmethod
    async def on_booking_rescheduled(
        db: AsyncSession,
        organization_id: uuid.UUID,
        appointment_id: uuid.UUID,
        provider: Optional[WhatsAppProvider] = None,
        as_of: Optional[datetime] = None,
    ) -> Optional[Notification]:
        """Cancels stale reminders, schedules updated reminders, and notifies customer."""
        appt = await NotificationService._load_appt_context(db, organization_id, appointment_id)
        if not appt or appt.status not in ("confirmed", "pending_payment"):
            return None

        await NotificationService.cancel_appointment_reminders(
            db=db,
            organization_id=organization_id,
            appointment_id=appt.id,
            reason=f"Rescheduled to appointment version v{appt.version}",
            as_of=as_of,
        )

        cust = appt.customer
        br = appt.branch
        c_name = cust.full_name if cust else "Valued Guest"
        phone = cust.phone_e164 if cust else None
        s_name = (
            appt.services[0].service.name
            if appt.services and appt.services[0].service
            else "Salon Service"
        )
        b_name = br.name if br else "Salon Branch"
        tz_name = br.timezone if br else "Asia/Kolkata"
        new_local_label = _format_local_dt(appt.start_at, tz_name)

        notif, _ = await NotificationService._get_or_create_notification(
            db=db,
            organization_id=organization_id,
            branch_id=appt.branch_id,
            customer_id=appt.customer_id,
            appointment_id=appt.id,
            recipient_phone=phone,
            channel="whatsapp",
            category="transactional",
            notification_type="booking_rescheduled",
            template_key="booking_rescheduled",
            template_vars={
                "customer_name": c_name,
                "service_name": s_name,
                "new_appointment_time": new_local_label,
                "branch_name": b_name,
            },
            body_preview=f"Rescheduled: {s_name} moved to {new_local_label} at {b_name}",
            dedupe_key=f"booking_rescheduled:{appt.id}:v{appt.version or 1}",
            appointment_version=appt.version or 1,
            status="scheduled",
        )
        sent_notif = await NotificationService.dispatch_notification(db, notif, provider=provider, as_of=as_of)

        await NotificationService.schedule_appointment_reminders(
            db=db,
            appointment=appt,
            customer_name=c_name,
            service_name=s_name,
            branch_name=b_name,
            branch_timezone=tz_name,
            recipient_phone=phone,
            as_of=as_of,
        )
        return sent_notif

    @staticmethod
    async def on_booking_cancelled(
        db: AsyncSession,
        organization_id: uuid.UUID,
        appointment_id: uuid.UUID,
        outcome_summary: str,
        provider: Optional[WhatsAppProvider] = None,
        as_of: Optional[datetime] = None,
    ) -> Optional[Notification]:
        """Cancels pending reminders and sends verified cancellation outcome template notice."""
        await NotificationService.cancel_appointment_reminders(
            db=db,
            organization_id=organization_id,
            appointment_id=appointment_id,
            reason="Appointment cancelled",
            as_of=as_of,
        )
        appt = await NotificationService._load_appt_context(db, organization_id, appointment_id)
        if not appt:
            return None

        cust = appt.customer
        br = appt.branch
        c_name = cust.full_name if cust else "Valued Guest"
        phone = cust.phone_e164 if cust else None
        local_label = _format_local_dt(appt.start_at, br.timezone if br else "Asia/Kolkata")

        notif, _ = await NotificationService._get_or_create_notification(
            db=db,
            organization_id=organization_id,
            branch_id=appt.branch_id,
            customer_id=appt.customer_id,
            appointment_id=appt.id,
            recipient_phone=phone,
            channel="whatsapp",
            category="transactional",
            notification_type="booking_cancelled",
            template_key="booking_cancelled",
            template_vars={
                "customer_name": c_name,
                "appointment_time": local_label,
                "outcome_summary": outcome_summary[:250],
            },
            body_preview=f"Cancelled ({local_label}): {outcome_summary[:180]}",
            dedupe_key=f"booking_cancelled:{appt.id}:v{appt.version or 1}",
            appointment_version=appt.version or 1,
            status="scheduled",
        )
        return await NotificationService.dispatch_notification(db, notif, provider=provider, as_of=as_of)

    @staticmethod
    async def on_payment_status_notice(
        db: AsyncSession,
        payment: Payment,
        provider: Optional[WhatsAppProvider] = None,
        as_of: Optional[datetime] = None,
    ) -> Optional[Notification]:
        """
        Emits payment-related customer notices strictly based on verified backend Payment.status:
        - `'pending'` with `payment_url` -> `payment_link` template
        - `'paid'` -> `payment_verified` template (+ confirms booking & schedules reminders)
        - `'failed'` -> `payment_failed` template
        Never sends payment confirmation on created/unverified/mismatched status.
        """
        if not payment.appointment_id:
            return None

        appt = await NotificationService._load_appt_context(db, payment.organization_id, payment.appointment_id)
        if not appt:
            return None

        cust = appt.customer
        br = appt.branch
        c_name = cust.full_name if cust else "Valued Guest"
        phone = cust.phone_e164 if cust else None
        s_name = (
            appt.services[0].service.name
            if appt.services and appt.services[0].service
            else "Salon Service"
        )
        local_label = _format_local_dt(appt.start_at, br.timezone if br else "Asia/Kolkata")

        if payment.status == "pending" and payment.payment_url:
            notif, _ = await NotificationService._get_or_create_notification(
                db=db,
                organization_id=payment.organization_id,
                branch_id=payment.branch_id,
                customer_id=appt.customer_id,
                appointment_id=appt.id,
                payment_id=payment.id,
                recipient_phone=phone,
                channel="whatsapp",
                category="transactional",
                notification_type="payment_link",
                template_key="payment_link",
                template_vars={
                    "customer_name": c_name,
                    "amount": f"₹{payment.amount}",
                    "payment_url": payment.payment_url,
                },
                body_preview=f"Advance link ₹{payment.amount}: {payment.payment_url}",
                dedupe_key=f"payment_link:{payment.id}",
                status="scheduled",
            )
            return await NotificationService.dispatch_notification(db, notif, provider=provider, as_of=as_of)

        if payment.status == "paid":
            notif, _ = await NotificationService._get_or_create_notification(
                db=db,
                organization_id=payment.organization_id,
                branch_id=payment.branch_id,
                customer_id=appt.customer_id,
                appointment_id=appt.id,
                payment_id=payment.id,
                recipient_phone=phone,
                channel="whatsapp",
                category="transactional",
                notification_type="payment_verified",
                template_key="payment_verified",
                template_vars={
                    "customer_name": c_name,
                    "amount": f"₹{payment.amount}",
                    "service_name": s_name,
                    "appointment_time": local_label,
                },
                body_preview=f"Verified advance payment of ₹{payment.amount} for {s_name} ({local_label}).",
                dedupe_key=f"payment_verified:{payment.id}",
                status="scheduled",
            )
            sent_pay = await NotificationService.dispatch_notification(db, notif, provider=provider, as_of=as_of)
            if appt.status == "confirmed":
                await NotificationService.on_booking_confirmed(
                    db=db,
                    organization_id=payment.organization_id,
                    appointment_id=appt.id,
                    provider=provider,
                    as_of=as_of,
                )
            return sent_pay

        if payment.status == "failed":
            notif, _ = await NotificationService._get_or_create_notification(
                db=db,
                organization_id=payment.organization_id,
                branch_id=payment.branch_id,
                customer_id=appt.customer_id,
                appointment_id=appt.id,
                payment_id=payment.id,
                recipient_phone=phone,
                channel="whatsapp",
                category="transactional",
                notification_type="payment_failed",
                template_key="payment_failed",
                template_vars={
                    "customer_name": c_name,
                    "service_name": s_name,
                    "failure_note": (payment.failure_reason or "Payment was not completed by gateway")[:180],
                },
                body_preview=f"Payment failed for {s_name}: {payment.failure_reason or 'Retry required'}",
                dedupe_key=f"payment_failed:{payment.id}",
                status="scheduled",
            )
            return await NotificationService.dispatch_notification(db, notif, provider=provider, as_of=as_of)

        return None

    @staticmethod
    async def on_staff_escalation(
        db: AsyncSession,
        *,
        organization_id: uuid.UUID,
        branch_id: uuid.UUID,
        conversation_id: Optional[uuid.UUID],
        customer_phone: Optional[str],
        reason: str,
        summary: str,
        dedupe_token: Optional[str] = None,
        provider: Optional[WhatsAppProvider] = None,
        as_of: Optional[datetime] = None,
    ) -> List[Notification]:
        """
        Records a staff dashboard escalation alert AND dispatches approved WhatsApp template
        notifications (`staff_escalation_alert`) to configured staff escalation phone numbers.
        """
        now_utc = as_of or datetime.now(timezone.utc)
        token = dedupe_token or f"{conversation_id or generate_uuid()}:{int(now_utc.timestamp() // 60)}"

        br_res = await db.execute(select(Branch).where(Branch.id == branch_id))
        branch = br_res.scalar_one_or_none()
        b_name = branch.name if branch else "Salon Branch"

        masked_cust = mask_phone_for_log(customer_phone or "unknown")
        created_or_sent: List[Notification] = []

        # 1. Always log approved staff-dashboard escalation notification
        dash_notif, _ = await NotificationService._get_or_create_notification(
            db=db,
            organization_id=organization_id,
            branch_id=branch_id,
            customer_id=None,
            conversation_id=conversation_id,
            recipient_phone=customer_phone,
            channel="staff_dashboard",
            category="escalation",
            notification_type="staff_escalation",
            template_key=None,
            template_vars={"reason": reason, "summary": summary[:300]},
            body_preview=f"Escalation [{reason}] at {b_name} ({masked_cust}): {summary[:200]}",
            dedupe_key=f"esc_dash:{token}",
            scheduled_for=now_utc,
            status="scheduled",
        )
        await NotificationService.dispatch_notification(db, dash_notif, as_of=now_utc)
        created_or_sent.append(dash_notif)

        # 2. Dispatch WhatsApp alert to configured staff escalation phones (outside-24h template)
        settings = await SettingsService.get_effective_settings(
            db=db, organization_id=organization_id, branch_id=branch_id
        )
        raw_phones = settings.get("notifications.staff_escalation_phones") or []
        if isinstance(raw_phones, str):
            raw_phones = [p.strip() for p in raw_phones.split(",") if p.strip()]

        for idx, raw_p in enumerate(raw_phones[:5]):
            try:
                staff_e164 = normalize_phone_e164(str(raw_p))
            except Exception:
                continue

            wa_notif, _ = await NotificationService._get_or_create_notification(
                db=db,
                organization_id=organization_id,
                branch_id=branch_id,
                customer_id=None,
                conversation_id=conversation_id,
                recipient_phone=staff_e164,
                channel="whatsapp",
                category="escalation",
                notification_type="staff_escalation",
                template_key="staff_escalation_alert",
                template_vars={
                    "branch_name": b_name,
                    "customer_phone": masked_cust,
                    "reason": reason[:60],
                    "summary": summary[:200],
                },
                body_preview=f"Staff Alert ({b_name}): {reason} - {summary[:150]}",
                dedupe_key=f"esc_wa:{token}:{idx}:{staff_e164}",
                scheduled_for=now_utc,
                status="scheduled",
            )
            await NotificationService.dispatch_notification(db, wa_notif, provider=provider, as_of=now_utc)
            created_or_sent.append(wa_notif)

        return created_or_sent

    @staticmethod
    async def process_due_reminders(
        db: AsyncSession,
        organization_id: Optional[uuid.UUID] = None,
        as_of: Optional[datetime] = None,
        provider: Optional[WhatsAppProvider] = None,
        limit: int = 50,
    ) -> ProcessRemindersResponse:
        """
        Idempotent reminder & retry processor:
        - Processes due `scheduled` notifications (`scheduled_for <= as_of`)
        - Processes due transient retries (`status == 'queued' and next_retry_at <= as_of`)
        - Automatically cancels stale reminders if appointment was cancelled or version changed.
        """
        now_utc = as_of or datetime.now(timezone.utc)
        stmt = select(Notification).where(
            or_(
                and_(Notification.status == "scheduled", Notification.scheduled_for <= now_utc),
                and_(
                    Notification.status == "queued",
                    Notification.next_retry_at.is_not(None),
                    Notification.next_retry_at <= now_utc,
                    Notification.retry_count <= Notification.max_retries,
                ),
            )
        )
        if organization_id:
            stmt = stmt.where(Notification.organization_id == organization_id)

        stmt = stmt.order_by(Notification.scheduled_for.asc()).limit(limit)
        res = await db.execute(stmt)
        due_rows = res.scalars().all()

        stats = ProcessRemindersResponse(checked=len(due_rows))
        for notif in due_rows:
            # Verify linked appointment is still active and matches version for reminders
            if notif.appointment_id and notif.notification_type.startswith("reminder_"):
                appt_res = await db.execute(
                    select(Appointment).where(Appointment.id == notif.appointment_id)
                )
                appt = appt_res.scalar_one_or_none()
                if not appt or appt.status not in ("confirmed", "pending_payment"):
                    notif.status = "cancelled"
                    notif.cancelled_at = now_utc
                    notif.skip_or_error_reason = (
                        f"Appointment status is '{appt.status if appt else 'missing'}'; reminder cancelled."
                    )
                    notif.updated_at = now_utc
                    await db.commit()
                    stats.cancelled_stale += 1
                    stats.details.append({"id": str(notif.id), "action": "cancelled_stale"})
                    continue
                if notif.appointment_version and appt.version != notif.appointment_version:
                    notif.status = "cancelled"
                    notif.cancelled_at = now_utc
                    notif.skip_or_error_reason = "Stale appointment version reminder cancelled."
                    notif.updated_at = now_utc
                    await db.commit()
                    stats.cancelled_stale += 1
                    stats.details.append({"id": str(notif.id), "action": "cancelled_stale_version"})
                    continue

            updated = await NotificationService.dispatch_notification(
                db=db, notif=notif, provider=provider, as_of=now_utc
            )
            if updated.status in ("sent", "delivered", "read"):
                stats.sent += 1
            elif updated.status == "queued":
                stats.retried_later += 1
            elif updated.status == "skipped":
                stats.skipped += 1
            elif updated.status == "failed":
                stats.failed += 1
            stats.details.append(
                {
                    "id": str(updated.id),
                    "type": updated.notification_type,
                    "status": updated.status,
                    "error_code": updated.error_code,
                }
            )

        return stats

    @staticmethod
    async def sync_delivery_status(
        db: AsyncSession,
        wa_message_id: str,
        new_status: str,
        timestamp: datetime,
        error_code: Optional[str] = None,
        error_message: Optional[str] = None,
    ) -> Optional[Notification]:
        """Synchronizes WhatsApp delivery/read/failed webhook callbacks onto Notification rows."""
        res = await db.execute(
            select(Notification).where(Notification.wa_message_id == wa_message_id)
        )
        notif = res.scalar_one_or_none()
        if not notif:
            return None

        curr_rank = WA_DELIVERY_RANK.get(notif.status, 0)
        next_rank = WA_DELIVERY_RANK.get(new_status, 0)
        if next_rank < curr_rank or (notif.status == "read" and new_status in ("sent", "delivered")):
            return notif

        notif.status = new_status
        if new_status == "sent" and not notif.sent_at:
            notif.sent_at = timestamp
        elif new_status == "delivered":
            notif.delivered_at = timestamp
        elif new_status == "read":
            if not notif.delivered_at:
                notif.delivered_at = timestamp
            notif.read_at = timestamp
        elif new_status == "failed":
            notif.failed_at = timestamp
            notif.error_code = error_code
            notif.skip_or_error_reason = error_message
        notif.updated_at = datetime.now(timezone.utc)
        await db.flush()

        if isinstance(db, AsyncSession) and new_status in ("delivered", "read", "failed"):
            try:
                from app.models.marketing import CampaignRecipient

                rec = (
                    await db.execute(
                        select(CampaignRecipient).where(CampaignRecipient.notification_id == notif.id)
                    )
                ).scalar_one_or_none()
                if rec:
                    rec.status = new_status
                    if new_status == "delivered" and not rec.delivered_at:
                        rec.delivered_at = timestamp
                    elif new_status == "read":
                        if not rec.delivered_at:
                            rec.delivered_at = timestamp
                        rec.read_at = timestamp
                    elif new_status == "failed":
                        rec.skip_reason = error_code or "SEND_FAILED"
                    rec.updated_at = datetime.now(timezone.utc)
                    await db.flush()
            except Exception:
                pass
        return notif

    @staticmethod
    async def list_notifications(
        db: AsyncSession,
        organization_id: uuid.UUID,
        branch_id: Optional[uuid.UUID] = None,
        appointment_id: Optional[uuid.UUID] = None,
        status_filter: Optional[str] = None,
        notification_type: Optional[str] = None,
        channel: Optional[str] = None,
        limit: int = 50,
    ) -> List[Notification]:
        stmt = select(Notification).where(Notification.organization_id == organization_id)
        if branch_id:
            stmt = stmt.where(Notification.branch_id == branch_id)
        if appointment_id:
            stmt = stmt.where(Notification.appointment_id == appointment_id)
        if status_filter:
            stmt = stmt.where(Notification.status == status_filter)
        if notification_type:
            stmt = stmt.where(Notification.notification_type == notification_type)
        if channel:
            stmt = stmt.where(Notification.channel == channel)
        stmt = stmt.order_by(desc(Notification.scheduled_for), desc(Notification.created_at)).limit(limit)
        res = await db.execute(stmt)
        return list(res.scalars().all())
