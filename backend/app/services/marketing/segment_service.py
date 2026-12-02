"""Customer Segmentation Service: Privacy-Safe Criteria Evaluation over Real History."""

from datetime import datetime, timezone
from decimal import Decimal
import logging
from typing import Any, Dict, List, Optional, Set, Tuple
import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import NotFoundError
from app.db.base import generate_uuid
from app.models.appointment import Appointment, AppointmentService as DBAppointmentService
from app.models.catalog import Service, ServiceCategory
from app.models.customer import Customer
from app.models.marketing import CustomerSegment
from app.models.wallet import Wallet
from app.schemas.marketing import (
    CustomerSegmentCreate,
    SegmentCriteria,
    SegmentCustomerSample,
    SegmentPreviewResponse,
    SegmentRuleCondition,
)
from app.services.whatsapp.provider import mask_phone_for_log

logger = logging.getLogger(__name__)

BUILTIN_SEGMENTS = [
    {
        "segment_key": "new_30d",
        "name": "New Customers (30 Days)",
        "description": "Clients onboarded in the last 30 days.",
        "criteria": {
            "match_mode": "all",
            "rules": [{"field": "new_customer_days", "op": "<=", "value": 30}],
        },
    },
    {
        "segment_key": "regular_90d",
        "name": "Regular Guests (3+ Visits in 90d)",
        "description": "Repeat visitors with at least 3 completed appointments over the past 90 days.",
        "criteria": {
            "match_mode": "all",
            "rules": [{"field": "visits_count_90d", "op": ">=", "value": 3}],
        },
    },
    {
        "segment_key": "lapsed_60d",
        "name": "Lapsed / Inactive (60+ Days)",
        "description": "Previously visiting guests with no completed appointment in 60+ days.",
        "criteria": {
            "match_mode": "all",
            "rules": [{"field": "last_visit_days_ago", "op": ">=", "value": 60}],
        },
    },
    {
        "segment_key": "high_value",
        "name": "High-Value Clients (₹5,000+ Spend)",
        "description": "Clients whose completed booking spend meets or exceeds ₹5,000.",
        "criteria": {
            "match_mode": "all",
            "rules": [{"field": "total_spend", "op": ">=", "value": 5000}],
        },
    },
    {
        "segment_key": "wallet_credit_holders",
        "name": "Has Wallet Balance",
        "description": "Clients currently holding positive carry-forward wallet credit.",
        "criteria": {
            "match_mode": "all",
            "rules": [{"field": "has_wallet_balance", "op": "=", "value": True}],
        },
    },
    {
        "segment_key": "birthday_this_month",
        "name": "Birthdays This Month",
        "description": "Clients celebrating a birthday in the current calendar month.",
        "criteria": {
            "match_mode": "all",
            "rules": [{"field": "birthday_month", "op": "=", "value": True}],
        },
    },
]


def _compare_numeric(actual: float, op: str, expected: Any) -> bool:
    try:
        target = float(expected)
    except (TypeError, ValueError):
        return False
    if op == "=":
        return actual == target
    if op == "!=":
        return actual != target
    if op == ">=":
        return actual >= target
    if op == "<=":
        return actual <= target
    if op == ">":
        return actual > target
    if op == "<":
        return actual < target
    return False


def _compare_bool(actual: bool, op: str, expected: Any) -> bool:
    if isinstance(expected, str):
        exp_b = expected.strip().lower() in ("true", "1", "yes")
    else:
        exp_b = bool(expected)
    if op == "=":
        return actual == exp_b
    if op == "!=":
        return actual != exp_b
    return False


class CustomerMetricsSnapshot:
    __slots__ = (
        "customer",
        "total_spend",
        "visits_90d",
        "last_visit_days_ago",
        "new_customer_days",
        "has_wallet_balance",
        "birthday_month_match",
        "visited_categories",
        "visited_service_ids",
        "branch_ids_visited",
    )

    def __init__(self, customer: Customer):
        self.customer = customer
        self.total_spend = Decimal("0.00")
        self.visits_90d = 0
        self.last_visit_days_ago: Optional[int] = None
        self.new_customer_days = 0
        self.has_wallet_balance = False
        self.birthday_month_match = False
        self.visited_categories: Set[str] = set()
        self.visited_service_ids: Set[str] = set()
        self.branch_ids_visited: Set[uuid.UUID] = set()


class SegmentService:
    """Evaluates rule-based customer segments cleanly over persisted booking/wallet history."""

    @staticmethod
    async def list_or_init_segments(
        db: AsyncSession,
        organization_id: uuid.UUID,
        branch_id: Optional[uuid.UUID] = None,
    ) -> List[CustomerSegment]:
        res = await db.execute(
            select(CustomerSegment)
            .where(
                CustomerSegment.organization_id == organization_id,
                CustomerSegment.is_active.is_(True),
            )
            .order_by(CustomerSegment.is_system.desc(), CustomerSegment.name.asc())
        )
        segments = list(res.scalars().all())
        if not segments:
            now_utc = datetime.now(timezone.utc)
            for preset in BUILTIN_SEGMENTS:
                seg = CustomerSegment(
                    id=generate_uuid(),
                    organization_id=organization_id,
                    branch_id=None,
                    name=preset["name"],
                    description=preset["description"],
                    segment_key=preset["segment_key"],
                    criteria=preset["criteria"],
                    is_system=True,
                    is_active=True,
                    created_at=now_utc,
                    updated_at=now_utc,
                )
                db.add(seg)
                segments.append(seg)
            await db.commit()

        if branch_id:
            segments = [s for s in segments if s.branch_id is None or s.branch_id == branch_id]
        return segments

    @staticmethod
    async def create_segment(
        db: AsyncSession,
        organization_id: uuid.UUID,
        data: CustomerSegmentCreate,
    ) -> CustomerSegment:
        now_utc = datetime.now(timezone.utc)
        seg = CustomerSegment(
            id=generate_uuid(),
            organization_id=organization_id,
            branch_id=data.branch_id,
            name=data.name.strip(),
            description=data.description.strip() if data.description else None,
            segment_key="custom",
            criteria=data.criteria.model_dump(mode="json"),
            is_system=False,
            is_active=True,
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(seg)
        await db.commit()
        await db.refresh(seg)
        return seg

    @staticmethod
    def is_customer_marketing_consented(cust: Customer) -> bool:
        """Honors marketing opt-in, active opt-out timestamp, and WhatsApp channel consent."""
        if cust.deleted_at is not None:
            return False
        if not cust.whatsapp_opt_in or not cust.marketing_opt_in:
            return False
        if cust.marketing_opt_out_at:
            if not cust.marketing_opt_in_at or cust.marketing_opt_out_at > cust.marketing_opt_in_at:
                return False
        return True

    @staticmethod
    def _matches_condition(snap: CustomerMetricsSnapshot, cond: SegmentRuleCondition) -> bool:
        f = cond.field
        op = cond.op
        val = cond.value
        cust = snap.customer

        if f == "last_visit_days_ago":
            if snap.last_visit_days_ago is None:
                return False
            return _compare_numeric(float(snap.last_visit_days_ago), op, val)
        if f == "new_customer_days":
            return _compare_numeric(float(snap.new_customer_days), op, val)
        if f == "visits_count_90d":
            return _compare_numeric(float(snap.visits_count_90d), op, val)
        if f == "total_spend":
            return _compare_numeric(float(snap.total_spend), op, val)
        if f == "has_wallet_balance":
            return _compare_bool(snap.has_wallet_balance, op, val)
        if f == "birthday_month":
            return _compare_bool(snap.birthday_month_match, op, val)
        if f == "marketing_opt_in":
            return _compare_bool(SegmentService.is_customer_marketing_consented(cust), op, val)
        if f == "whatsapp_opt_in":
            return _compare_bool(bool(cust.whatsapp_opt_in), op, val)
        if f == "preferred_branch_id":
            pref = str(cust.preferred_branch_id) if cust.preferred_branch_id else ""
            if op == "=":
                return pref == str(val)
            if op == "in" and isinstance(val, list):
                return pref in [str(x) for x in val]
            return False
        if f == "visited_service_category":
            targets = {str(x).strip().lower() for x in (val if isinstance(val, list) else [val])}
            if op in ("=", "in"):
                return bool(snap.visited_categories & targets)
            if op == "!=":
                return not bool(snap.visited_categories & targets)
            return False
        if f == "visited_service_id":
            targets = {str(x).strip() for x in (val if isinstance(val, list) else [val])}
            if op in ("=", "in"):
                return bool(snap.visited_service_ids & targets)
            if op == "!=":
                return not bool(snap.visited_service_ids & targets)
            return False
        return False

    @staticmethod
    def evaluate_snapshot_matches(
        snap: CustomerMetricsSnapshot, criteria: SegmentCriteria
    ) -> bool:
        if not criteria.rules:
            return True
        results = [SegmentService._matches_condition(snap, r) for r in criteria.rules]
        return all(results) if criteria.match_mode == "all" else any(results)

    @staticmethod
    async def load_customer_snapshots(
        db: AsyncSession,
        organization_id: uuid.UUID,
        branch_id: Optional[uuid.UUID] = None,
        as_of: Optional[datetime] = None,
    ) -> List[CustomerMetricsSnapshot]:
        """Builds customer behavioral snapshots purely from verified Customer, Appointment, and Wallet rows."""
        now_utc = as_of or datetime.now(timezone.utc)
        cutoff_90d = now_utc.timestamp() - 90 * 86400

        cust_res = await db.execute(
            select(Customer)
            .options(selectinload(Customer.preferences))
            .where(
                Customer.organization_id == organization_id,
                Customer.deleted_at.is_(None),
            )
        )
        customers = list(cust_res.scalars().all())
        if not customers:
            return []

        snap_map: Dict[uuid.UUID, CustomerMetricsSnapshot] = {}
        for c in customers:
            snap = CustomerMetricsSnapshot(c)
            created_ref = c.created_at or now_utc
            if created_ref.tzinfo is None:
                created_ref = created_ref.replace(tzinfo=timezone.utc)
            snap.new_customer_days = max(0, int((now_utc - created_ref).total_seconds() // 86400))
            if c.date_of_birth and c.date_of_birth.month == now_utc.month:
                snap.birthday_month_match = True
            if c.preferred_branch_id:
                snap.branch_ids_visited.add(c.preferred_branch_id)
            snap_map[c.id] = snap

        # Aggregate completed appointments per customer
        appt_res = await db.execute(
            select(Appointment).where(
                Appointment.organization_id == organization_id,
                Appointment.status == "completed",
            )
        )
        for appt in appt_res.scalars().all():
            snap = snap_map.get(appt.customer_id)
            if not snap:
                continue
            snap.total_spend += Decimal(str(appt.grand_total or "0.00"))
            snap.branch_ids_visited.add(appt.branch_id)
            ref_dt = appt.completed_at or appt.start_at
            if ref_dt.tzinfo is None:
                ref_dt = ref_dt.replace(tzinfo=timezone.utc)
            if ref_dt.timestamp() >= cutoff_90d:
                snap.visits_90d += 1
            days_ago = max(0, int((now_utc - ref_dt).total_seconds() // 86400))
            if snap.last_visit_days_ago is None or days_ago < snap.last_visit_days_ago:
                snap.last_visit_days_ago = days_ago

        # Fallback to Customer.last_visit_at if populated without loaded completed rows
        for snap in snap_map.values():
            if snap.last_visit_days_ago is None and snap.customer.last_visit_at:
                lv = snap.customer.last_visit_at
                if lv.tzinfo is None:
                    lv = lv.replace(tzinfo=timezone.utc)
                snap.last_visit_days_ago = max(0, int((now_utc - lv).total_seconds() // 86400))

        # Wallet balances
        wal_res = await db.execute(
            select(Wallet).where(
                Wallet.organization_id == organization_id,
                Wallet.cached_balance > 0,
            )
        )
        for w in wal_res.scalars().all():
            snap = snap_map.get(w.customer_id)
            if snap:
                snap.has_wallet_balance = True

        # Visited services & categories
        svc_res = await db.execute(
            select(
                Appointment.customer_id,
                DBAppointmentService.service_id,
                ServiceCategory.name,
            )
            .join(Appointment, Appointment.id == DBAppointmentService.appointment_id)
            .join(Service, Service.id == DBAppointmentService.service_id)
            .outerjoin(ServiceCategory, ServiceCategory.id == Service.category_id)
            .where(
                Appointment.organization_id == organization_id,
                Appointment.status == "completed",
            )
        )
        for cust_id, srv_id, cat_name in svc_res.all():
            snap = snap_map.get(cust_id)
            if snap:
                snap.visited_service_ids.add(str(srv_id))
                if cat_name:
                    snap.visited_categories.add(str(cat_name).strip().lower())

        snapshots = list(snap_map.values())
        if branch_id:
            snapshots = [
                s
                for s in snapshots
                if s.customer.preferred_branch_id == branch_id or branch_id in s.branch_ids_visited
            ]
        return snapshots

    @staticmethod
    async def preview_segment(
        db: AsyncSession,
        organization_id: uuid.UUID,
        criteria: SegmentCriteria,
        branch_id: Optional[uuid.UUID] = None,
        include_opted_out_in_sample: bool = False,
        limit: int = 10,
        as_of: Optional[datetime] = None,
    ) -> SegmentPreviewResponse:
        snapshots = await SegmentService.load_customer_snapshots(
            db=db, organization_id=organization_id, branch_id=branch_id, as_of=as_of
        )
        matched = [s for s in snapshots if SegmentService.evaluate_snapshot_matches(s, criteria)]

        eligible = [s for s in matched if SegmentService.is_customer_marketing_consented(s.customer)]
        excluded_count = len(matched) - len(eligible)

        sample_pool = matched if include_opted_out_in_sample else eligible
        sample_rows = [
            SegmentCustomerSample(
                customer_id=s.customer.id,
                full_name=s.customer.full_name,
                masked_phone=mask_phone_for_log(s.customer.phone_e164),
                marketing_opt_in=bool(s.customer.marketing_opt_in),
                whatsapp_opt_in=bool(s.customer.whatsapp_opt_in),
                last_visit_at=s.customer.last_visit_at,
                total_spend=s.total_spend,
            )
            for s in sample_pool[:limit]
        ]
        return SegmentPreviewResponse(
            total_matched=len(matched),
            eligible_opted_in_count=len(eligible),
            excluded_opt_out_count=excluded_count,
            sample=sample_rows,
        )
