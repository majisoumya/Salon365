"""Automated Retention Rules, Consent/Frequency-Cap Guardrails & Campaign Execution (Step 22)."""

from datetime import datetime, time, timedelta, timezone
import logging
from typing import Any, Dict, List, Optional, Set
import uuid
from zoneinfo import ZoneInfo

from sqlalchemy import and_, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import AppException, NotFoundError
from app.db.base import generate_uuid
from app.models.appointment import Appointment, AppointmentService as DBAppointmentService
from app.models.audit import AuditLog
from app.models.catalog import Service
from app.models.customer import Customer
from app.models.marketing import Campaign, CampaignRecipient, CustomerSegment, RetentionRule
from app.models.notification import Notification
from app.models.tenancy import Branch
from app.schemas.auth import UserSummary
from app.schemas.marketing import (
    CampaignCreate,
    CampaignRunSummaryResponse,
    RetentionRuleUpdate,
    RetentionRunSummaryResponse,
    SegmentCriteria,
)
from app.services.marketing.segment_service import SegmentService
from app.services.notifications.notification_service import NotificationService, _is_within_quiet_hours, _parse_hhmm
from app.services.settings_service import SettingsService
from app.services.whatsapp.provider import WhatsAppProvider

logger = logging.getLogger(__name__)

DEFAULT_RETENTION_RULES: List[Dict[str, Any]] = [
    {
        "rule_type": "post_treatment_followup",
        "name": "Post-Treatment Care & Feedback Follow-Up",
        "is_enabled": True,  # Enabled by default per Section 18.3
        "template_key": "post_visit_followup",
        "cooldown_days": 1,
        "config": {
            "delay_hours": 24,
            "lookback_days": 7,
            "category": "transactional",
        },
    },
    {
        "rule_type": "repeat_service",
        "name": "Repeat-Service Interval Reminder",
        "is_enabled": False,  # Disabled until owner/staff enables
        "template_key": "repeat_service_reminder",
        "cooldown_days": 14,
        "config": {
            "lead_days_before_due": 3,
            "default_interval_days": 30,
            "preferred_send_hour": 10,
        },
    },
    {
        "rule_type": "inactive_winback",
        "name": "Inactive Customer Win-Back",
        "is_enabled": False,
        "template_key": "inactive_winback",
        "cooldown_days": 30,
        "config": {
            "inactive_days": 60,
            "offer_text": "15% off your next salon visit",
            "preferred_send_hour": 11,
        },
    },
    {
        "rule_type": "birthday_campaign",
        "name": "Customer Birthday Privilege Offer",
        "is_enabled": False,
        "template_key": "birthday_offer",
        "cooldown_days": 330,
        "config": {
            "days_before": 0,
            "offer_text": "20% birthday privilege on any service this week",
            "preferred_send_hour": 9,
        },
    },
]


class RetentionService:
    """Evaluates retention rules & scheduled campaigns with strict consent, frequency caps & deduplication."""

    @staticmethod
    async def list_or_init_rules(
        db: AsyncSession,
        organization_id: uuid.UUID,
        branch_id: Optional[uuid.UUID] = None,
    ) -> List[RetentionRule]:
        stmt = select(RetentionRule).where(RetentionRule.organization_id == organization_id)
        if branch_id:
            stmt = stmt.where(
                (RetentionRule.branch_id.is_(None)) | (RetentionRule.branch_id == branch_id)
            )
        res = await db.execute(stmt.order_by(RetentionRule.rule_type.asc()))
        rules = list(res.scalars().all())

        existing_types = {r.rule_type for r in rules}
        created_any = False
        now_utc = datetime.now(timezone.utc)
        for spec in DEFAULT_RETENTION_RULES:
            if spec["rule_type"] not in existing_types:
                row = RetentionRule(
                    id=generate_uuid(),
                    organization_id=organization_id,
                    branch_id=None,
                    rule_type=spec["rule_type"],
                    name=spec["name"],
                    is_enabled=spec["is_enabled"],
                    template_key=spec["template_key"],
                    config=dict(spec["config"]),
                    cooldown_days=spec["cooldown_days"],
                    created_at=now_utc,
                    updated_at=now_utc,
                )
                db.add(row)
                rules.append(row)
                created_any = True

        if created_any:
            await db.commit()
        return sorted(rules, key=lambda r: r.rule_type)

    @staticmethod
    async def update_rule(
        db: AsyncSession,
        organization_id: uuid.UUID,
        rule_type: str,
        data: RetentionRuleUpdate,
        actor_user: UserSummary,
    ) -> RetentionRule:
        rules = await RetentionService.list_or_init_rules(db, organization_id, branch_id=data.branch_id)
        target: Optional[RetentionRule] = None
        for r in rules:
            if r.rule_type == rule_type and r.branch_id == data.branch_id:
                target = r
                break
        if not target:
            # Find org-level template if branch-specific override requested
            base = next((r for r in rules if r.rule_type == rule_type), None)
            if not base:
                raise NotFoundError(f"Retention rule '{rule_type}' not found.")
            if data.branch_id:
                target = RetentionRule(
                    id=generate_uuid(),
                    organization_id=organization_id,
                    branch_id=data.branch_id,
                    rule_type=base.rule_type,
                    name=base.name,
                    is_enabled=base.is_enabled,
                    template_key=base.template_key,
                    config=dict(base.config or {}),
                    cooldown_days=base.cooldown_days,
                )
                db.add(target)
                await db.flush()
            else:
                target = base

        before = {
            "is_enabled": target.is_enabled,
            "cooldown_days": target.cooldown_days,
            "config": target.config,
        }
        if data.is_enabled is not None:
            target.is_enabled = data.is_enabled
        if data.segment_id is not None:
            target.segment_id = data.segment_id
        if data.cooldown_days is not None:
            target.cooldown_days = data.cooldown_days
        if data.config is not None:
            merged = dict(target.config or {})
            merged.update(data.config)
            target.config = merged
        target.updated_at = datetime.now(timezone.utc)

        db.add(
            AuditLog(
                id=generate_uuid(),
                organization_id=organization_id,
                branch_id=target.branch_id,
                actor_type="user",
                actor_id=str(actor_user.id),
                action="marketing.retention_rule_updated",
                entity_type="retention_rules",
                entity_id=str(target.id),
                before_state=before,
                after_state={
                    "is_enabled": target.is_enabled,
                    "cooldown_days": target.cooldown_days,
                    "config": target.config,
                },
            )
        )
        await db.commit()
        await db.refresh(target)
        return target

    @staticmethod
    async def cancel_marketing_on_opt_out(
        db: AsyncSession,
        organization_id: uuid.UUID,
        customer_id: uuid.UUID,
        as_of: Optional[datetime] = None,
    ) -> int:
        """Cancels any scheduled/queued marketing notifications immediately when a customer opts out."""
        now_utc = as_of or datetime.now(timezone.utc)
        res = await db.execute(
            select(Notification).where(
                Notification.organization_id == organization_id,
                Notification.customer_id == customer_id,
                Notification.category == "marketing",
                Notification.status.in_(("scheduled", "queued")),
            )
        )
        rows = res.scalars().all()
        for r in rows:
            r.status = "cancelled"
            r.cancelled_at = now_utc
            r.skip_or_error_reason = "CUSTOMER_MARKETING_OPTED_OUT"
            r.updated_at = now_utc
        if rows:
            await db.flush()
        return len(rows)

    @staticmethod
    async def _marketing_sends_last_7_days(
        db: AsyncSession,
        organization_id: uuid.UUID,
        customer_id: uuid.UUID,
        now_utc: datetime,
    ) -> int:
        week_ago = now_utc - timedelta(days=7)
        res = await db.execute(
            select(func.count(Notification.id)).where(
                Notification.organization_id == organization_id,
                Notification.customer_id == customer_id,
                Notification.category == "marketing",
                Notification.status.in_(("scheduled", "queued", "sent", "delivered", "read")),
                Notification.created_at >= week_ago,
            )
        )
        return int(res.scalar_one() or 0)

    @staticmethod
    async def _has_recent_notification_by_type(
        db: AsyncSession,
        organization_id: uuid.UUID,
        customer_id: uuid.UUID,
        notification_type: str,
        cooldown_days: int,
        now_utc: datetime,
    ) -> bool:
        if cooldown_days <= 0:
            return False
        cutoff = now_utc - timedelta(days=cooldown_days)
        res = await db.execute(
            select(Notification.id)
            .where(
                Notification.organization_id == organization_id,
                Notification.customer_id == customer_id,
                Notification.notification_type == notification_type,
                Notification.status.in_(("scheduled", "queued", "sent", "delivered", "read")),
                Notification.created_at >= cutoff,
            )
            .limit(1)
        )
        return res.scalar_one_or_none() is not None

    @staticmethod
    async def _future_booked_customer_ids(
        db: AsyncSession,
        organization_id: uuid.UUID,
        now_utc: datetime,
    ) -> Set[uuid.UUID]:
        res = await db.execute(
            select(Appointment.customer_id).where(
                Appointment.organization_id == organization_id,
                Appointment.status.in_(("confirmed", "pending_payment")),
                Appointment.start_at > now_utc,
            )
        )
        return set(res.scalars().all())

    @staticmethod
    async def _resolve_segment_filter_ids(
        db: AsyncSession,
        organization_id: uuid.UUID,
        segment_id: Optional[uuid.UUID],
        branch_id: Optional[uuid.UUID],
        as_of: datetime,
    ) -> Optional[Set[uuid.UUID]]:
        if not segment_id:
            return None
        seg_res = await db.execute(
            select(CustomerSegment).where(
                CustomerSegment.id == segment_id,
                CustomerSegment.organization_id == organization_id,
            )
        )
        seg = seg_res.scalar_one_or_none()
        if not seg:
            return None
        criteria = SegmentCriteria.model_validate(seg.criteria or {})
        snaps = await SegmentService.load_customer_snapshots(
            db, organization_id, branch_id=branch_id, as_of=as_of
        )
        return {s.customer.id for s in snaps if SegmentService.evaluate_snapshot_matches(s, criteria)}

    @staticmethod
    async def run_retention_rules(
        db: AsyncSession,
        organization_id: uuid.UUID,
        branch_id: Optional[uuid.UUID] = None,
        rule_types: Optional[List[str]] = None,
        as_of: Optional[datetime] = None,
        provider: Optional[WhatsAppProvider] = None,
    ) -> RetentionRunSummaryResponse:
        """
        Evaluates enabled retention rules using real completed visits, service intervals,
        birthdays, consent/opt-outs, quiet hours, cooldowns, future-booking suppression,
        and weekly frequency caps.
        """
        now_utc = as_of or datetime.now(timezone.utc)
        rules = await RetentionService.list_or_init_rules(db, organization_id, branch_id=branch_id)
        enabled_rules = [
            r
            for r in rules
            if r.is_enabled and (not rule_types or r.rule_type in rule_types)
        ]

        summary = RetentionRunSummaryResponse(evaluated_rules=len(enabled_rules))
        if not enabled_rules:
            return summary

        settings = await SettingsService.get_effective_settings(
            db=db, organization_id=organization_id, branch_id=branch_id
        )
        max_per_week = int(settings.get("notifications.max_marketing_per_week", 2) or 2)
        q_start = _parse_hhmm(settings.get("notifications.quiet_hours_start"), time(21, 0))
        q_end = _parse_hhmm(settings.get("notifications.quiet_hours_end"), time(9, 0))

        # Primary branch lookup for timezone resolution
        br_res = await db.execute(
            select(Branch).where(
                Branch.organization_id == organization_id,
                Branch.deleted_at.is_(None),
            )
        )
        branches = {b.id: b for b in br_res.scalars().all()}
        default_branch = branches.get(branch_id) if branch_id else next(iter(branches.values()), None)
        if not default_branch:
            return summary

        future_booked = await RetentionService._future_booked_customer_ids(db, organization_id, now_utc)

        for rule in enabled_rules:
            target_branch = branches.get(rule.branch_id) if rule.branch_id else default_branch
            if not target_branch:
                continue
            try:
                tz = ZoneInfo(target_branch.timezone or "Asia/Kolkata")
            except Exception:
                tz = ZoneInfo("Asia/Kolkata")
            now_local = now_utc.astimezone(tz)
            cfg = dict(rule.config or {})
            segment_allow_ids = await RetentionService._resolve_segment_filter_ids(
                db, organization_id, rule.segment_id, branch_id or rule.branch_id, now_utc
            )

            # ------------------------------------------------------------------
            # 1. POST-TREATMENT FOLLOW-UP (Transactional, delay_hours after completed visit)
            # ------------------------------------------------------------------
            if rule.rule_type == "post_treatment_followup":
                delay_hours = int(cfg.get("delay_hours", 24) or 24)
                lookback_days = int(cfg.get("lookback_days", 7) or 7)
                eligible_cutoff = now_utc - timedelta(hours=delay_hours)
                min_cutoff = now_utc - timedelta(days=lookback_days)

                appt_stmt = (
                    select(Appointment)
                    .options(
                        selectinload(Appointment.customer).selectinload(Customer.preferences),
                        selectinload(Appointment.branch),
                    )
                    .where(
                        Appointment.organization_id == organization_id,
                        Appointment.status == "completed",
                        Appointment.end_at <= eligible_cutoff,
                        Appointment.end_at >= min_cutoff,
                    )
                )
                if branch_id or rule.branch_id:
                    appt_stmt = appt_stmt.where(Appointment.branch_id == (branch_id or rule.branch_id))

                appts = (await db.execute(appt_stmt)).scalars().all()
                for appt in appts:
                    cust = appt.customer
                    if not cust or cust.deleted_at is not None:
                        continue
                    if segment_allow_ids is not None and cust.id not in segment_allow_ids:
                        continue
                    if not cust.whatsapp_opt_in:
                        summary.skipped_opt_out += 1
                        continue
                    if cust.preferences and cust.preferences.quiet_hours and _is_within_quiet_hours(now_local, q_start, q_end):
                        summary.skipped_quiet_hours += 1
                        continue

                    notif, created = await NotificationService._get_or_create_notification(
                        db=db,
                        organization_id=organization_id,
                        branch_id=appt.branch_id,
                        customer_id=cust.id,
                        appointment_id=appt.id,
                        recipient_phone=cust.phone_e164,
                        channel="whatsapp",
                        category="transactional",
                        notification_type="post_treatment_followup",
                        template_key=rule.template_key,
                        template_vars={
                            "customer_name": cust.full_name,
                            "branch_name": appt.branch.name if appt.branch else target_branch.name,
                        },
                        body_preview=f"Post-visit care follow-up from {appt.branch.name if appt.branch else target_branch.name}",
                        dedupe_key=f"ret:followup:{appt.id}",
                        scheduled_for=now_utc,
                        status="scheduled",
                    )
                    if not created:
                        summary.skipped_cooldown_or_existing += 1
                        continue
                    dispatched = await NotificationService.dispatch_notification(db, notif, provider=provider, as_of=now_utc)
                    if dispatched.status in ("sent", "delivered", "read"):
                        summary.notifications_sent += 1
                    elif dispatched.status == "skipped":
                        summary.skipped_opt_out += 1

            # ------------------------------------------------------------------
            # 2. MARKETING RETENTION RULES (quiet hours + marketing_opt_in + weekly cap)
            # ------------------------------------------------------------------
            else:
                if _is_within_quiet_hours(now_local, q_start, q_end):
                    summary.skipped_quiet_hours += 1
                    summary.details.append({"rule": rule.rule_type, "action": "deferred_quiet_hours"})
                    continue

                if rule.rule_type == "repeat_service":
                    lead_days = int(cfg.get("lead_days_before_due", 3) or 3)
                    default_interval = int(cfg.get("default_interval_days", 30) or 30)

                    # Query completed service visits with Service metadata
                    line_res = await db.execute(
                        select(
                            Appointment.customer_id,
                            Appointment.branch_id,
                            Appointment.completed_at,
                            Appointment.end_at,
                            Service.id,
                            Service.name,
                            Service.repeat_interval_days,
                        )
                        .join(DBAppointmentService, DBAppointmentService.appointment_id == Appointment.id)
                        .join(Service, Service.id == DBAppointmentService.service_id)
                        .where(
                            Appointment.organization_id == organization_id,
                            Appointment.status == "completed",
                        )
                        .order_by(Appointment.end_at.desc())
                    )
                    seen_pairs: Set[tuple] = set()
                    for cid, b_id, comp_at, end_at, srv_id, srv_name, rep_days in line_res.all():
                        if (cid, srv_id) in seen_pairs:
                            continue
                        seen_pairs.add((cid, srv_id))
                        if cid in future_booked:
                            summary.skipped_cooldown_or_existing += 1
                            continue
                        if segment_allow_ids is not None and cid not in segment_allow_ids:
                            continue
                        interval_days = int(rep_days or default_interval)
                        ref_dt = comp_at or end_at
                        if ref_dt.tzinfo is None:
                            ref_dt = ref_dt.replace(tzinfo=timezone.utc)
                        due_at = ref_dt + timedelta(days=max(1, interval_days - lead_days))
                        if now_utc < due_at:
                            continue

                        cust = (
                            await db.execute(
                                select(Customer)
                                .options(selectinload(Customer.preferences))
                                .where(Customer.id == cid, Customer.deleted_at.is_(None))
                            )
                        ).scalar_one_or_none()
                        if not cust:
                            continue
                        if not SegmentService.is_customer_marketing_consented(cust):
                            summary.skipped_opt_out += 1
                            continue
                        if cust.preferences and cust.preferences.quiet_hours:
                            summary.skipped_quiet_hours += 1
                            continue
                        if await RetentionService._has_recent_notification_by_type(
                            db, organization_id, cid, "repeat_service_reminder", rule.cooldown_days, now_utc
                        ):
                            summary.skipped_cooldown_or_existing += 1
                            continue
                        if await RetentionService._marketing_sends_last_7_days(db, organization_id, cid, now_utc) >= max_per_week:
                            summary.skipped_freq_cap += 1
                            continue

                        dedupe_key = f"ret:repeat:{cid}:{srv_id}:{ref_dt.date()}"
                        notif, created = await NotificationService._get_or_create_notification(
                            db=db,
                            organization_id=organization_id,
                            branch_id=branch_id or b_id,
                            customer_id=cid,
                            recipient_phone=cust.phone_e164,
                            channel="whatsapp",
                            category="marketing",
                            notification_type="repeat_service_reminder",
                            template_key=rule.template_key,
                            template_vars={"customer_name": cust.full_name, "service_name": srv_name},
                            body_preview=f"Time for your next {srv_name}!",
                            dedupe_key=dedupe_key,
                            scheduled_for=now_utc,
                            status="scheduled",
                        )
                        if not created:
                            summary.skipped_cooldown_or_existing += 1
                            continue
                        dispatched = await NotificationService.dispatch_notification(db, notif, provider=provider, as_of=now_utc)
                        if dispatched.status in ("sent", "delivered", "read"):
                            summary.notifications_sent += 1

                elif rule.rule_type == "inactive_winback":
                    inactive_days = int(cfg.get("inactive_days", 60) or 60)
                    offer_text = str(cfg.get("offer_text") or "15% off your next salon visit")
                    snaps = await SegmentService.load_customer_snapshots(
                        db, organization_id, branch_id=branch_id or rule.branch_id, as_of=now_utc
                    )
                    for snap in snaps:
                        cust = snap.customer
                        if cust.id in future_booked:
                            summary.skipped_cooldown_or_existing += 1
                            continue
                        if segment_allow_ids is not None and cust.id not in segment_allow_ids:
                            continue
                        if snap.last_visit_days_ago is None or snap.last_visit_days_ago < inactive_days:
                            continue
                        if not SegmentService.is_customer_marketing_consented(cust):
                            summary.skipped_opt_out += 1
                            continue
                        if cust.preferences and cust.preferences.quiet_hours:
                            summary.skipped_quiet_hours += 1
                            continue
                        if await RetentionService._has_recent_notification_by_type(
                            db, organization_id, cust.id, "inactive_winback", rule.cooldown_days, now_utc
                        ):
                            summary.skipped_cooldown_or_existing += 1
                            continue
                        if await RetentionService._marketing_sends_last_7_days(db, organization_id, cust.id, now_utc) >= max_per_week:
                            summary.skipped_freq_cap += 1
                            continue

                        dedupe_key = f"ret:inactive:{cust.id}:{now_local.strftime('%Y-%m')}"
                        notif, created = await NotificationService._get_or_create_notification(
                            db=db,
                            organization_id=organization_id,
                            branch_id=branch_id or cust.preferred_branch_id or target_branch.id,
                            customer_id=cust.id,
                            recipient_phone=cust.phone_e164,
                            channel="whatsapp",
                            category="marketing",
                            notification_type="inactive_winback",
                            template_key=rule.template_key,
                            template_vars={"customer_name": cust.full_name, "offer_text": offer_text},
                            body_preview=f"We miss you! Enjoy {offer_text}",
                            dedupe_key=dedupe_key,
                            scheduled_for=now_utc,
                            status="scheduled",
                        )
                        if not created:
                            summary.skipped_cooldown_or_existing += 1
                            continue
                        dispatched = await NotificationService.dispatch_notification(db, notif, provider=provider, as_of=now_utc)
                        if dispatched.status in ("sent", "delivered", "read"):
                            summary.notifications_sent += 1

                elif rule.rule_type == "birthday_campaign":
                    days_before = int(cfg.get("days_before", 0) or 0)
                    offer_text = str(cfg.get("offer_text") or "20% birthday privilege on any service")
                    target_date = (now_local + timedelta(days=days_before)).date()

                    custs = (
                        await db.execute(
                            select(Customer)
                            .options(selectinload(Customer.preferences))
                            .where(
                                Customer.organization_id == organization_id,
                                Customer.deleted_at.is_(None),
                                Customer.date_of_birth.is_not(None),
                            )
                        )
                    ).scalars().all()

                    for cust in custs:
                        if not cust.date_of_birth:
                            continue
                        if (cust.date_of_birth.month, cust.date_of_birth.day) != (target_date.month, target_date.day):
                            continue
                        if segment_allow_ids is not None and cust.id not in segment_allow_ids:
                            continue
                        if not SegmentService.is_customer_marketing_consented(cust):
                            summary.skipped_opt_out += 1
                            continue
                        if cust.preferences and cust.preferences.quiet_hours:
                            summary.skipped_quiet_hours += 1
                            continue
                        if await RetentionService._marketing_sends_last_7_days(db, organization_id, cust.id, now_utc) >= max_per_week:
                            summary.skipped_freq_cap += 1
                            continue

                        dedupe_key = f"ret:birthday:{cust.id}:{target_date.year}"
                        notif, created = await NotificationService._get_or_create_notification(
                            db=db,
                            organization_id=organization_id,
                            branch_id=branch_id or cust.preferred_branch_id or target_branch.id,
                            customer_id=cust.id,
                            recipient_phone=cust.phone_e164,
                            channel="whatsapp",
                            category="marketing",
                            notification_type="birthday_offer",
                            template_key=rule.template_key,
                            template_vars={"customer_name": cust.full_name, "offer_text": offer_text},
                            body_preview=f"Happy Birthday {cust.full_name}! {offer_text}",
                            dedupe_key=dedupe_key,
                            scheduled_for=now_utc,
                            status="scheduled",
                        )
                        if not created:
                            summary.skipped_cooldown_or_existing += 1
                            continue
                        dispatched = await NotificationService.dispatch_notification(db, notif, provider=provider, as_of=now_utc)
                        if dispatched.status in ("sent", "delivered", "read"):
                            summary.notifications_sent += 1

            rule.last_run_at = now_utc
            summary.details.append({"rule_type": rule.rule_type, "ran_at": now_utc.isoformat()})

        await db.commit()
        return summary

    # ========================================================================
    # CAMPAIGN CREATION, CONTROL & SCHEDULED EXECUTION
    # ========================================================================

    @staticmethod
    async def create_campaign(
        db: AsyncSession,
        organization_id: uuid.UUID,
        data: CampaignCreate,
    ) -> Campaign:
        now_utc = datetime.now(timezone.utc)
        if data.segment_id:
            seg_res = await db.execute(
                select(CustomerSegment.id).where(
                    CustomerSegment.id == data.segment_id,
                    CustomerSegment.organization_id == organization_id,
                )
            )
            if not seg_res.scalar_one_or_none():
                raise NotFoundError(f"Segment '{data.segment_id}' not found.")

        camp = Campaign(
            id=generate_uuid(),
            organization_id=organization_id,
            branch_id=data.branch_id,
            segment_id=data.segment_id,
            name=data.name.strip(),
            campaign_type=data.campaign_type,
            template_key=data.template_key,
            template_vars={"offer_text": data.offer_text.strip()},
            schedule_at=data.schedule_at or now_utc,
            status="scheduled",
            stats={"sent": 0, "skipped_opt_out": 0, "skipped_freq_cap": 0, "failed": 0},
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(camp)
        await db.commit()
        await db.refresh(camp)
        return camp

    @staticmethod
    async def update_campaign_status(
        db: AsyncSession,
        organization_id: uuid.UUID,
        campaign_id: uuid.UUID,
        new_status: str,
    ) -> Campaign:
        res = await db.execute(
            select(Campaign).where(
                Campaign.id == campaign_id, Campaign.organization_id == organization_id
            )
        )
        camp = res.scalar_one_or_none()
        if not camp:
            raise NotFoundError(f"Campaign '{campaign_id}' not found.")
        if camp.status in ("completed", "cancelled"):
            raise AppException("CAMPAIGN_FINALIZED", f"Campaign in '{camp.status}' state cannot change.", 400)

        camp.status = new_status
        camp.updated_at = datetime.now(timezone.utc)
        await db.commit()
        await db.refresh(camp)
        return camp

    @staticmethod
    async def process_due_campaigns(
        db: AsyncSession,
        organization_id: Optional[uuid.UUID] = None,
        as_of: Optional[datetime] = None,
        provider: Optional[WhatsAppProvider] = None,
    ) -> CampaignRunSummaryResponse:
        now_utc = as_of or datetime.now(timezone.utc)
        stmt = select(Campaign).where(
            Campaign.status == "scheduled",
            Campaign.schedule_at <= now_utc,
        )
        if organization_id:
            stmt = stmt.where(Campaign.organization_id == organization_id)

        campaigns = list((await db.execute(stmt)).scalars().all())
        run_sum = CampaignRunSummaryResponse(campaigns_processed=len(campaigns))

        for camp in campaigns:
            if camp.approval_status != "approved":
                run_sum.skipped_unapproved += 1
                continue

            br_res = await db.execute(
                select(Branch).where(
                    Branch.organization_id == camp.organization_id,
                    Branch.deleted_at.is_(None),
                )
            )
            branches = {b.id: b for b in br_res.scalars().all()}
            target_branch = branches.get(camp.branch_id) if camp.branch_id else next(iter(branches.values()), None)
            if not target_branch:
                continue

            settings = await SettingsService.get_effective_settings(
                db=db, organization_id=camp.organization_id, branch_id=target_branch.id
            )
            max_per_week = int(settings.get("notifications.max_marketing_per_week", 2) or 2)
            q_start = _parse_hhmm(settings.get("notifications.quiet_hours_start"), time(21, 0))
            q_end = _parse_hhmm(settings.get("notifications.quiet_hours_end"), time(9, 0))
            try:
                tz = ZoneInfo(target_branch.timezone or "Asia/Kolkata")
            except Exception:
                tz = ZoneInfo("Asia/Kolkata")

            if _is_within_quiet_hours(now_utc.astimezone(tz), q_start, q_end):
                run_sum.skipped_quiet_hours += 1
                continue

            # Resolve segment audience
            criteria = SegmentCriteria(match_mode="all", rules=[])
            if camp.segment_id:
                seg_row = (
                    await db.execute(select(CustomerSegment).where(CustomerSegment.id == camp.segment_id))
                ).scalar_one_or_none()
                if seg_row:
                    criteria = SegmentCriteria.model_validate(seg_row.criteria or {})

            snaps = await SegmentService.load_customer_snapshots(
                db, camp.organization_id, branch_id=camp.branch_id, as_of=now_utc
            )
            matched_custs = [
                s.customer for s in snaps if SegmentService.evaluate_snapshot_matches(s, criteria)
            ]

            camp.status = "running"
            sent_cnt = 0
            opt_out_cnt = 0
            cap_cnt = 0
            fail_cnt = 0

            for cust in matched_custs:
                # CampaignRecipient unique check prevents double-materializing on retries
                existing_rec = (
                    await db.execute(
                        select(CampaignRecipient).where(
                            CampaignRecipient.campaign_id == camp.id,
                            CampaignRecipient.customer_id == cust.id,
                        )
                    )
                ).scalar_one_or_none()
                if existing_rec:
                    continue

                rec = CampaignRecipient(
                    id=generate_uuid(),
                    organization_id=camp.organization_id,
                    campaign_id=camp.id,
                    customer_id=cust.id,
                    status="queued",
                    created_at=now_utc,
                    updated_at=now_utc,
                )
                db.add(rec)

                if not SegmentService.is_customer_marketing_consented(cust):
                    rec.status = "skipped_opt_out"
                    rec.skip_reason = "CUSTOMER_MARKETING_OPTED_OUT"
                    opt_out_cnt += 1
                    continue

                if await RetentionService._marketing_sends_last_7_days(db, camp.organization_id, cust.id, now_utc) >= max_per_week:
                    rec.status = "skipped_freq_cap"
                    rec.skip_reason = "WEEKLY_FREQUENCY_CAP_REACHED"
                    cap_cnt += 1
                    continue

                tvars = {"customer_name": cust.full_name, **dict(camp.template_vars or {})}
                if camp.template_key == "repeat_service_reminder" and "service_name" not in tvars:
                    tvars["service_name"] = camp.name

                notif, _ = await NotificationService._get_or_create_notification(
                    db=db,
                    organization_id=camp.organization_id,
                    branch_id=camp.branch_id or cust.preferred_branch_id or target_branch.id,
                    customer_id=cust.id,
                    recipient_phone=cust.phone_e164,
                    channel="whatsapp",
                    category="marketing",
                    notification_type=f"campaign_{camp.campaign_type}",
                    template_key=camp.template_key,
                    template_vars=tvars,
                    body_preview=f"Campaign {camp.name}: {tvars.get('offer_text', '')}",
                    dedupe_key=f"camp:{camp.id}:{cust.id}",
                    scheduled_for=now_utc,
                    status="scheduled",
                )
                rec.notification_id = notif.id
                dispatched = await NotificationService.dispatch_notification(db, notif, provider=provider, as_of=now_utc)
                if dispatched.status in ("sent", "delivered", "read"):
                    rec.status = "sent"
                    sent_cnt += 1
                else:
                    rec.status = "failed"
                    rec.skip_reason = dispatched.error_code
                    fail_cnt += 1

            camp.status = "completed"
            camp.stats = {
                "total_matched": len(matched_custs),
                "sent": sent_cnt,
                "skipped_opt_out": opt_out_cnt,
                "skipped_freq_cap": cap_cnt,
                "failed": fail_cnt,
            }
            camp.updated_at = datetime.now(timezone.utc)
            run_sum.sent += sent_cnt
            run_sum.skipped_opt_out += opt_out_cnt
            run_sum.skipped_freq_cap += cap_cnt
            run_sum.failed += fail_cnt

        await db.commit()
        return run_sum
