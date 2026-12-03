"""Settings Service: Hierarchical Business Settings Resolution & Management."""

import uuid
from typing import Any, Dict, Optional

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import app_cache, cached_fetch, is_cacheable_db
from app.core.errors import AppException
from app.models.audit import AuditLog
from app.models.settings import BusinessSetting
from app.schemas.auth import UserSummary

DEFAULT_SYSTEM_SETTINGS: Dict[str, Any] = {
    "booking.slot_interval_min": 15,
    "booking.min_notice_minutes": 60,
    "booking.max_advance_days": 30,
    "booking.allow_stylist_selection": True,
    "payment.advance_default_type": "percent",
    "payment.advance_default_value": 20,
    "payment.allow_counter_cash": True,
    "cancellation.refund_window_hours": 4,
    "cancellation.fee_percent": 0,
    "notifications.reminder_offsets_hours": [24, 2],
    "notifications.enable_booking_notifications": True,
    "notifications.max_marketing_per_week": 2,
    "marketing.max_discount_percent": 40,
    "marketing.max_discount_fixed": 2500,
    "loyalty.enabled": True,
    "loyalty.spend_unit_amount": 100,
    "loyalty.points_per_unit": 10,
    "loyalty.point_value_inr": 1,
    "loyalty.min_redeem_points": 50,
    "loyalty.max_redeem_percent_of_bill": 25,
    "loyalty.points_expiry_days": 365,
    "referral.enabled": True,
    "referral.referrer_reward_amount": 200,
    "referral.referee_reward_amount": 100,
    "referral.reward_expiry_days": 90,
    "inventory.allow_negative_stock": False,
    "inventory.auto_consume_on_completion": True,
    "commissions.enabled": True,
    "commissions.require_payment_settled": True,
    "commissions.applies_after_discount_default": True,
    "commissions.exclude_wallet_portion_default": False,
    "notifications.staff_escalation_phones": [],
    "notifications.quiet_hours_start": "21:00",
    "notifications.quiet_hours_end": "09:00",
    "whatsapp.business_hours_message": "Hello! We are currently closed. Our team will get back to you during business hours.",
}


class SettingsService:
    """Manages hierarchical business policies and operational configuration."""

    @staticmethod
    async def get_effective_settings(
        db: AsyncSession,
        organization_id: uuid.UUID,
        branch_id: Optional[uuid.UUID] = None,
    ) -> Dict[str, Any]:
        """
        Resolves effective business configuration (TTL cached, 1-query fetch for real DB).
        Hierarchy: Branch override -> Organization default -> System default fallback.
        """
        cache_key = f"settings:effective:{organization_id}:{branch_id or 'org'}"

        async def _load() -> Dict[str, Any]:
            effective: Dict[str, Any] = dict(DEFAULT_SYSTEM_SETTINGS)
            if is_cacheable_db(db) and branch_id:
                stmt = (
                    select(BusinessSetting)
                    .where(
                        BusinessSetting.organization_id == organization_id,
                        or_(
                            BusinessSetting.branch_id.is_(None),
                            BusinessSetting.branch_id == branch_id,
                        ),
                    )
                    .order_by(BusinessSetting.branch_id.asc().nulls_first())
                )
                for s in (await db.execute(stmt)).scalars().all():
                    val = s.value.get("value") if isinstance(s.value, dict) and "value" in s.value else s.value
                    effective[s.key] = val
                return effective

            # 1. Fetch Organization Defaults (branch_id is None)
            org_stmt = select(BusinessSetting).where(
                BusinessSetting.organization_id == organization_id,
                BusinessSetting.branch_id.is_(None),
            )
            org_res = await db.execute(org_stmt)
            for s in org_res.scalars().all():
                val = s.value.get("value") if isinstance(s.value, dict) and "value" in s.value else s.value
                effective[s.key] = val

            # 2. Fetch Branch Overrides if branch_id is supplied
            if branch_id:
                branch_stmt = select(BusinessSetting).where(
                    BusinessSetting.organization_id == organization_id,
                    BusinessSetting.branch_id == branch_id,
                )
                branch_res = await db.execute(branch_stmt)
                for s in branch_res.scalars().all():
                    val = s.value.get("value") if isinstance(s.value, dict) and "value" in s.value else s.value
                    effective[s.key] = val

            return effective

        return await cached_fetch(db, cache_key, 60.0, _load)

    @staticmethod
    async def update_settings(
        db: AsyncSession,
        organization_id: uuid.UUID,
        branch_id: Optional[uuid.UUID],
        settings_dict: Dict[str, Any],
        actor_user: UserSummary,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Upserts settings for an organization or a specific branch."""
        before_state: Dict[str, Any] = {}
        after_state: Dict[str, Any] = {}

        for key, value in settings_dict.items():
            # Validate key exists in system or allow custom namespaced keys
            stmt = select(BusinessSetting).where(
                BusinessSetting.organization_id == organization_id,
                BusinessSetting.branch_id == branch_id if branch_id else BusinessSetting.branch_id.is_(None),
                BusinessSetting.key == key,
            )
            existing = (await db.execute(stmt)).scalar_one_or_none()
            wrapped_val = {"value": value}

            if existing:
                before_state[key] = existing.value.get("value") if isinstance(existing.value, dict) else existing.value
                existing.value = wrapped_val
                existing.updated_by_user_id = actor_user.id
            else:
                before_state[key] = None
                new_setting = BusinessSetting(
                    organization_id=organization_id,
                    branch_id=branch_id,
                    key=key,
                    value=wrapped_val,
                    updated_by_user_id=actor_user.id,
                )
                db.add(new_setting)

            after_state[key] = value

        # Record audit log
        audit = AuditLog(
            organization_id=organization_id,
            branch_id=branch_id,
            actor_type="user",
            actor_id=str(actor_user.id),
            action="settings.updated",
            entity_type="business_settings",
            entity_id=str(branch_id) if branch_id else str(organization_id),
            before_state=before_state,
            after_state=after_state,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.add(audit)

        await db.commit()
        app_cache.invalidate_prefix(f"settings:effective:{organization_id}")
        return await SettingsService.get_effective_settings(db, organization_id, branch_id)
