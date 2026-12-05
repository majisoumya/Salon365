"""Wallet Service: Append-Only Credit Lot Ledger, FEFO Consumption, Expiry & Extensions.

Guarantees:
1. Row-level locking (`SELECT ... FOR UPDATE`) prevents concurrent double-spending.
2. Debits strictly consume open non-expired credit lots in First-Expiring-First-Out (FEFO) order.
3. Every balance mutation appends an immutable WalletTransaction row; extensions use
   reversal-and-reissue so `SUM(amount) == cached_balance` always holds.
4. Supports `auto_commit=False` so booking/cancellation transactions stay atomic.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional
import uuid

from sqlalchemy import asc, desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.cache import cached_fetch, commit_and_invalidate
from app.core.errors import AppException, NotFoundError
from app.db.base import generate_uuid
from app.models.customer import Customer
from app.models.wallet import Wallet, WalletTransaction
from app.schemas.auth import UserSummary
from app.schemas.wallet import (
    ExpiringLotItem,
    LiabilityBucket,
    WalletLiabilityReport,
    WalletSummaryResponse,
    WalletTransactionResponse,
)


def _round_curr(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


CREDIT_TX_TYPES = ("credit_advance_carry", "credit_refund", "credit_goodwill", "credit_referral", "extension")


class WalletService:
    """Core append-only customer wallet ledger and credit-lot manager."""

    @staticmethod
    async def get_or_create_wallet(
        db: AsyncSession,
        organization_id: uuid.UUID,
        customer_id: uuid.UUID,
        lock_for_update: bool = False,
    ) -> Wallet:
        """Retrieves or provisions a customer wallet, optionally acquiring a FOR UPDATE lock."""
        stmt = select(Wallet).where(
            Wallet.organization_id == organization_id,
            Wallet.customer_id == customer_id,
        )
        if lock_for_update:
            stmt = stmt.with_for_update()

        res = await db.execute(stmt)
        wallet = res.scalar_one_or_none()
        if wallet:
            return wallet

        # Ensure customer belongs to organization
        cust_res = await db.execute(
            select(Customer).where(
                Customer.id == customer_id,
                Customer.organization_id == organization_id,
                Customer.deleted_at.is_(None),
            )
        )
        if not cust_res.scalar_one_or_none():
            raise NotFoundError(f"Customer '{customer_id}' not found.")

        now_utc = datetime.now(timezone.utc)
        wallet = Wallet(
            id=generate_uuid(),
            organization_id=organization_id,
            customer_id=customer_id,
            cached_balance=Decimal("0.00"),
            currency="INR",
            version=1,
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(wallet)
        await db.flush()
        return wallet

    @staticmethod
    async def get_available_balance(
        db: AsyncSession,
        organization_id: uuid.UUID,
        customer_id: uuid.UUID,
        as_of: Optional[datetime] = None,
    ) -> Decimal:
        """Returns spendable balance across active non-expired credit lots."""
        from app.core.cache import is_cacheable_db

        now_utc = as_of or datetime.now(timezone.utc)
        if is_cacheable_db(db):
            sum_stmt = (
                select(func.coalesce(func.sum(WalletTransaction.remaining_amount), Decimal("0.00")))
                .select_from(WalletTransaction)
                .join(Wallet, Wallet.id == WalletTransaction.wallet_id)
                .where(
                    Wallet.organization_id == organization_id,
                    Wallet.customer_id == customer_id,
                    WalletTransaction.remaining_amount > Decimal("0.00"),
                    or_(
                        WalletTransaction.expires_at.is_(None),
                        WalletTransaction.expires_at > now_utc,
                    ),
                )
            )
            total = (await db.execute(sum_stmt)).scalar_one()
            return _round_curr(Decimal(str(total or "0.00")))

        wallet_res = await db.execute(
            select(Wallet).where(
                Wallet.organization_id == organization_id,
                Wallet.customer_id == customer_id,
            )
        )
        wallet = wallet_res.scalar_one_or_none()
        if not wallet:
            return Decimal("0.00")

        lots_res = await db.execute(
            select(WalletTransaction).where(
                WalletTransaction.wallet_id == wallet.id,
                WalletTransaction.remaining_amount > Decimal("0.00"),
                or_(
                    WalletTransaction.expires_at.is_(None),
                    WalletTransaction.expires_at > now_utc,
                ),
            )
        )
        lots = lots_res.scalars().all()
        return _round_curr(sum((l.remaining_amount for l in lots), Decimal("0.00")))

    @staticmethod
    async def get_wallet_summary(
        db: AsyncSession,
        organization_id: uuid.UUID,
        customer_id: uuid.UUID,
        as_of: Optional[datetime] = None,
    ) -> WalletSummaryResponse:
        """Loads wallet, active non-expired lots in FEFO order, and recent transaction ledger."""
        now_utc = as_of or datetime.now(timezone.utc)
        wallet = await WalletService.get_or_create_wallet(
            db=db, organization_id=organization_id, customer_id=customer_id, lock_for_update=False
        )
        cust_res = await db.execute(
            select(Customer).where(Customer.id == customer_id, Customer.organization_id == organization_id)
        )
        customer = cust_res.scalar_one_or_none()

        tx_res = await db.execute(
            select(WalletTransaction)
            .where(WalletTransaction.wallet_id == wallet.id)
            .order_by(desc(WalletTransaction.created_at))
            .limit(100)
        )
        txs = list(tx_res.scalars().all())

        active_lots = sorted(
            [
                t
                for t in txs
                if (t.remaining_amount or Decimal("0.00")) > Decimal("0.00")
                and (t.expires_at is None or t.expires_at > now_utc)
            ],
            key=lambda x: (x.expires_at is None, x.expires_at or datetime.max.replace(tzinfo=timezone.utc)),
        )

        spendable = _round_curr(sum((l.remaining_amount for l in active_lots), Decimal("0.00")))

        return WalletSummaryResponse(
            id=wallet.id,
            organization_id=wallet.organization_id,
            customer_id=wallet.customer_id,
            customer_name=customer.full_name if customer else None,
            customer_phone=customer.phone_e164 if customer else None,
            cached_balance=spendable,
            currency=wallet.currency,
            version=wallet.version,
            active_lots=[WalletTransactionResponse.model_validate(l) for l in active_lots],
            transactions=[WalletTransactionResponse.model_validate(t) for t in txs],
        )

    @staticmethod
    async def credit_wallet(
        db: AsyncSession,
        organization_id: uuid.UUID,
        customer_id: uuid.UUID,
        amount: Decimal,
        tx_type: str,
        reason: str,
        expires_at: Optional[datetime] = None,
        branch_id: Optional[uuid.UUID] = None,
        source_appointment_id: Optional[uuid.UUID] = None,
        source_tx_id: Optional[uuid.UUID] = None,
        idempotency_key: Optional[str] = None,
        actor_type: str = "system",
        actor_id: Optional[uuid.UUID] = None,
        auto_commit: bool = True,
    ) -> WalletTransaction:
        """Creates an append-only credit lot and increments wallet cached balance."""
        amount = _round_curr(amount)
        if amount <= Decimal("0.00"):
            raise AppException("INVALID_WALLET_AMOUNT", "Credit amount must be positive.", status_code=400)
        if tx_type not in CREDIT_TX_TYPES:
            raise AppException("INVALID_TX_TYPE", f"Unsupported credit transaction type '{tx_type}'.", status_code=400)

        now_utc = datetime.now(timezone.utc)
        wallet = await WalletService.get_or_create_wallet(
            db=db, organization_id=organization_id, customer_id=customer_id, lock_for_update=True
        )

        if idempotency_key:
            idem_res = await db.execute(
                select(WalletTransaction).where(
                    WalletTransaction.wallet_id == wallet.id,
                    WalletTransaction.idempotency_key == idempotency_key,
                )
            )
            existing = idem_res.scalar_one_or_none()
            if existing:
                return existing

        tx = WalletTransaction(
            id=generate_uuid(),
            wallet_id=wallet.id,
            organization_id=organization_id,
            customer_id=customer_id,
            branch_id=branch_id,
            tx_type=tx_type,
            amount=amount,
            remaining_amount=amount,
            expires_at=expires_at,
            source_appointment_id=source_appointment_id,
            source_tx_id=source_tx_id,
            lot_allocations=[],
            actor_type=actor_type,
            actor_id=actor_id,
            reason=reason,
            idempotency_key=idempotency_key,
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(tx)

        wallet.cached_balance = _round_curr((wallet.cached_balance or Decimal("0.00")) + amount)
        wallet.version = (wallet.version or 1) + 1
        wallet.updated_at = now_utc

        if auto_commit:
            await commit_and_invalidate(db, "wallets:", "reports:")
            await db.refresh(tx)
        else:
            await db.flush()
        return tx

    @staticmethod
    async def debit_wallet_fefo(
        db: AsyncSession,
        organization_id: uuid.UUID,
        customer_id: uuid.UUID,
        amount: Decimal,
        reason: str,
        tx_type: str = "debit_booking",
        branch_id: Optional[uuid.UUID] = None,
        source_appointment_id: Optional[uuid.UUID] = None,
        idempotency_key: Optional[str] = None,
        actor_type: str = "system",
        actor_id: Optional[uuid.UUID] = None,
        allow_partial: bool = False,
        as_of: Optional[datetime] = None,
        auto_commit: bool = True,
    ) -> WalletTransaction:
        """
        Debits customer wallet by consuming active non-expired credit lots in strict FEFO order
        (earliest `expires_at` first, perpetual lots last). Acquires row lock to avoid concurrent overspend.
        """
        amount = _round_curr(amount)
        if amount <= Decimal("0.00"):
            raise AppException("INVALID_WALLET_AMOUNT", "Debit amount must be positive.", status_code=400)
        if tx_type not in ("debit_booking", "debit_manual"):
            raise AppException("INVALID_TX_TYPE", f"Unsupported debit type '{tx_type}'.", status_code=400)

        now_utc = as_of or datetime.now(timezone.utc)
        wallet = await WalletService.get_or_create_wallet(
            db=db, organization_id=organization_id, customer_id=customer_id, lock_for_update=True
        )

        if idempotency_key:
            idem_res = await db.execute(
                select(WalletTransaction).where(
                    WalletTransaction.wallet_id == wallet.id,
                    WalletTransaction.idempotency_key == idempotency_key,
                )
            )
            existing = idem_res.scalar_one_or_none()
            if existing:
                return existing

        # Query open non-expired lots sorted FEFO (earliest expiry first, nulls last)
        lots_res = await db.execute(
            select(WalletTransaction)
            .where(
                WalletTransaction.wallet_id == wallet.id,
                WalletTransaction.remaining_amount > Decimal("0.00"),
                or_(
                    WalletTransaction.expires_at.is_(None),
                    WalletTransaction.expires_at > now_utc,
                ),
            )
            .order_by(
                WalletTransaction.expires_at.asc().nullslast(),
                WalletTransaction.created_at.asc(),
            )
            .with_for_update()
        )
        open_lots = list(lots_res.scalars().all())
        available = _round_curr(sum((l.remaining_amount for l in open_lots), Decimal("0.00")))

        if available <= Decimal("0.00") or (available < amount and not allow_partial):
            raise AppException(
                "INSUFFICIENT_WALLET_BALANCE",
                f"Insufficient spendable wallet credit (available: ₹{available}, requested: ₹{amount}).",
                status_code=400,
            )

        target_debit = min(amount, available) if allow_partial else amount
        remaining_to_debit = target_debit
        allocations: List[Dict[str, Any]] = []

        for lot in open_lots:
            if remaining_to_debit <= Decimal("0.00"):
                break
            lot_rem = lot.remaining_amount or Decimal("0.00")
            take = min(lot_rem, remaining_to_debit)
            lot.remaining_amount = _round_curr(lot_rem - take)
            remaining_to_debit = _round_curr(remaining_to_debit - take)
            allocations.append(
                {
                    "lot_id": str(lot.id),
                    "amount_consumed": str(take),
                    "lot_expires_at": lot.expires_at.isoformat() if lot.expires_at else None,
                }
            )

        debit_tx = WalletTransaction(
            id=generate_uuid(),
            wallet_id=wallet.id,
            organization_id=organization_id,
            customer_id=customer_id,
            branch_id=branch_id,
            tx_type=tx_type,
            amount=-target_debit,
            remaining_amount=Decimal("0.00"),
            expires_at=None,
            source_appointment_id=source_appointment_id,
            lot_allocations=allocations,
            actor_type=actor_type,
            actor_id=actor_id,
            reason=reason,
            idempotency_key=idempotency_key,
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(debit_tx)

        wallet.cached_balance = max(
            Decimal("0.00"),
            _round_curr((wallet.cached_balance or Decimal("0.00")) - target_debit),
        )
        wallet.version = (wallet.version or 1) + 1
        wallet.updated_at = now_utc

        if auto_commit:
            await commit_and_invalidate(db, "wallets:", "reports:")
            await db.refresh(debit_tx)
        else:
            await db.flush()
        return debit_tx

    @staticmethod
    async def extend_credit_lot(
        db: AsyncSession,
        organization_id: uuid.UUID,
        lot_id: uuid.UUID,
        new_expires_at: datetime,
        reason: str,
        user: UserSummary,
        max_extension_days: int = 365,
        as_of: Optional[datetime] = None,
    ) -> WalletTransaction:
        """
        Extends the expiry date of an open credit lot using an immutable reversal-and-reissue
        pattern so original ledger terms remain untouched and SUM(amount) stays exact.
        """
        now_utc = as_of or datetime.now(timezone.utc)
        if new_expires_at <= now_utc:
            raise AppException(
                "INVALID_EXPIRY_DATE",
                "New expiration timestamp must be in the future.",
                status_code=400,
            )
        if (new_expires_at - now_utc).days > max_extension_days:
            raise AppException(
                "EXTENSION_LIMIT_EXCEEDED",
                f"Extension cannot exceed policy limit of {max_extension_days} days from today.",
                status_code=400,
            )

        lot_res = await db.execute(
            select(WalletTransaction)
            .where(
                WalletTransaction.id == lot_id,
                WalletTransaction.organization_id == organization_id,
            )
            .with_for_update()
        )
        lot = lot_res.scalar_one_or_none()
        if not lot:
            raise NotFoundError(f"Wallet credit lot '{lot_id}' not found.")

        if lot.amount <= Decimal("0.00") or (lot.remaining_amount or Decimal("0.00")) <= Decimal("0.00"):
            raise AppException(
                "LOT_NOT_EXTENDABLE",
                "Only credit lots with remaining positive balance can be extended.",
                status_code=400,
            )

        wallet = await WalletService.get_or_create_wallet(
            db=db,
            organization_id=organization_id,
            customer_id=lot.customer_id,
            lock_for_update=True,
        )

        rem = lot.remaining_amount

        # 1. Zero remaining on superseded lot and record explicit reversal entry
        lot.remaining_amount = Decimal("0.00")
        reversal_tx = WalletTransaction(
            id=generate_uuid(),
            wallet_id=wallet.id,
            organization_id=organization_id,
            customer_id=lot.customer_id,
            branch_id=lot.branch_id,
            tx_type="reversal",
            amount=-rem,
            remaining_amount=Decimal("0.00"),
            source_appointment_id=lot.source_appointment_id,
            source_tx_id=lot.id,
            actor_type="user",
            actor_id=user.id,
            reason=f"Superseded by expiry extension: {reason}",
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(reversal_tx)

        # 2. Issue new 'extension' lot with new_expires_at (net cached_balance remains identical!)
        extended_tx = WalletTransaction(
            id=generate_uuid(),
            wallet_id=wallet.id,
            organization_id=organization_id,
            customer_id=lot.customer_id,
            branch_id=lot.branch_id,
            tx_type="extension",
            amount=rem,
            remaining_amount=rem,
            expires_at=new_expires_at,
            source_appointment_id=lot.source_appointment_id,
            source_tx_id=lot.id,
            actor_type="user",
            actor_id=user.id,
            reason=reason.strip(),
            metadata_json={
                "previous_expires_at": lot.expires_at.isoformat() if lot.expires_at else None,
                "extended_by_email": user.email,
            },
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(extended_tx)

        wallet.version = (wallet.version or 1) + 1
        wallet.updated_at = now_utc

        await commit_and_invalidate(db, "wallets:", "reports:")
        await db.refresh(extended_tx)
        return extended_tx

    @staticmethod
    async def expire_due_lots(
        db: AsyncSession,
        organization_id: Optional[uuid.UUID] = None,
        as_of: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        """
        Idempotent job expiring credit lots whose `expires_at <= as_of` and `remaining_amount > 0`.
        Only expires the unspent `remaining_amount`; safe to run repeatedly.
        """
        now_utc = as_of or datetime.now(timezone.utc)
        conditions = [
            WalletTransaction.remaining_amount > Decimal("0.00"),
            WalletTransaction.expires_at.is_not(None),
            WalletTransaction.expires_at <= now_utc,
        ]
        if organization_id:
            conditions.append(WalletTransaction.organization_id == organization_id)

        res = await db.execute(select(WalletTransaction).where(*conditions).with_for_update())
        due_lots = list(res.scalars().all())

        expired_count = 0
        expired_amount_total = Decimal("0.00")

        for lot in due_lots:
            rem = lot.remaining_amount or Decimal("0.00")
            if rem <= Decimal("0.00"):
                continue

            wallet = await WalletService.get_or_create_wallet(
                db=db,
                organization_id=lot.organization_id,
                customer_id=lot.customer_id,
                lock_for_update=True,
            )

            lot.remaining_amount = Decimal("0.00")
            exp_tx = WalletTransaction(
                id=generate_uuid(),
                wallet_id=wallet.id,
                organization_id=lot.organization_id,
                customer_id=lot.customer_id,
                branch_id=lot.branch_id,
                tx_type="debit_expiry",
                amount=-rem,
                remaining_amount=Decimal("0.00"),
                source_appointment_id=lot.source_appointment_id,
                source_tx_id=lot.id,
                actor_type="system",
                reason=f"Credit lot expired (was valid until {lot.expires_at.isoformat()}).",
                idempotency_key=f"expiry:{lot.id}",
                created_at=now_utc,
                updated_at=now_utc,
            )
            db.add(exp_tx)

            wallet.cached_balance = max(
                Decimal("0.00"),
                _round_curr((wallet.cached_balance or Decimal("0.00")) - rem),
            )
            wallet.version = (wallet.version or 1) + 1
            wallet.updated_at = now_utc

            expired_count += 1
            expired_amount_total += rem

        if expired_count > 0:
            await commit_and_invalidate(db, "wallets:", "reports:")

        return {
            "expired_lots_count": expired_count,
            "expired_total_amount": _round_curr(expired_amount_total),
        }

    @staticmethod
    async def get_liability_report(
        db: AsyncSession,
        organization_id: uuid.UUID,
        expiring_within_days: int = 14,
        as_of: Optional[datetime] = None,
    ) -> WalletLiabilityReport:
        """Computes wallet liability by expiry bucket, expiring soon alerts, and ledger integrity check."""
        if as_of is not None:
            return await WalletService._compute_liability_report(
                db=db, organization_id=organization_id, expiring_within_days=expiring_within_days, as_of=as_of
            )
        cache_key = f"wallets:liability:{organization_id}:{expiring_within_days}"
        return await cached_fetch(
            db,
            cache_key,
            30.0,
            lambda: WalletService._compute_liability_report(
                db=db, organization_id=organization_id, expiring_within_days=expiring_within_days, as_of=None
            ),
        )

    @staticmethod
    async def _compute_liability_report(
        db: AsyncSession,
        organization_id: uuid.UUID,
        expiring_within_days: int = 14,
        as_of: Optional[datetime] = None,
    ) -> WalletLiabilityReport:
        now_utc = as_of or datetime.now(timezone.utc)
        soon_cutoff = now_utc + timedelta(days=expiring_within_days)

        # 1. Wallet cached balances & total ledger sum
        wallets_res = await db.execute(
            select(Wallet).where(Wallet.organization_id == organization_id)
        )
        wallets = list(wallets_res.scalars().all())
        cached_sum = _round_curr(sum((w.cached_balance or Decimal("0.00") for w in wallets), Decimal("0.00")))

        ledger_sum_res = await db.execute(
            select(func.coalesce(func.sum(WalletTransaction.amount), Decimal("0.00"))).where(
                WalletTransaction.organization_id == organization_id
            )
        )
        ledger_sum = _round_curr(Decimal(str(ledger_sum_res.scalar_one() or "0.00")))

        # 2. Active non-expired open credit lots
        lots_res = await db.execute(
            select(WalletTransaction, Customer)
            .join(Customer, Customer.id == WalletTransaction.customer_id)
            .where(
                WalletTransaction.organization_id == organization_id,
                WalletTransaction.remaining_amount > Decimal("0.00"),
                or_(
                    WalletTransaction.expires_at.is_(None),
                    WalletTransaction.expires_at > now_utc,
                ),
            )
            .order_by(WalletTransaction.expires_at.asc().nullslast())
        )
        rows = lots_res.all()

        bucket_totals: Dict[str, Dict[str, Any]] = {
            "0-7 days": {"count": 0, "amount": Decimal("0.00")},
            "8-30 days": {"count": 0, "amount": Decimal("0.00")},
            "31-90 days": {"count": 0, "amount": Decimal("0.00")},
            "90+ days / No expiry": {"count": 0, "amount": Decimal("0.00")},
        }
        expiring_lots: List[ExpiringLotItem] = []
        expiring_14_total = Decimal("0.00")
        outstanding = Decimal("0.00")

        for lot, cust in rows:
            rem = lot.remaining_amount or Decimal("0.00")
            outstanding += rem

            if lot.expires_at is None:
                bucket_totals["90+ days / No expiry"]["count"] += 1
                bucket_totals["90+ days / No expiry"]["amount"] += rem
            else:
                days_left = max(0, (lot.expires_at - now_utc).days)
                if days_left <= 7:
                    b_key = "0-7 days"
                elif days_left <= 30:
                    b_key = "8-30 days"
                elif days_left <= 90:
                    b_key = "31-90 days"
                else:
                    b_key = "90+ days / No expiry"
                bucket_totals[b_key]["count"] += 1
                bucket_totals[b_key]["amount"] += rem

                if lot.expires_at <= soon_cutoff:
                    expiring_14_total += rem
                    expiring_lots.append(
                        ExpiringLotItem(
                            lot_id=lot.id,
                            wallet_id=lot.wallet_id,
                            customer_id=lot.customer_id,
                            customer_name=cust.full_name,
                            customer_phone=cust.phone_e164,
                            tx_type=lot.tx_type,
                            original_amount=lot.amount,
                            remaining_amount=rem,
                            expires_at=lot.expires_at,
                            days_remaining=days_left,
                        )
                    )

        return WalletLiabilityReport(
            total_wallets_with_balance=sum(1 for w in wallets if (w.cached_balance or Decimal("0.00")) > 0),
            total_outstanding_liability=_round_curr(outstanding),
            expiring_within_14_days=_round_curr(expiring_14_total),
            ledger_sum=ledger_sum,
            cache_matches_ledger=(abs(cached_sum - ledger_sum) <= Decimal("0.01")),
            buckets=[
                LiabilityBucket(
                    bucket=k,
                    lots_count=v["count"],
                    total_amount=_round_curr(v["amount"]),
                )
                for k, v in bucket_totals.items()
            ],
            expiring_lots=expiring_lots,
        )
