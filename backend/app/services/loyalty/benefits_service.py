"""Benefits Service: Memberships, Prepaid Packages & Referral Rewards (Step 24)."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import logging
from typing import List, Optional
import uuid

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import AppException, NotFoundError
from app.db.base import generate_uuid
from app.models.appointment import Appointment
from app.models.audit import AuditLog
from app.models.customer import Customer
from app.models.loyalty import (
    CustomerMembership,
    CustomerPackage,
    MembershipPlan,
    PackagePlan,
    PackageTransaction,
    Referral,
)
from app.schemas.auth import UserSummary
from app.schemas.customer import normalize_phone_e164
from app.schemas.loyalty import (
    CustomerMembershipResponse,
    CustomerPackageResponse,
    CustomerReferralSummaryResponse,
    MembershipPlanCreate,
    MembershipPlanUpdate,
    MembershipEnrollRequest,
    PackageConsumeRequest,
    PackagePlanCreate,
    PackagePlanUpdate,
    PackagePurchaseRequest,
    PackageReverseRequest,
    PackageTransactionResponse,
    ReferralRegisterRequest,
    ReferralResponse,
    ReferralValidateRequest,
    ReferralValidateResponse,
)
from app.services.loyalty.loyalty_service import LoyaltyService
from app.services.wallet_service import WalletService

logger = logging.getLogger(__name__)


def _to_membership_resp(m: CustomerMembership) -> CustomerMembershipResponse:
    return CustomerMembershipResponse(
        id=m.id,
        organization_id=m.organization_id,
        branch_id=m.branch_id,
        customer_id=m.customer_id,
        plan_id=m.plan_id,
        plan_name=m.plan.name if getattr(m, "plan", None) else None,
        status=m.status,
        starts_at=m.starts_at,
        ends_at=m.ends_at,
        discount_percent=m.discount_percent,
        service_ids=m.service_ids or [],
        payment_reference=m.payment_reference,
        cancelled_at=m.cancelled_at,
        cancel_reason=m.cancel_reason,
        created_at=m.created_at,
    )


def _to_package_resp(p: CustomerPackage) -> CustomerPackageResponse:
    txs = getattr(p, "transactions", None) or []
    return CustomerPackageResponse(
        id=p.id,
        organization_id=p.organization_id,
        branch_id=p.branch_id,
        customer_id=p.customer_id,
        plan_id=p.plan_id,
        plan_name=p.plan.name if getattr(p, "plan", None) else None,
        status=p.status,
        sessions_total=p.sessions_total,
        sessions_remaining=p.sessions_remaining,
        service_ids=(p.plan.service_ids if getattr(p, "plan", None) else []) or [],
        purchased_at=p.purchased_at,
        expires_at=p.expires_at,
        payment_reference=p.payment_reference,
        transactions=[PackageTransactionResponse.model_validate(t) for t in txs],
        created_at=p.created_at,
    )


class BenefitsService:
    """Manages Membership Plans, Prepaid Packages, and Customer Referral Rewards."""

    # =========================================================================
    # MEMBERSHIPS
    # =========================================================================

    @staticmethod
    async def list_membership_plans(
        db: AsyncSession, organization_id: uuid.UUID, include_inactive: bool = False
    ) -> List[MembershipPlan]:
        stmt = select(MembershipPlan).where(MembershipPlan.organization_id == organization_id)
        if not include_inactive:
            stmt = stmt.where(MembershipPlan.is_active.is_(True))
        stmt = stmt.order_by(MembershipPlan.created_at.desc())
        return list((await db.execute(stmt)).scalars().all())

    @staticmethod
    async def create_membership_plan(
        db: AsyncSession, organization_id: uuid.UUID, data: MembershipPlanCreate, actor_user: UserSummary
    ) -> MembershipPlan:
        now_utc = datetime.now(timezone.utc)
        plan = MembershipPlan(
            id=generate_uuid(),
            organization_id=organization_id,
            branch_id=data.branch_id,
            name=data.name.strip(),
            description=data.description.strip() if data.description else None,
            duration_days=data.duration_days,
            price=data.price,
            discount_percent=data.discount_percent,
            service_ids=[str(s) for s in data.service_ids],
            is_active=data.is_active,
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(plan)
        db.add(
            AuditLog(
                id=generate_uuid(),
                organization_id=organization_id,
                branch_id=data.branch_id,
                actor_type="user",
                actor_id=str(actor_user.id),
                action="membership_plan.created",
                entity_type="membership_plans",
                entity_id=str(plan.id),
                after_state={"name": plan.name, "discount_percent": str(plan.discount_percent)},
            )
        )
        await db.commit()
        await db.refresh(plan)
        return plan

    @staticmethod
    async def update_membership_plan(
        db: AsyncSession,
        organization_id: uuid.UUID,
        plan_id: uuid.UUID,
        data: MembershipPlanUpdate,
        actor_user: UserSummary,
    ) -> MembershipPlan:
        plan = (
            await db.execute(
                select(MembershipPlan).where(
                    MembershipPlan.id == plan_id,
                    MembershipPlan.organization_id == organization_id,
                )
            )
        ).scalar_one_or_none()
        if not plan:
            raise NotFoundError(f"Membership plan '{plan_id}' not found.")

        if data.name is not None:
            plan.name = data.name.strip()
        if data.description is not None:
            plan.description = data.description.strip()
        if data.duration_days is not None:
            plan.duration_days = data.duration_days
        if data.price is not None:
            plan.price = data.price
        if data.discount_percent is not None:
            plan.discount_percent = data.discount_percent
        if data.service_ids is not None:
            plan.service_ids = [str(s) for s in data.service_ids]
        if data.is_active is not None:
            plan.is_active = data.is_active
        plan.updated_at = datetime.now(timezone.utc)
        await db.commit()
        await db.refresh(plan)
        return plan

    @staticmethod
    async def enroll_customer_membership(
        db: AsyncSession,
        organization_id: uuid.UUID,
        customer_id: uuid.UUID,
        req: MembershipEnrollRequest,
        actor_user: UserSummary,
    ) -> CustomerMembershipResponse:
        if req.idempotency_key:
            existing = (
                await db.execute(
                    select(CustomerMembership)
                    .options(selectinload(CustomerMembership.plan))
                    .where(
                        CustomerMembership.organization_id == organization_id,
                        CustomerMembership.idempotency_key == req.idempotency_key,
                    )
                )
            ).scalar_one_or_none()
            if existing:
                return _to_membership_resp(existing)

        cust = (
            await db.execute(
                select(Customer).where(
                    Customer.id == customer_id,
                    Customer.organization_id == organization_id,
                    Customer.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if not cust:
            raise NotFoundError(f"Customer '{customer_id}' not found.")

        plan = (
            await db.execute(
                select(MembershipPlan).where(
                    MembershipPlan.id == req.plan_id,
                    MembershipPlan.organization_id == organization_id,
                    MembershipPlan.is_active.is_(True),
                )
            )
        ).scalar_one_or_none()
        if not plan:
            raise NotFoundError(f"Active membership plan '{req.plan_id}' not found.")

        if req.branch_id and plan.branch_id and plan.branch_id != req.branch_id:
            raise AppException("BRANCH_SCOPE_MISMATCH", "Membership plan belongs to a different branch.", 400)

        now_utc = datetime.now(timezone.utc)
        # Prevent duplicate active overlapping membership for same plan
        active_existing = (
            await db.execute(
                select(CustomerMembership).where(
                    CustomerMembership.organization_id == organization_id,
                    CustomerMembership.customer_id == customer_id,
                    CustomerMembership.plan_id == plan.id,
                    CustomerMembership.status == "active",
                    CustomerMembership.ends_at > now_utc,
                )
            )
        ).scalar_one_or_none()
        if active_existing:
            raise AppException(
                "ACTIVE_MEMBERSHIP_EXISTS",
                f"Customer already holds an active '{plan.name}' membership until {active_existing.ends_at.date()}.",
                status_code=400,
            )

        starts_at = req.starts_at or now_utc
        ends_at = starts_at + timedelta(days=plan.duration_days)
        mem = CustomerMembership(
            id=generate_uuid(),
            organization_id=organization_id,
            branch_id=req.branch_id or plan.branch_id,
            customer_id=customer_id,
            plan_id=plan.id,
            status="active",
            starts_at=starts_at,
            ends_at=ends_at,
            discount_percent=plan.discount_percent,
            service_ids=list(plan.service_ids or []),
            payment_reference=req.payment_reference,
            idempotency_key=req.idempotency_key,
            plan=plan,
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(mem)
        db.add(
            AuditLog(
                id=generate_uuid(),
                organization_id=organization_id,
                branch_id=mem.branch_id,
                actor_type="user",
                actor_id=str(actor_user.id),
                action="membership.enrolled",
                entity_type="memberships",
                entity_id=str(mem.id),
                after_state={"customer_id": str(customer_id), "plan": plan.name, "ends_at": ends_at.isoformat()},
            )
        )
        await db.commit()
        return _to_membership_resp(mem)

    @staticmethod
    async def list_customer_memberships(
        db: AsyncSession,
        organization_id: uuid.UUID,
        customer_id: uuid.UUID,
        as_of: Optional[datetime] = None,
    ) -> List[CustomerMembershipResponse]:
        now_utc = as_of or datetime.now(timezone.utc)
        rows = list(
            (
                await db.execute(
                    select(CustomerMembership)
                    .options(selectinload(CustomerMembership.plan))
                    .where(
                        CustomerMembership.organization_id == organization_id,
                        CustomerMembership.customer_id == customer_id,
                    )
                    .order_by(desc(CustomerMembership.created_at))
                )
            )
            .scalars()
            .all()
        )
        dirty = False
        for m in rows:
            if m.status == "active" and m.ends_at <= now_utc:
                m.status = "expired"
                m.updated_at = now_utc
                dirty = True
        if dirty:
            await db.flush()
        return [_to_membership_resp(m) for m in rows]

    @staticmethod
    async def cancel_customer_membership(
        db: AsyncSession,
        organization_id: uuid.UUID,
        customer_id: uuid.UUID,
        membership_id: uuid.UUID,
        reason: Optional[str],
        actor_user: UserSummary,
    ) -> CustomerMembershipResponse:
        mem = (
            await db.execute(
                select(CustomerMembership)
                .options(selectinload(CustomerMembership.plan))
                .where(
                    CustomerMembership.id == membership_id,
                    CustomerMembership.organization_id == organization_id,
                    CustomerMembership.customer_id == customer_id,
                )
            )
        ).scalar_one_or_none()
        if not mem:
            raise NotFoundError(f"Membership '{membership_id}' not found.")
        if mem.status != "active":
            raise AppException("MEMBERSHIP_NOT_ACTIVE", f"Membership is already '{mem.status}'.", 400)

        now_utc = datetime.now(timezone.utc)
        mem.status = "cancelled"
        mem.cancelled_at = now_utc
        mem.cancel_reason = reason or "Cancelled by staff"
        mem.updated_at = now_utc
        await db.commit()
        return _to_membership_resp(mem)

    # =========================================================================
    # PREPAID PACKAGES
    # =========================================================================

    @staticmethod
    async def list_package_plans(
        db: AsyncSession, organization_id: uuid.UUID, include_inactive: bool = False
    ) -> List[PackagePlan]:
        stmt = select(PackagePlan).where(PackagePlan.organization_id == organization_id)
        if not include_inactive:
            stmt = stmt.where(PackagePlan.is_active.is_(True))
        stmt = stmt.order_by(PackagePlan.created_at.desc())
        return list((await db.execute(stmt)).scalars().all())

    @staticmethod
    async def create_package_plan(
        db: AsyncSession, organization_id: uuid.UUID, data: PackagePlanCreate, actor_user: UserSummary
    ) -> PackagePlan:
        now_utc = datetime.now(timezone.utc)
        plan = PackagePlan(
            id=generate_uuid(),
            organization_id=organization_id,
            branch_id=data.branch_id,
            name=data.name.strip(),
            description=data.description.strip() if data.description else None,
            price=data.price,
            total_sessions=data.total_sessions,
            validity_days=data.validity_days,
            service_ids=[str(s) for s in data.service_ids],
            is_active=data.is_active,
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(plan)
        db.add(
            AuditLog(
                id=generate_uuid(),
                organization_id=organization_id,
                branch_id=data.branch_id,
                actor_type="user",
                actor_id=str(actor_user.id),
                action="package_plan.created",
                entity_type="package_plans",
                entity_id=str(plan.id),
                after_state={"name": plan.name, "sessions": plan.total_sessions},
            )
        )
        await db.commit()
        await db.refresh(plan)
        return plan

    @staticmethod
    async def update_package_plan(
        db: AsyncSession,
        organization_id: uuid.UUID,
        plan_id: uuid.UUID,
        data: PackagePlanUpdate,
        actor_user: UserSummary,
    ) -> PackagePlan:
        plan = (
            await db.execute(
                select(PackagePlan).where(
                    PackagePlan.id == plan_id,
                    PackagePlan.organization_id == organization_id,
                )
            )
        ).scalar_one_or_none()
        if not plan:
            raise NotFoundError(f"Package plan '{plan_id}' not found.")

        if data.name is not None:
            plan.name = data.name.strip()
        if data.description is not None:
            plan.description = data.description.strip()
        if data.price is not None:
            plan.price = data.price
        if data.total_sessions is not None:
            plan.total_sessions = data.total_sessions
        if data.validity_days is not None:
            plan.validity_days = data.validity_days
        if data.service_ids is not None:
            plan.service_ids = [str(s) for s in data.service_ids]
        if data.is_active is not None:
            plan.is_active = data.is_active
        plan.updated_at = datetime.now(timezone.utc)
        await db.commit()
        await db.refresh(plan)
        return plan

    @staticmethod
    async def sell_customer_package(
        db: AsyncSession,
        organization_id: uuid.UUID,
        customer_id: uuid.UUID,
        req: PackagePurchaseRequest,
        actor_user: UserSummary,
    ) -> CustomerPackageResponse:
        if req.idempotency_key:
            existing = (
                await db.execute(
                    select(CustomerPackage)
                    .options(selectinload(CustomerPackage.plan), selectinload(CustomerPackage.transactions))
                    .where(
                        CustomerPackage.organization_id == organization_id,
                        CustomerPackage.idempotency_key == req.idempotency_key,
                    )
                )
            ).scalar_one_or_none()
            if existing:
                return _to_package_resp(existing)

        cust = (
            await db.execute(
                select(Customer).where(
                    Customer.id == customer_id,
                    Customer.organization_id == organization_id,
                    Customer.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if not cust:
            raise NotFoundError(f"Customer '{customer_id}' not found.")

        plan = (
            await db.execute(
                select(PackagePlan).where(
                    PackagePlan.id == req.plan_id,
                    PackagePlan.organization_id == organization_id,
                    PackagePlan.is_active.is_(True),
                )
            )
        ).scalar_one_or_none()
        if not plan:
            raise NotFoundError(f"Active package plan '{req.plan_id}' not found.")
        if req.branch_id and plan.branch_id and plan.branch_id != req.branch_id:
            raise AppException("BRANCH_SCOPE_MISMATCH", "Package plan belongs to a different branch.", 400)

        now_utc = datetime.now(timezone.utc)
        pkg = CustomerPackage(
            id=generate_uuid(),
            organization_id=organization_id,
            branch_id=req.branch_id or plan.branch_id,
            customer_id=customer_id,
            plan_id=plan.id,
            status="active",
            sessions_total=plan.total_sessions,
            sessions_remaining=plan.total_sessions,
            purchased_at=now_utc,
            expires_at=now_utc + timedelta(days=plan.validity_days),
            payment_reference=req.payment_reference,
            idempotency_key=req.idempotency_key,
            plan=plan,
            created_at=now_utc,
            updated_at=now_utc,
        )
        tx = PackageTransaction(
            id=generate_uuid(),
            customer_package_id=pkg.id,
            organization_id=organization_id,
            customer_id=customer_id,
            branch_id=pkg.branch_id,
            tx_type="purchase",
            sessions_delta=plan.total_sessions,
            actor_type="user",
            actor_id=actor_user.id,
            reason=f"Purchased prepaid package: {plan.name}",
            idempotency_key=f"purchase:{pkg.id}",
            created_at=now_utc,
            updated_at=now_utc,
        )
        pkg.transactions = [tx]
        db.add(pkg)
        db.add(tx)
        db.add(
            AuditLog(
                id=generate_uuid(),
                organization_id=organization_id,
                branch_id=pkg.branch_id,
                actor_type="user",
                actor_id=str(actor_user.id),
                action="package.sold",
                entity_type="customer_packages",
                entity_id=str(pkg.id),
                after_state={"plan": plan.name, "sessions": plan.total_sessions, "customer_id": str(customer_id)},
            )
        )
        await db.commit()
        return _to_package_resp(pkg)

    @staticmethod
    async def list_customer_packages(
        db: AsyncSession,
        organization_id: uuid.UUID,
        customer_id: uuid.UUID,
        as_of: Optional[datetime] = None,
    ) -> List[CustomerPackageResponse]:
        now_utc = as_of or datetime.now(timezone.utc)
        rows = list(
            (
                await db.execute(
                    select(CustomerPackage)
                    .options(selectinload(CustomerPackage.plan), selectinload(CustomerPackage.transactions))
                    .where(
                        CustomerPackage.organization_id == organization_id,
                        CustomerPackage.customer_id == customer_id,
                    )
                    .order_by(desc(CustomerPackage.purchased_at))
                )
            )
            .scalars()
            .all()
        )
        dirty = False
        for p in rows:
            if p.status == "active" and p.expires_at <= now_utc:
                p.status = "expired"
                p.updated_at = now_utc
                dirty = True
        if dirty:
            await db.flush()
        return [_to_package_resp(p) for p in rows]

    @staticmethod
    async def consume_package_session(
        db: AsyncSession,
        organization_id: uuid.UUID,
        customer_id: uuid.UUID,
        package_id: uuid.UUID,
        req: PackageConsumeRequest,
        actor_user: UserSummary,
        as_of: Optional[datetime] = None,
    ) -> CustomerPackageResponse:
        now_utc = as_of or datetime.now(timezone.utc)
        pkg = (
            await db.execute(
                select(CustomerPackage)
                .options(selectinload(CustomerPackage.plan), selectinload(CustomerPackage.transactions))
                .where(
                    CustomerPackage.id == package_id,
                    CustomerPackage.organization_id == organization_id,
                    CustomerPackage.customer_id == customer_id,
                )
                .with_for_update()
            )
        ).scalar_one_or_none()
        if not pkg:
            raise NotFoundError(f"Customer package '{package_id}' not found.")

        idem_key = req.idempotency_key or (
            f"consume:{req.appointment_id}:{req.service_id or 'any'}" if req.appointment_id else None
        )
        if idem_key:
            existing_tx = (
                await db.execute(
                    select(PackageTransaction).where(
                        PackageTransaction.customer_package_id == pkg.id,
                        PackageTransaction.idempotency_key == idem_key,
                    )
                )
            ).scalar_one_or_none()
            if existing_tx:
                return _to_package_resp(pkg)

        if pkg.status == "active" and pkg.expires_at <= now_utc:
            pkg.status = "expired"
            pkg.updated_at = now_utc
            await db.commit()
            raise AppException("PACKAGE_EXPIRED", "Prepaid package has expired.", status_code=400)
        if pkg.status != "active":
            raise AppException("PACKAGE_INELIGIBLE", f"Package in '{pkg.status}' status cannot be consumed.", 400)
        if pkg.sessions_remaining < req.sessions:
            raise AppException(
                "INSUFFICIENT_PACKAGE_SESSIONS",
                f"Only {pkg.sessions_remaining} session(s) remaining; requested {req.sessions}.",
                status_code=400,
            )

        allowed_services = {str(s) for s in (pkg.plan.service_ids if pkg.plan else []) if s}
        if allowed_services:
            if not req.service_id or str(req.service_id) not in allowed_services:
                raise AppException(
                    "SERVICE_NOT_COVERED_BY_PACKAGE",
                    "Selected service is not eligible under this prepaid package.",
                    status_code=400,
                )

        if req.appointment_id:
            appt = (
                await db.execute(
                    select(Appointment).where(
                        Appointment.id == req.appointment_id,
                        Appointment.organization_id == organization_id,
                    )
                )
            ).scalar_one_or_none()
            if not appt or appt.customer_id != customer_id:
                raise AppException("APPOINTMENT_MISMATCH", "Appointment does not match customer.", 400)

        pkg.sessions_remaining -= req.sessions
        if pkg.sessions_remaining == 0:
            pkg.status = "exhausted"
        pkg.updated_at = now_utc

        tx = PackageTransaction(
            id=generate_uuid(),
            customer_package_id=pkg.id,
            organization_id=organization_id,
            customer_id=customer_id,
            branch_id=req.branch_id or pkg.branch_id,
            tx_type="consume",
            sessions_delta=-req.sessions,
            appointment_id=req.appointment_id,
            service_id=req.service_id,
            actor_type="user",
            actor_id=actor_user.id,
            reason=req.reason or "Prepaid package session consumed",
            idempotency_key=idem_key,
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(tx)
        pkg.transactions = [tx, *(pkg.transactions or [])]
        db.add(
            AuditLog(
                id=generate_uuid(),
                organization_id=organization_id,
                branch_id=tx.branch_id,
                actor_type="user",
                actor_id=str(actor_user.id),
                action="package.session_consumed",
                entity_type="customer_packages",
                entity_id=str(pkg.id),
                after_state={"sessions_delta": -req.sessions, "sessions_remaining": pkg.sessions_remaining},
            )
        )
        await db.commit()
        return _to_package_resp(pkg)

    @staticmethod
    async def reverse_package_session(
        db: AsyncSession,
        organization_id: uuid.UUID,
        customer_id: uuid.UUID,
        package_id: uuid.UUID,
        tx_id: uuid.UUID,
        req: PackageReverseRequest,
        actor_user: UserSummary,
    ) -> CustomerPackageResponse:
        now_utc = datetime.now(timezone.utc)
        pkg = (
            await db.execute(
                select(CustomerPackage)
                .options(selectinload(CustomerPackage.plan), selectinload(CustomerPackage.transactions))
                .where(
                    CustomerPackage.id == package_id,
                    CustomerPackage.organization_id == organization_id,
                    CustomerPackage.customer_id == customer_id,
                )
                .with_for_update()
            )
        ).scalar_one_or_none()
        if not pkg:
            raise NotFoundError(f"Customer package '{package_id}' not found.")

        orig_tx = (
            await db.execute(
                select(PackageTransaction).where(
                    PackageTransaction.id == tx_id,
                    PackageTransaction.customer_package_id == pkg.id,
                    PackageTransaction.tx_type == "consume",
                )
            )
        ).scalar_one_or_none()
        if not orig_tx:
            raise NotFoundError(f"Consumable package transaction '{tx_id}' not found.")

        idem_key = req.idempotency_key or f"reverse:{orig_tx.id}"
        existing_rev = (
            await db.execute(
                select(PackageTransaction).where(
                    PackageTransaction.customer_package_id == pkg.id,
                    PackageTransaction.idempotency_key == idem_key,
                )
            )
        ).scalar_one_or_none()
        if existing_rev:
            return _to_package_resp(pkg)

        restore_sessions = abs(orig_tx.sessions_delta)
        pkg.sessions_remaining = min(pkg.sessions_total, pkg.sessions_remaining + restore_sessions)
        if pkg.status == "exhausted" and pkg.expires_at > now_utc and pkg.sessions_remaining > 0:
            pkg.status = "active"
        pkg.updated_at = now_utc

        rev_tx = PackageTransaction(
            id=generate_uuid(),
            customer_package_id=pkg.id,
            organization_id=organization_id,
            customer_id=customer_id,
            branch_id=pkg.branch_id,
            tx_type="reverse",
            sessions_delta=restore_sessions,
            appointment_id=orig_tx.appointment_id,
            service_id=orig_tx.service_id,
            actor_type="user",
            actor_id=actor_user.id,
            reason=req.reason.strip(),
            idempotency_key=idem_key,
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(rev_tx)
        pkg.transactions = [rev_tx, *(pkg.transactions or [])]
        await db.commit()
        return _to_package_resp(pkg)

    # =========================================================================
    # REFERRALS
    # =========================================================================

    @staticmethod
    async def get_customer_referral_summary(
        db: AsyncSession, organization_id: uuid.UUID, customer_id: uuid.UUID
    ) -> CustomerReferralSummaryResponse:
        cust = (
            await db.execute(
                select(Customer).where(
                    Customer.id == customer_id,
                    Customer.organization_id == organization_id,
                    Customer.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if not cust:
            raise NotFoundError(f"Customer '{customer_id}' not found.")

        if not cust.referral_code:
            cust.referral_code = f"SLN{str(cust.id).replace('-', '')[:6].upper()}"
            await db.commit()

        refs = list(
            (
                await db.execute(
                    select(Referral)
                    .where(
                        Referral.organization_id == organization_id,
                        Referral.referrer_customer_id == customer_id,
                    )
                    .order_by(desc(Referral.created_at))
                )
            )
            .scalars()
            .all()
        )
        ref_ids = [r.referred_customer_id for r in refs]
        cust_names = {}
        if ref_ids:
            for c_row in (
                await db.execute(select(Customer).where(Customer.id.in_(ref_ids)))
            ).scalars().all():
                cust_names[c_row.id] = c_row.full_name

        resp_list = [
            ReferralResponse(
                id=r.id,
                organization_id=r.organization_id,
                branch_id=r.branch_id,
                referrer_customer_id=r.referrer_customer_id,
                referred_customer_id=r.referred_customer_id,
                referrer_name=cust.full_name,
                referred_name=cust_names.get(r.referred_customer_id),
                referral_code=r.referral_code,
                source=r.source,
                status=r.status,
                qualifying_appointment_id=r.qualifying_appointment_id,
                qualified_at=r.qualified_at,
                rewarded_at=r.rewarded_at,
                reward_amount=r.reward_amount,
                referee_reward_amount=r.referee_reward_amount,
                reward_wallet_txn_id=r.reward_wallet_txn_id,
                referee_wallet_txn_id=r.referee_wallet_txn_id,
                rejection_reason=r.rejection_reason,
                created_at=r.created_at,
            )
            for r in refs
        ]
        earned = sum((r.reward_amount for r in refs if r.status == "rewarded"), Decimal("0.00"))
        return CustomerReferralSummaryResponse(
            customer_id=customer_id,
            referral_code=cust.referral_code,
            total_referrals=len(refs),
            pending_count=sum(1 for r in refs if r.status in ("pending", "qualified")),
            rewarded_count=sum(1 for r in refs if r.status == "rewarded"),
            total_wallet_rewards_earned=earned,
            referrals=resp_list,
        )

    @staticmethod
    async def validate_referral_code(
        db: AsyncSession, organization_id: uuid.UUID, req: ReferralValidateRequest
    ) -> ReferralValidateResponse:
        code_clean = req.code.strip().upper()
        rules = await LoyaltyService.get_settings(db=db, organization_id=organization_id, branch_id=req.branch_id)
        if not rules.referral_enabled:
            return ReferralValidateResponse(
                valid=False, code=code_clean, message="Referral program is currently disabled."
            )

        referrer = (
            await db.execute(
                select(Customer).where(
                    Customer.organization_id == organization_id,
                    Customer.referral_code == code_clean,
                    Customer.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if not referrer:
            return ReferralValidateResponse(valid=False, code=code_clean, message="Referral code not found.")

        # Anti-fraud check 1: Self-referral by customer_id or phone
        norm_phone = None
        if req.referee_phone:
            try:
                norm_phone = normalize_phone_e164(req.referee_phone)
            except Exception:
                norm_phone = req.referee_phone.strip()

        if (req.referee_customer_id and req.referee_customer_id == referrer.id) or (
            norm_phone and referrer.phone_e164 == norm_phone
        ):
            raise AppException("SELF_REFERRAL_NOT_ALLOWED", "Customers cannot use their own referral code.", 400)

        # Anti-fraud check 2: Already referred (unique per referee)
        referee_id = req.referee_customer_id
        if not referee_id and norm_phone:
            existing_cust = (
                await db.execute(
                    select(Customer).where(
                        Customer.organization_id == organization_id,
                        Customer.phone_e164 == norm_phone,
                        Customer.deleted_at.is_(None),
                    )
                )
            ).scalar_one_or_none()
            if existing_cust:
                referee_id = existing_cust.id

        if referee_id:
            prior = (
                await db.execute(
                    select(Referral).where(
                        Referral.organization_id == organization_id,
                        Referral.referred_customer_id == referee_id,
                    )
                )
            ).scalar_one_or_none()
            if prior:
                raise AppException(
                    "DUPLICATE_REFERRAL",
                    "This customer has already been attributed to a referral.",
                    status_code=400,
                )

        first_name = (referrer.full_name or "Friend").split(" ")[0]
        return ReferralValidateResponse(
            valid=True,
            code=code_clean,
            referrer_customer_id=referrer.id,
            referrer_first_name=first_name,
            referrer_reward_amount=rules.referrer_reward_amount,
            referee_reward_amount=rules.referee_reward_amount,
            message=f"Valid referral from {first_name}. ₹{rules.referee_reward_amount} wallet reward after first completed visit!",
        )

    @staticmethod
    async def register_referral(
        db: AsyncSession,
        organization_id: uuid.UUID,
        req: ReferralRegisterRequest,
        actor_user: Optional[UserSummary] = None,
    ) -> Referral:
        val = await BenefitsService.validate_referral_code(
            db=db,
            organization_id=organization_id,
            req=ReferralValidateRequest(
                branch_id=req.branch_id,
                code=req.code,
                referee_customer_id=req.referred_customer_id,
            ),
        )
        if not val.valid or not val.referrer_customer_id:
            raise AppException("INVALID_REFERRAL_CODE", val.message, status_code=400)

        referee = (
            await db.execute(
                select(Customer).where(
                    Customer.id == req.referred_customer_id,
                    Customer.organization_id == organization_id,
                    Customer.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if not referee:
            raise NotFoundError(f"Referred customer '{req.referred_customer_id}' not found.")

        now_utc = datetime.now(timezone.utc)
        referral = Referral(
            id=generate_uuid(),
            organization_id=organization_id,
            branch_id=req.branch_id,
            referrer_customer_id=val.referrer_customer_id,
            referred_customer_id=req.referred_customer_id,
            referral_code=val.code,
            source=req.source,
            status="pending",
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(referral)
        if referee.source in ("walk_in", "web"):
            referee.source = "referral"
        if actor_user:
            db.add(
                AuditLog(
                    id=generate_uuid(),
                    organization_id=organization_id,
                    branch_id=req.branch_id,
                    actor_type="user",
                    actor_id=str(actor_user.id),
                    action="referral.registered",
                    entity_type="referrals",
                    entity_id=str(referral.id),
                    after_state={"code": val.code, "referred_customer_id": str(req.referred_customer_id)},
                )
            )
        await db.commit()
        await db.refresh(referral)
        return referral

    @staticmethod
    async def list_referrals(
        db: AsyncSession, organization_id: uuid.UUID, status_filter: Optional[str] = None, limit: int = 50
    ) -> List[ReferralResponse]:
        stmt = select(Referral).where(Referral.organization_id == organization_id)
        if status_filter:
            stmt = stmt.where(Referral.status == status_filter)
        refs = list((await db.execute(stmt.order_by(desc(Referral.created_at)).limit(limit))).scalars().all())
        c_ids = list({r.referrer_customer_id for r in refs} | {r.referred_customer_id for r in refs})
        names = {}
        if c_ids:
            for c in (await db.execute(select(Customer).where(Customer.id.in_(c_ids)))).scalars().all():
                names[c.id] = c.full_name
        return [
            ReferralResponse(
                id=r.id,
                organization_id=r.organization_id,
                branch_id=r.branch_id,
                referrer_customer_id=r.referrer_customer_id,
                referred_customer_id=r.referred_customer_id,
                referrer_name=names.get(r.referrer_customer_id),
                referred_name=names.get(r.referred_customer_id),
                referral_code=r.referral_code,
                source=r.source,
                status=r.status,
                qualifying_appointment_id=r.qualifying_appointment_id,
                qualified_at=r.qualified_at,
                rewarded_at=r.rewarded_at,
                reward_amount=r.reward_amount,
                referee_reward_amount=r.referee_reward_amount,
                reward_wallet_txn_id=r.reward_wallet_txn_id,
                referee_wallet_txn_id=r.referee_wallet_txn_id,
                rejection_reason=r.rejection_reason,
                created_at=r.created_at,
            )
            for r in refs
        ]

    @staticmethod
    async def process_referral_qualification_for_appointment(
        db: AsyncSession, organization_id: uuid.UUID, appointment_id: uuid.UUID
    ) -> Optional[Referral]:
        """Credits referrer + referee wallets once upon referee's first completed appointment."""
        appt = (
            await db.execute(
                select(Appointment).where(
                    Appointment.id == appointment_id,
                    Appointment.organization_id == organization_id,
                )
            )
        ).scalar_one_or_none()
        if not appt or appt.status != "completed":
            return None

        referral = (
            await db.execute(
                select(Referral)
                .where(
                    Referral.organization_id == organization_id,
                    Referral.referred_customer_id == appt.customer_id,
                    Referral.status == "pending",
                )
                .with_for_update()
            )
        ).scalar_one_or_none()
        if not referral:
            return None

        rules = await LoyaltyService.get_settings(db=db, organization_id=organization_id, branch_id=appt.branch_id)
        if not rules.referral_enabled:
            return None

        # Verify first completed visit (no earlier completed appointments for referee)
        prior_completed = (
            await db.execute(
                select(Appointment.id).where(
                    Appointment.organization_id == organization_id,
                    Appointment.customer_id == appt.customer_id,
                    Appointment.status == "completed",
                    Appointment.id != appt.id,
                )
            )
        ).scalar_one_or_none()
        if prior_completed:
            referral.status = "rejected"
            referral.rejection_reason = "Customer had prior completed visits before referral qualification."
            await db.commit()
            return referral

        now_utc = datetime.now(timezone.utc)
        expires_at = now_utc + timedelta(days=rules.referral_reward_expiry_days)
        referral.qualifying_appointment_id = appt.id
        referral.qualified_at = now_utc
        referral.reward_amount = rules.referrer_reward_amount
        referral.referee_reward_amount = rules.referee_reward_amount

        if rules.referrer_reward_amount > Decimal("0.00"):
            tx_ref = await WalletService.credit_wallet(
                db=db,
                organization_id=organization_id,
                customer_id=referral.referrer_customer_id,
                amount=rules.referrer_reward_amount,
                tx_type="credit_referral",
                reason=f"Referral reward for {referral.referral_code}",
                expires_at=expires_at,
                branch_id=appt.branch_id,
                source_appointment_id=appt.id,
                idempotency_key=f"ref_referrer:{referral.id}",
                actor_type="system",
                auto_commit=False,
            )
            referral.reward_wallet_txn_id = tx_ref.id

        if rules.referee_reward_amount > Decimal("0.00"):
            tx_ee = await WalletService.credit_wallet(
                db=db,
                organization_id=organization_id,
                customer_id=referral.referred_customer_id,
                amount=rules.referee_reward_amount,
                tx_type="credit_referral",
                reason=f"Welcome referral reward ({referral.referral_code})",
                expires_at=expires_at,
                branch_id=appt.branch_id,
                source_appointment_id=appt.id,
                idempotency_key=f"ref_referee:{referral.id}",
                actor_type="system",
                auto_commit=False,
            )
            referral.referee_wallet_txn_id = tx_ee.id

        referral.status = "rewarded"
        referral.rewarded_at = now_utc
        referral.updated_at = now_utc
        await db.commit()
        await db.refresh(referral)
        return referral
