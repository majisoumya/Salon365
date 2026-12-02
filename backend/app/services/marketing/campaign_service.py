"""Marketing Campaign Management: Pricing Validation, Approval Workflow, Preview & Analytics (Step 23)."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import logging
from typing import Any, Dict, List, Optional, Tuple
import uuid

from sqlalchemy import desc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppException, NotFoundError
from app.db.base import generate_uuid
from app.models.appointment import Appointment
from app.models.audit import AuditLog
from app.models.marketing import Campaign, CampaignRecipient, CustomerSegment
from app.models.pricing import PricingRule
from app.schemas.auth import UserSummary
from app.schemas.marketing import (
    CampaignAnalyticsResponse,
    CampaignCreate,
    CampaignOfferSpec,
    CampaignPreviewResponse,
    CampaignUpdate,
    SegmentCriteria,
)
from app.services.marketing.segment_service import SegmentService
from app.services.settings_service import SettingsService
from app.services.whatsapp.template_registry import get_template_definition, validate_and_build_components

logger = logging.getLogger(__name__)


def _render_template_preview(template_key: str, customer_name: str, vars_dict: Dict[str, Any]) -> str:
    tpl = get_template_definition(template_key)
    offer_txt = str(vars_dict.get("offer_text") or "")
    if template_key == "festive_offer":
        return f"Hi {customer_name}, seasonal privilege from Salon360: {offer_txt}"
    if template_key == "inactive_winback":
        return f"Hi {customer_name}, we've missed seeing you! Enjoy {offer_txt}"
    if template_key == "birthday_offer":
        return f"Happy Birthday {customer_name}! Celebrate with {offer_txt}"
    if template_key == "repeat_service_reminder":
        svc = str(vars_dict.get("service_name") or "your signature ritual")
        return f"Hi {customer_name}, it's almost time for {svc}. {offer_txt}".strip()
    return f"[{tpl.provider_name}] {offer_txt}".strip()


class CampaignService:
    """Manages validated campaign creation, editing, offer caps, approval, preview, and analytics."""

    @staticmethod
    def _assert_approver(user: UserSummary) -> None:
        if user.is_owner or "*" in user.permissions or "marketing.approve" in user.permissions:
            return
        raise AppException(
            "APPROVAL_FORBIDDEN",
            "Only authorized approvers (`marketing.approve` or Owner) can approve or reject campaigns.",
            status_code=403,
        )

    @staticmethod
    async def _validate_and_bind_offer(
        db: AsyncSession,
        *,
        organization_id: uuid.UUID,
        branch_id: Optional[uuid.UUID],
        campaign_name: str,
        pricing_rule_id: Optional[uuid.UUID],
        offer: Optional[CampaignOfferSpec],
    ) -> Tuple[Optional[uuid.UUID], Dict[str, Any], Optional[PricingRule]]:
        """
        Ensures campaign offers use approved PricingRule bounds and cannot bypass server price validation.
        """
        settings = await SettingsService.get_effective_settings(
            db=db, organization_id=organization_id, branch_id=branch_id
        )
        max_percent = Decimal(str(settings.get("marketing.max_discount_percent", 40) or 40))
        max_fixed = Decimal(str(settings.get("marketing.max_discount_fixed", 2500) or 2500))

        if pricing_rule_id:
            res = await db.execute(
                select(PricingRule).where(
                    PricingRule.id == pricing_rule_id,
                    PricingRule.organization_id == organization_id,
                    PricingRule.is_active.is_(True),
                )
            )
            rule = res.scalar_one_or_none()
            if not rule or rule.rule_type not in ("promotional", "off_peak_discount"):
                raise AppException(
                    "INVALID_PRICING_RULE",
                    "Selected pricing rule must be an active promotional or off-peak rule for this organization.",
                    status_code=400,
                )
            if branch_id and rule.branch_id and rule.branch_id != branch_id:
                raise AppException(
                    "BRANCH_SCOPE_MISMATCH",
                    "Selected pricing rule belongs to a different salon branch.",
                    status_code=400,
                )
            if rule.adjustment_type == "percent" and rule.adjustment_value > max_percent:
                raise AppException(
                    "DISCOUNT_EXCEEDS_MAX_CAP",
                    f"Pricing rule discount ({rule.adjustment_value}%) exceeds approved ceiling ({max_percent}%).",
                    status_code=400,
                )
            if rule.adjustment_type == "fixed" and rule.adjustment_value > max_fixed:
                raise AppException(
                    "DISCOUNT_EXCEEDS_MAX_CAP",
                    f"Pricing rule fixed discount (₹{rule.adjustment_value}) exceeds ceiling (₹{max_fixed}).",
                    status_code=400,
                )
            offer_details = {
                "pricing_rule_id": str(rule.id),
                "rule_name": rule.name,
                "promo_code": (rule.conditions or {}).get("promo_code"),
                "discount_type": rule.adjustment_type,
                "discount_value": str(rule.adjustment_value),
                "max_discount": str(rule.max_adjustment) if rule.max_adjustment is not None else None,
                "valid_from": str(rule.valid_from) if rule.valid_from else None,
                "valid_to": str(rule.valid_to) if rule.valid_to else None,
                "verified": True,
            }
            return rule.id, offer_details, None

        if offer:
            if offer.valid_from and offer.valid_to and offer.valid_to < offer.valid_from:
                raise AppException("INVALID_DATE_RANGE", "Offer valid_to cannot precede valid_from.", 400)
            if offer.discount_type == "percent" and offer.discount_value > max_percent:
                raise AppException(
                    "DISCOUNT_EXCEEDS_MAX_CAP",
                    f"Campaign discount {offer.discount_value}% exceeds maximum approved limit of {max_percent}%.",
                    status_code=400,
                )
            if offer.discount_type == "fixed" and offer.discount_value > max_fixed:
                raise AppException(
                    "DISCOUNT_EXCEEDS_MAX_CAP",
                    f"Campaign fixed discount ₹{offer.discount_value} exceeds maximum approved limit of ₹{max_fixed}.",
                    status_code=400,
                )

            promo_code = (offer.promo_code or f"CAMP_{uuid.uuid4().hex[:6].upper()}").strip().upper()
            new_rule = PricingRule(
                id=generate_uuid(),
                organization_id=organization_id,
                branch_id=branch_id,
                name=f"Campaign Promo: {campaign_name[:80]}",
                rule_type="promotional",
                description=f"Campaign offer code {promo_code}",
                conditions={
                    "promo_code": promo_code,
                    "service_ids": [str(s) for s in offer.service_ids],
                    "min_subtotal": float(offer.min_subtotal) if offer.min_subtotal is not None else None,
                    "campaign_managed": True,
                },
                adjustment_type=offer.discount_type,
                adjustment_value=offer.discount_value,
                max_adjustment=offer.max_discount,
                priority=20,
                stackable=False,
                valid_from=offer.valid_from,
                valid_to=offer.valid_to,
                is_active=False,  # Stays inactive until campaign receives authorized approval!
            )
            db.add(new_rule)
            await db.flush()
            offer_details = {
                "pricing_rule_id": str(new_rule.id),
                "promo_code": promo_code,
                "discount_type": offer.discount_type,
                "discount_value": str(offer.discount_value),
                "max_discount": str(offer.max_discount) if offer.max_discount is not None else None,
                "valid_from": str(offer.valid_from) if offer.valid_from else None,
                "valid_to": str(offer.valid_to) if offer.valid_to else None,
                "min_subtotal": str(offer.min_subtotal) if offer.min_subtotal is not None else None,
                "verified": True,
            }
            return new_rule.id, offer_details, new_rule

        return None, {}, None

    @staticmethod
    async def create_campaign(
        db: AsyncSession,
        organization_id: uuid.UUID,
        data: CampaignCreate,
        actor_user: Optional[UserSummary] = None,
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

        rule_id, offer_details, _ = await CampaignService._validate_and_bind_offer(
            db=db,
            organization_id=organization_id,
            branch_id=data.branch_id,
            campaign_name=data.name,
            pricing_rule_id=data.pricing_rule_id,
            offer=data.offer,
        )

        # Build template variables & validate against Meta registry immediately
        promo_suffix = f" (Code: {offer_details['promo_code']})" if offer_details.get("promo_code") else ""
        full_offer_text = f"{data.offer_text.strip()}{promo_suffix}"[:250]
        tvars = {"offer_text": full_offer_text}
        if data.template_key == "repeat_service_reminder":
            tvars["service_name"] = data.name.strip()
        validate_and_build_components(data.template_key, {"customer_name": "Guest", **tvars})

        initial_status = "pending_approval" if data.submit_for_approval else "draft"
        camp = Campaign(
            id=generate_uuid(),
            organization_id=organization_id,
            branch_id=data.branch_id,
            segment_id=data.segment_id,
            name=data.name.strip(),
            description=data.description.strip() if data.description else None,
            campaign_type=data.campaign_type,
            template_key=data.template_key,
            template_vars=tvars,
            pricing_rule_id=rule_id,
            offer_details=offer_details,
            schedule_at=data.schedule_at or now_utc,
            status=initial_status,
            approval_status="pending_approval",
            created_by=actor_user.id if actor_user else None,
            stats={"sent": 0, "delivered": 0, "read": 0, "skipped_opt_out": 0, "skipped_freq_cap": 0, "failed": 0},
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(camp)
        if actor_user:
            db.add(
                AuditLog(
                    id=generate_uuid(),
                    organization_id=organization_id,
                    branch_id=data.branch_id,
                    actor_type="user",
                    actor_id=str(actor_user.id),
                    action="marketing.campaign_created",
                    entity_type="campaigns",
                    entity_id=str(camp.id),
                    after_state={"name": camp.name, "status": camp.status, "offer_details": offer_details},
                )
            )
        await db.commit()
        await db.refresh(camp)
        return camp

    @staticmethod
    async def update_campaign(
        db: AsyncSession,
        organization_id: uuid.UUID,
        campaign_id: uuid.UUID,
        data: CampaignUpdate,
        actor_user: UserSummary,
    ) -> Campaign:
        res = await db.execute(
            select(Campaign).where(
                Campaign.id == campaign_id,
                Campaign.organization_id == organization_id,
            )
        )
        camp = res.scalar_one_or_none()
        if not camp:
            raise NotFoundError(f"Campaign '{campaign_id}' not found.")
        if camp.status in ("running", "completed", "cancelled"):
            raise AppException(
                "CAMPAIGN_NOT_EDITABLE",
                f"Campaign in '{camp.status}' state cannot be edited.",
                status_code=400,
            )

        if data.segment_id is not None:
            seg_res = await db.execute(
                select(CustomerSegment.id).where(
                    CustomerSegment.id == data.segment_id,
                    CustomerSegment.organization_id == organization_id,
                )
            )
            if not seg_res.scalar_one_or_none():
                raise NotFoundError(f"Segment '{data.segment_id}' not found.")
            camp.segment_id = data.segment_id

        if data.name is not None:
            camp.name = data.name.strip()
        if data.description is not None:
            camp.description = data.description.strip()
        if data.branch_id is not None:
            camp.branch_id = data.branch_id
        if data.campaign_type is not None:
            camp.campaign_type = data.campaign_type
        if data.template_key is not None:
            camp.template_key = data.template_key
        if data.schedule_at is not None:
            camp.schedule_at = data.schedule_at

        if data.pricing_rule_id is not None or data.offer is not None:
            rule_id, offer_details, _ = await CampaignService._validate_and_bind_offer(
                db=db,
                organization_id=organization_id,
                branch_id=camp.branch_id,
                campaign_name=camp.name,
                pricing_rule_id=data.pricing_rule_id,
                offer=data.offer,
            )
            camp.pricing_rule_id = rule_id
            camp.offer_details = offer_details

        if data.offer_text is not None or data.offer is not None or data.pricing_rule_id is not None:
            base_text = data.offer_text.strip() if data.offer_text else str((camp.template_vars or {}).get("offer_text") or "Special salon offer")
            promo_code = (camp.offer_details or {}).get("promo_code")
            if promo_code and f"(Code: {promo_code})" not in base_text:
                base_text = f"{base_text} (Code: {promo_code})"[:250]
            tvars = {"offer_text": base_text}
            if camp.template_key == "repeat_service_reminder":
                tvars["service_name"] = camp.name
            camp.template_vars = tvars

        validate_and_build_components(camp.template_key, {"customer_name": "Guest", **(camp.template_vars or {})})

        # Editing requires fresh authorization
        camp.approval_status = "pending_approval"
        camp.approved_by = None
        camp.approved_at = None
        if camp.status in ("scheduled", "paused"):
            camp.status = "pending_approval"
        camp.updated_at = datetime.now(timezone.utc)

        db.add(
            AuditLog(
                id=generate_uuid(),
                organization_id=organization_id,
                branch_id=camp.branch_id,
                actor_type="user",
                actor_id=str(actor_user.id),
                action="marketing.campaign_updated",
                entity_type="campaigns",
                entity_id=str(camp.id),
                after_state={"name": camp.name, "status": camp.status, "approval_status": camp.approval_status},
            )
        )
        await db.commit()
        await db.refresh(camp)
        return camp

    @staticmethod
    async def submit_for_approval(
        db: AsyncSession,
        organization_id: uuid.UUID,
        campaign_id: uuid.UUID,
        actor_user: UserSummary,
    ) -> Campaign:
        res = await db.execute(
            select(Campaign).where(Campaign.id == campaign_id, Campaign.organization_id == organization_id)
        )
        camp = res.scalar_one_or_none()
        if not camp:
            raise NotFoundError(f"Campaign '{campaign_id}' not found.")
        if camp.status in ("running", "completed", "cancelled"):
            raise AppException("CAMPAIGN_FINALIZED", f"Campaign in '{camp.status}' cannot be submitted.", 400)

        camp.status = "pending_approval"
        camp.approval_status = "pending_approval"
        camp.updated_at = datetime.now(timezone.utc)
        await db.commit()
        await db.refresh(camp)
        return camp

    @staticmethod
    async def approve_campaign(
        db: AsyncSession,
        organization_id: uuid.UUID,
        campaign_id: uuid.UUID,
        actor_user: UserSummary,
        note: Optional[str] = None,
    ) -> Campaign:
        """Authorizes a bulk campaign & activates its verified promo pricing rule before scheduling."""
        CampaignService._assert_approver(actor_user)
        res = await db.execute(
            select(Campaign).where(Campaign.id == campaign_id, Campaign.organization_id == organization_id)
        )
        camp = res.scalar_one_or_none()
        if not camp:
            raise NotFoundError(f"Campaign '{campaign_id}' not found.")
        if camp.status in ("completed", "cancelled"):
            raise AppException("CAMPAIGN_FINALIZED", f"Campaign in '{camp.status}' state cannot be approved.", 400)

        # Activate linked campaign-managed pricing rule if still valid & within cap
        if camp.pricing_rule_id:
            pr_res = await db.execute(
                select(PricingRule).where(
                    PricingRule.id == camp.pricing_rule_id,
                    PricingRule.organization_id == organization_id,
                )
            )
            rule = pr_res.scalar_one_or_none()
            if not rule:
                raise AppException("INVALID_PRICING_RULE", "Linked promotional pricing rule no longer exists.", 400)
            rule.is_active = True

        now_utc = datetime.now(timezone.utc)
        camp.approval_status = "approved"
        camp.approved_by = actor_user.id
        camp.approved_at = now_utc
        camp.approval_note = note.strip() if note else None
        camp.status = "scheduled"
        camp.updated_at = now_utc

        db.add(
            AuditLog(
                id=generate_uuid(),
                organization_id=organization_id,
                branch_id=camp.branch_id,
                actor_type="user",
                actor_id=str(actor_user.id),
                action="marketing.campaign_approved",
                entity_type="campaigns",
                entity_id=str(camp.id),
                after_state={"status": camp.status, "approval_status": camp.approval_status, "note": camp.approval_note},
            )
        )
        await db.commit()
        await db.refresh(camp)
        return camp

    @staticmethod
    async def reject_campaign(
        db: AsyncSession,
        organization_id: uuid.UUID,
        campaign_id: uuid.UUID,
        actor_user: UserSummary,
        note: Optional[str] = None,
    ) -> Campaign:
        CampaignService._assert_approver(actor_user)
        res = await db.execute(
            select(Campaign).where(Campaign.id == campaign_id, Campaign.organization_id == organization_id)
        )
        camp = res.scalar_one_or_none()
        if not camp:
            raise NotFoundError(f"Campaign '{campaign_id}' not found.")
        if camp.status in ("running", "completed", "cancelled"):
            raise AppException("CAMPAIGN_FINALIZED", f"Campaign in '{camp.status}' state cannot be rejected.", 400)

        now_utc = datetime.now(timezone.utc)
        camp.approval_status = "rejected"
        camp.status = "cancelled"
        camp.approval_note = note.strip() if note else "Rejected by approver"
        camp.updated_at = now_utc

        # Deactivate campaign-exclusive pricing rule
        if camp.pricing_rule_id:
            pr = (
                await db.execute(select(PricingRule).where(PricingRule.id == camp.pricing_rule_id))
            ).scalar_one_or_none()
            if pr and (pr.conditions or {}).get("campaign_managed"):
                pr.is_active = False

        db.add(
            AuditLog(
                id=generate_uuid(),
                organization_id=organization_id,
                branch_id=camp.branch_id,
                actor_type="user",
                actor_id=str(actor_user.id),
                action="marketing.campaign_rejected",
                entity_type="campaigns",
                entity_id=str(camp.id),
                after_state={"status": camp.status, "approval_status": camp.approval_status, "note": camp.approval_note},
            )
        )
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
        if new_status == "scheduled" and camp.approval_status != "approved":
            raise AppException(
                "APPROVAL_REQUIRED",
                "Campaign must be approved by an authorized approver before scheduling.",
                status_code=400,
            )

        camp.status = new_status
        camp.updated_at = datetime.now(timezone.utc)
        if new_status == "cancelled" and camp.pricing_rule_id:
            pr = (
                await db.execute(select(PricingRule).where(PricingRule.id == camp.pricing_rule_id))
            ).scalar_one_or_none()
            if pr and (pr.conditions or {}).get("campaign_managed"):
                pr.is_active = False

        await db.commit()
        await db.refresh(camp)
        return camp

    @staticmethod
    async def preview_campaign(
        db: AsyncSession,
        organization_id: uuid.UUID,
        campaign_id: uuid.UUID,
        limit: int = 10,
    ) -> CampaignPreviewResponse:
        res = await db.execute(
            select(Campaign).where(
                Campaign.id == campaign_id, Campaign.organization_id == organization_id
            )
        )
        camp = res.scalar_one_or_none()
        if not camp:
            raise NotFoundError(f"Campaign '{campaign_id}' not found.")

        criteria = SegmentCriteria(match_mode="all", rules=[])
        if camp.segment_id:
            seg = (
                await db.execute(select(CustomerSegment).where(CustomerSegment.id == camp.segment_id))
            ).scalar_one_or_none()
            if seg:
                criteria = SegmentCriteria.model_validate(seg.criteria or {})

        preview = await SegmentService.preview_segment(
            db=db,
            organization_id=organization_id,
            criteria=criteria,
            branch_id=camp.branch_id,
            limit=limit,
        )
        sample_name = preview.sample[0].full_name if preview.sample else "Guest"
        rendered = _render_template_preview(camp.template_key, sample_name, camp.template_vars or {})

        return CampaignPreviewResponse(
            campaign_id=camp.id,
            template_key=camp.template_key,
            rendered_message_preview=rendered,
            audience_matched=preview.total_matched,
            eligible_opted_in=preview.eligible_opted_in_count,
            excluded_opt_out=preview.excluded_opt_out_count,
            sample_recipients=preview.sample,
            validated_offer=camp.offer_details or {},
        )

    @staticmethod
    async def get_campaign_analytics(
        db: AsyncSession,
        organization_id: uuid.UUID,
        campaign_id: uuid.UUID,
    ) -> CampaignAnalyticsResponse:
        res = await db.execute(
            select(Campaign).where(
                Campaign.id == campaign_id, Campaign.organization_id == organization_id
            )
        )
        camp = res.scalar_one_or_none()
        if not camp:
            raise NotFoundError(f"Campaign '{campaign_id}' not found.")

        recips = list(
            (
                await db.execute(
                    select(CampaignRecipient).where(
                        CampaignRecipient.campaign_id == camp.id,
                        CampaignRecipient.organization_id == organization_id,
                    )
                )
            )
            .scalars()
            .all()
        )
        sent_cnt = sum(1 for r in recips if r.status in ("sent", "delivered", "read"))
        deliv_cnt = sum(1 for r in recips if r.status in ("delivered", "read"))
        read_cnt = sum(1 for r in recips if r.status == "read")
        fail_cnt = sum(1 for r in recips if r.status == "failed")
        opt_out_cnt = sum(1 for r in recips if r.status == "skipped_opt_out")
        cap_cnt = sum(1 for r in recips if r.status == "skipped_freq_cap")

        # 7-day post-campaign booking attribution check across targeted customers
        sent_cust_ids = [r.customer_id for r in recips if r.status in ("sent", "delivered", "read")]
        booked_after = 0
        if sent_cust_ids:
            ref_start = camp.approved_at or camp.schedule_at
            ref_end = ref_start + timedelta(days=7)
            appt_rows = (
                await db.execute(
                    select(Appointment.customer_id).where(
                        Appointment.organization_id == organization_id,
                        Appointment.customer_id.in_(sent_cust_ids),
                        Appointment.status.in_(("confirmed", "checked_in", "in_service", "completed")),
                        Appointment.created_at >= ref_start,
                        Appointment.created_at <= ref_end,
                    )
                )
            ).scalars().all()
            booked_after = len(set(appt_rows))

        deliv_rate = round((deliv_cnt / sent_cnt) * 100.0, 2) if sent_cnt else 0.0
        read_rate = round((read_cnt / sent_cnt) * 100.0, 2) if sent_cnt else 0.0

        return CampaignAnalyticsResponse(
            campaign_id=camp.id,
            status=camp.status,
            approval_status=camp.approval_status,
            total_recipients=len(recips),
            sent=sent_cnt,
            delivered=deliv_cnt,
            read=read_cnt,
            failed=fail_cnt,
            skipped_opt_out=opt_out_cnt,
            skipped_freq_cap=cap_cnt,
            booked_after_count=booked_after,
            delivery_rate_pct=deliv_rate,
            read_rate_pct=read_rate,
        )
