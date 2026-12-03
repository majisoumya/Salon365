"""Unit & Integration Tests for Step 24: Loyalty, Memberships, Prepaid Packages & Referrals."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_user
from app.core.errors import AppException
from app.db.session import get_db
from app.main import create_app
from app.models.appointment import Appointment
from app.models.catalog import BranchService, Service
from app.models.customer import Customer
from app.models.loyalty import (
    CustomerMembership,
    CustomerPackage,
    LoyaltyAccount,
    LoyaltyTransaction,
    MembershipPlan,
    PackagePlan,
    PackageTransaction,
    Referral,
)
from app.models.tenancy import Branch
from app.schemas.auth import RoleBranchAssignment, UserSummary
from app.schemas.loyalty import (
    LoyaltyRedeemRequest,
    MembershipEnrollRequest,
    PackageConsumeRequest,
    PackagePurchaseRequest,
    PackageReverseRequest,
    ReferralValidateRequest,
)
from app.schemas.pricing import QuoteRequest, QuoteRequestItem
from app.services.loyalty.benefits_service import BenefitsService
from app.services.loyalty.loyalty_service import LoyaltyService
from app.services.pricing_service import PricingService


def _make_mock_db(spec_async: bool = False) -> AsyncMock:
    db = AsyncMock(spec=AsyncSession) if spec_async else AsyncMock()
    db.add = MagicMock()
    db.flush = AsyncMock()
    db.commit = AsyncMock()
    db.refresh = AsyncMock()
    db.rollback = AsyncMock()
    return db


def _scalar_res(obj):
    res = MagicMock()
    res.scalar_one_or_none.return_value = obj
    res.scalar_one.return_value = obj
    scalars = MagicMock()
    scalars.all.return_value = [obj] if obj is not None else []
    res.scalars.return_value = scalars
    return res


def _list_res(items):
    res = MagicMock()
    scalars = MagicMock()
    scalars.all.return_value = list(items)
    res.scalars.return_value = scalars
    res.all.return_value = list(items)
    return res


def _user(perms=None, org_id=None, role="owner") -> UserSummary:
    return UserSummary(
        id=uuid.uuid4(),
        organization_id=org_id or uuid.uuid4(),
        email=f"{role}@salon360.test",
        full_name=f"{role.title()} User",
        roles=[RoleBranchAssignment(role=role, branch_id=None, permissions=list(perms or ["*"]))],
        permissions=list(perms or ["*"]),
        is_active=True,
    )


# ============================================================================
# 1. LOYALTY EARNING, IDEMPOTENCY & REFUND REVERSAL
# ============================================================================


@pytest.mark.asyncio
async def test_loyalty_earn_idempotency_and_refund_reversal():
    org_id, branch_id, cust_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    appt_id = uuid.uuid4()
    appt = Appointment(
        id=appt_id,
        organization_id=org_id,
        branch_id=branch_id,
        customer_id=cust_id,
        status="completed",
        grand_total=Decimal("1500.00"),
        balance_due=Decimal("0.00"),
    )
    acc = LoyaltyAccount(
        id=uuid.uuid4(),
        organization_id=org_id,
        customer_id=cust_id,
        points_balance=400,
        lifetime_earned=400,
        lifetime_redeemed=0,
        tier="standard",
        version=1,
    )

    # First earn awards floor(1500/100)*10 = 150 points -> lifetime 550 (tier 'silver')
    db = _make_mock_db()
    db.execute = AsyncMock(side_effect=[_scalar_res(appt), _scalar_res(acc), _scalar_res(None)])
    with patch(
        "app.services.loyalty.loyalty_service.SettingsService.get_effective_settings",
        new=AsyncMock(return_value={
            "loyalty.enabled": True,
            "loyalty.spend_unit_amount": 100,
            "loyalty.points_per_unit": 10,
            "loyalty.point_value_inr": 1,
        }),
    ):
        tx = await LoyaltyService.earn_points_for_appointment(db=db, organization_id=org_id, appointment_id=appt_id)

    assert tx is not None
    assert tx.tx_type == "earn"
    assert tx.points_delta == 150
    assert acc.points_balance == 550
    assert acc.tier == "silver"

    # Second call with same appointment hits idempotency guard -> returns existing tx, balance unchanged
    db_dup = _make_mock_db()
    db_dup.execute = AsyncMock(side_effect=[_scalar_res(appt), _scalar_res(acc), _scalar_res(tx)])
    with patch(
        "app.services.loyalty.loyalty_service.SettingsService.get_effective_settings",
        new=AsyncMock(return_value={"loyalty.enabled": True, "loyalty.spend_unit_amount": 100, "loyalty.points_per_unit": 10}),
    ):
        dup_tx = await LoyaltyService.earn_points_for_appointment(db=db_dup, organization_id=org_id, appointment_id=appt_id)
    assert dup_tx.id == tx.id
    assert acc.points_balance == 550

    # Simulate partial redemption before full refund: balance=100, earned=150 -> clamp reversal to 100
    acc.points_balance = 100
    db_rev = _make_mock_db()
    db_rev.execute = AsyncMock(side_effect=[_scalar_res(tx), _scalar_res(acc), _scalar_res(None)])
    with patch(
        "app.services.loyalty.loyalty_service.SettingsService.get_effective_settings",
        new=AsyncMock(return_value={"loyalty.point_value_inr": 1}),
    ):
        rev_tx = await LoyaltyService.reverse_points_for_refund(db=db_rev, organization_id=org_id, appointment_id=appt_id)

    assert rev_tx is not None
    assert rev_tx.tx_type == "reverse"
    assert rev_tx.points_delta == -100
    assert rev_tx.metadata_json["unrecovered_points"] == 50
    assert acc.points_balance == 0


# ============================================================================
# 2. LOYALTY REDEMPTION ELIGIBILITY, CAPS & DUPLICATE PREVENTION
# ============================================================================


@pytest.mark.asyncio
async def test_loyalty_redemption_eligibility_caps_and_idempotency():
    org_id, branch_id, cust_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    appt_id = uuid.uuid4()
    staff = _user(perms=["payments.record"], org_id=org_id, role="receptionist")

    appt = Appointment(
        id=appt_id,
        organization_id=org_id,
        branch_id=branch_id,
        customer_id=cust_id,
        status="checked_in",
        grand_total=Decimal("1000.00"),
        balance_due=Decimal("800.00"),
    )
    acc = LoyaltyAccount(
        id=uuid.uuid4(),
        organization_id=org_id,
        customer_id=cust_id,
        points_balance=400,
        lifetime_earned=400,
        lifetime_redeemed=0,
        tier="standard",
        version=1,
    )

    rules_dict = {
        "loyalty.enabled": True,
        "loyalty.point_value_inr": 1,
        "loyalty.min_redeem_points": 50,
        "loyalty.max_redeem_percent_of_bill": 25,  # max Rs.250 on Rs.1000 bill
    }

    # 2a. Below minimum threshold (< 50 pts)
    db_min = _make_mock_db()
    db_min.execute = AsyncMock(side_effect=[_scalar_res(acc), _scalar_res(None)])
    with patch("app.services.loyalty.loyalty_service.SettingsService.get_effective_settings", new=AsyncMock(return_value=rules_dict)):
        with pytest.raises(AppException) as exc_min:
            await LoyaltyService.redeem_points(
                db=db_min,
                organization_id=org_id,
                customer_id=cust_id,
                req=LoyaltyRedeemRequest(points=20, bill_amount=Decimal("1000.00"), idempotency_key="r_min"),
                actor_user=staff,
            )
    assert exc_min.value.code == "MIN_REDEEM_NOT_MET"

    # 2b. Exceeds 25% bill cap (300 pts = Rs.300 > Rs.250 max on Rs.1000 bill)
    db_cap = _make_mock_db()
    db_cap.execute = AsyncMock(side_effect=[_scalar_res(acc), _scalar_res(None)])
    with patch("app.services.loyalty.loyalty_service.SettingsService.get_effective_settings", new=AsyncMock(return_value=rules_dict)):
        with pytest.raises(AppException) as exc_cap:
            await LoyaltyService.redeem_points(
                db=db_cap,
                organization_id=org_id,
                customer_id=cust_id,
                req=LoyaltyRedeemRequest(points=300, bill_amount=Decimal("1000.00"), idempotency_key="r_cap"),
                actor_user=staff,
            )
    assert exc_cap.value.code == "REDEMPTION_EXCEEDS_BILL_CAP"

    # 2c. Valid capped redemption (200 pts on appointment) deducts points & balance_due
    db_ok = _make_mock_db()
    db_ok.execute = AsyncMock(side_effect=[_scalar_res(appt), _scalar_res(acc), _scalar_res(None)])
    with patch("app.services.loyalty.loyalty_service.SettingsService.get_effective_settings", new=AsyncMock(return_value=rules_dict)):
        resp = await LoyaltyService.redeem_points(
            db=db_ok,
            organization_id=org_id,
            customer_id=cust_id,
            req=LoyaltyRedeemRequest(points=200, appointment_id=appt_id, idempotency_key="r_ok_1"),
            actor_user=staff,
        )
    assert resp.points_redeemed == 200
    assert resp.discount_amount == Decimal("200.00")
    assert resp.remaining_points == 200
    assert appt.balance_due == Decimal("600.00")

    # 2d. Duplicate idempotency_key returns existing tx without double debit
    existing_tx = LoyaltyTransaction(
        id=resp.transaction.id,
        loyalty_account_id=acc.id,
        customer_id=cust_id,
        branch_id=branch_id,
        tx_type="redeem",
        points_delta=-200,
        monetary_value=Decimal("200.00"),
        appointment_id=appt_id,
        actor_type="user",
        reason="Checkout redemption",
        created_at=datetime.now(timezone.utc),
    )
    db_dup = _make_mock_db()
    db_dup.execute = AsyncMock(side_effect=[_scalar_res(appt), _scalar_res(acc), _scalar_res(existing_tx)])
    with patch("app.services.loyalty.loyalty_service.SettingsService.get_effective_settings", new=AsyncMock(return_value=rules_dict)):
        dup_resp = await LoyaltyService.redeem_points(
            db=db_dup,
            organization_id=org_id,
            customer_id=cust_id,
            req=LoyaltyRedeemRequest(points=200, appointment_id=appt_id, idempotency_key="r_ok_1"),
            actor_user=staff,
        )
    assert dup_resp.remaining_points == 200


# ============================================================================
# 3. MEMBERSHIPS VALIDITY, OVERLAP GUARD & PRICING QUOTE INTEGRATION
# ============================================================================


@pytest.mark.asyncio
async def test_membership_validity_overlap_and_pricing_quote_discount():
    org_id, branch_id, cust_id, srv_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    owner = _user(org_id=org_id)
    now_utc = datetime(2026, 12, 5, 10, 0, tzinfo=timezone.utc)

    cust = Customer(id=cust_id, organization_id=org_id, full_name="Priya", phone_e164="+919800000001")
    plan = MembershipPlan(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=None,
        name="Gold Privilege",
        duration_days=90,
        price=Decimal("1999.00"),
        discount_percent=Decimal("15.00"),
        service_ids=[str(srv_id)],
        is_active=True,
    )

    # Enroll succeeds when no active overlapping membership
    db_enroll = _make_mock_db()
    db_enroll.execute = AsyncMock(side_effect=[_scalar_res(cust), _scalar_res(plan), _scalar_res(None)])
    enrolled = await BenefitsService.enroll_customer_membership(
        db=db_enroll,
        organization_id=org_id,
        customer_id=cust_id,
        req=MembershipEnrollRequest(plan_id=plan.id, branch_id=branch_id, starts_at=now_utc),
        actor_user=owner,
    )
    assert enrolled.status == "active"
    assert enrolled.discount_percent == Decimal("15.00")

    # Duplicate active enrolment for same plan is blocked
    active_row = CustomerMembership(
        id=enrolled.id,
        organization_id=org_id,
        branch_id=branch_id,
        customer_id=cust_id,
        plan_id=plan.id,
        status="active",
        starts_at=now_utc,
        ends_at=now_utc + timedelta(days=90),
        discount_percent=Decimal("15.00"),
        service_ids=[str(srv_id)],
        plan=plan,
        created_at=now_utc,
    )
    db_dup = _make_mock_db()
    db_dup.execute = AsyncMock(side_effect=[_scalar_res(cust), _scalar_res(plan), _scalar_res(active_row)])
    with pytest.raises(AppException) as exc_ov:
        await BenefitsService.enroll_customer_membership(
            db=db_dup,
            organization_id=org_id,
            customer_id=cust_id,
            req=MembershipEnrollRequest(plan_id=plan.id, branch_id=branch_id),
            actor_user=owner,
        )
    assert exc_ov.value.code == "ACTIVE_MEMBERSHIP_EXISTS"

    # Expired window automatically flips status to 'expired' on list
    expired_row = CustomerMembership(
        id=uuid.uuid4(),
        organization_id=org_id,
        customer_id=cust_id,
        plan_id=plan.id,
        status="active",
        starts_at=now_utc - timedelta(days=100),
        ends_at=now_utc - timedelta(days=10),
        discount_percent=Decimal("15.00"),
        service_ids=[],
        plan=plan,
        created_at=now_utc - timedelta(days=100),
    )
    db_list = _make_mock_db()
    db_list.execute = AsyncMock(side_effect=[_list_res([expired_row])])
    m_list = await BenefitsService.list_customer_memberships(
        db=db_list, organization_id=org_id, customer_id=cust_id, as_of=now_utc
    )
    assert m_list[0].status == "expired"

    # PricingService.calculate_quote (spec=AsyncSession) automatically applies active 15% membership discount
    branch = Branch(id=branch_id, organization_id=org_id, name="Main", timezone="Asia/Kolkata", is_active=True)
    srv = Service(
        id=srv_id,
        organization_id=org_id,
        name="Keratin",
        default_price=Decimal("2000.00"),
        default_duration_min=60,
        is_active=True,
    )
    bs = BranchService(
        branch_id=branch_id,
        service_id=srv_id,
        base_price=Decimal("2000.00"),
        duration_min=60,
        advance_type="none",
        advance_value=Decimal("0"),
        is_active=True,
        service=srv,
    )
    db_quote = _make_mock_db(spec_async=True)
    db_quote.execute = AsyncMock(
        side_effect=[_scalar_res(branch), _scalar_res(bs), _list_res([]), _list_res([active_row])]
    )
    with patch("app.services.wallet_service.WalletService.get_available_balance", new=AsyncMock(return_value=Decimal("0.00"))):
        quote = await PricingService.calculate_quote(
            db=db_quote,
            organization_id=org_id,
            request=QuoteRequest(
                branch_id=branch_id,
                customer_id=cust_id,
                use_wallet=False,
                as_of=now_utc,
                services=[QuoteRequestItem(service_id=srv_id, starts_at=now_utc + timedelta(hours=4))],
            ),
        )
    assert quote.subtotal == Decimal("2000.00")
    assert quote.discount_total == Decimal("300.00")
    assert quote.grand_total == Decimal("1700.00")
    assert any(r.rule_type == "membership" for r in quote.applied_rules)


# ============================================================================
# 4. PREPAID PACKAGES SALE, SESSION CONSUMPTION, LOCKING & REVERSAL
# ============================================================================


@pytest.mark.asyncio
async def test_prepaid_package_consumption_exhaustion_and_reversal():
    org_id, branch_id, cust_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    allowed_srv, other_srv = uuid.uuid4(), uuid.uuid4()
    staff = _user(perms=["appointments.write", "payments.record"], org_id=org_id, role="receptionist")
    now_utc = datetime.now(timezone.utc)

    plan = PackagePlan(
        id=uuid.uuid4(),
        organization_id=org_id,
        name="2x Blowout Bundle",
        price=Decimal("1800.00"),
        total_sessions=2,
        validity_days=180,
        service_ids=[str(allowed_srv)],
        is_active=True,
    )
    cust = Customer(id=cust_id, organization_id=org_id, full_name="Meera", phone_e164="+919811111111")

    db_sell = _make_mock_db()
    db_sell.execute = AsyncMock(side_effect=[_scalar_res(cust), _scalar_res(plan)])
    sold = await BenefitsService.sell_customer_package(
        db=db_sell,
        organization_id=org_id,
        customer_id=cust_id,
        req=PackagePurchaseRequest(plan_id=plan.id, branch_id=branch_id),
        actor_user=staff,
    )
    assert sold.sessions_remaining == 2
    assert sold.status == "active"

    pkg_model = CustomerPackage(
        id=sold.id,
        organization_id=org_id,
        branch_id=branch_id,
        customer_id=cust_id,
        plan_id=plan.id,
        status="active",
        sessions_total=2,
        sessions_remaining=2,
        purchased_at=now_utc,
        expires_at=now_utc + timedelta(days=180),
        plan=plan,
        transactions=[],
        created_at=now_utc,
    )

    # Ineligible service blocked
    db_bad_srv = _make_mock_db()
    db_bad_srv.execute = AsyncMock(side_effect=[_scalar_res(pkg_model)])
    with pytest.raises(AppException) as exc_srv:
        await BenefitsService.consume_package_session(
            db=db_bad_srv,
            organization_id=org_id,
            customer_id=cust_id,
            package_id=pkg_model.id,
            req=PackageConsumeRequest(sessions=1, service_id=other_srv),
            actor_user=staff,
            as_of=now_utc,
        )
    assert exc_srv.value.code == "SERVICE_NOT_COVERED_BY_PACKAGE"

    # Consume 2 sessions -> remaining=0 & status='exhausted'
    db_use = _make_mock_db()
    db_use.execute = AsyncMock(side_effect=[_scalar_res(pkg_model), _scalar_res(None)])
    after_use = await BenefitsService.consume_package_session(
        db=db_use,
        organization_id=org_id,
        customer_id=cust_id,
        package_id=pkg_model.id,
        req=PackageConsumeRequest(sessions=2, service_id=allowed_srv, idempotency_key="use_all_2"),
        actor_user=staff,
        as_of=now_utc,
    )
    assert after_use.sessions_remaining == 0
    assert after_use.status == "exhausted"

    # Trying to consume another session fails cleanly
    db_empty = _make_mock_db()
    db_empty.execute = AsyncMock(side_effect=[_scalar_res(pkg_model)])
    with pytest.raises(AppException) as exc_empty:
        await BenefitsService.consume_package_session(
            db=db_empty,
            organization_id=org_id,
            customer_id=cust_id,
            package_id=pkg_model.id,
            req=PackageConsumeRequest(sessions=1, service_id=allowed_srv),
            actor_user=staff,
            as_of=now_utc,
        )
    assert exc_empty.value.code == "PACKAGE_INELIGIBLE"

    # Reverse consumption restores 2 sessions & status='active'
    use_tx = PackageTransaction(
        id=after_use.transactions[0].id,
        customer_package_id=pkg_model.id,
        organization_id=org_id,
        customer_id=cust_id,
        tx_type="consume",
        sessions_delta=-2,
        service_id=allowed_srv,
        created_at=now_utc,
    )
    db_rev = _make_mock_db()
    db_rev.execute = AsyncMock(side_effect=[_scalar_res(pkg_model), _scalar_res(use_tx), _scalar_res(None)])
    restored = await BenefitsService.reverse_package_session(
        db=db_rev,
        organization_id=org_id,
        customer_id=cust_id,
        package_id=pkg_model.id,
        tx_id=use_tx.id,
        req=PackageReverseRequest(reason="Appointment cancelled"),
        actor_user=staff,
    )
    assert restored.sessions_remaining == 2
    assert restored.status == "active"


# ============================================================================
# 5. REFERRALS ANTI-FRAUD VALIDATION & SINGLE WALLET REWARD ISSUANCE
# ============================================================================


@pytest.mark.asyncio
async def test_referral_antifraud_and_single_wallet_reward():
    org_id, branch_id = uuid.uuid4(), uuid.uuid4()
    referrer_id, referee_id, appt_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()

    referrer = Customer(
        id=referrer_id,
        organization_id=org_id,
        full_name="Aarti",
        phone_e164="+919822222222",
        referral_code="SLNAARTI1",
    )
    ref_settings = {
        "referral.enabled": True,
        "referral.referrer_reward_amount": 200,
        "referral.referee_reward_amount": 100,
        "referral.reward_expiry_days": 90,
    }

    # 5a. Self-referral by same phone blocked
    db_self = _make_mock_db()
    db_self.execute = AsyncMock(side_effect=[_scalar_res(referrer)])
    with patch("app.services.loyalty.loyalty_service.SettingsService.get_effective_settings", new=AsyncMock(return_value=ref_settings)):
        with pytest.raises(AppException) as exc_self:
            await BenefitsService.validate_referral_code(
                db=db_self,
                organization_id=org_id,
                req=ReferralValidateRequest(code="SLNAARTI1", referee_phone="+91 9822222222"),
            )
    assert exc_self.value.code == "SELF_REFERRAL_NOT_ALLOWED"

    # 5b. Duplicate referral blocked if referee already has a Referral row
    existing_ref = Referral(
        id=uuid.uuid4(),
        organization_id=org_id,
        referrer_customer_id=referrer_id,
        referred_customer_id=referee_id,
        referral_code="SLNAARTI1",
        status="pending",
    )
    db_dup = _make_mock_db()
    db_dup.execute = AsyncMock(side_effect=[_scalar_res(referrer), _scalar_res(existing_ref)])
    with patch("app.services.loyalty.loyalty_service.SettingsService.get_effective_settings", new=AsyncMock(return_value=ref_settings)):
        with pytest.raises(AppException) as exc_dup:
            await BenefitsService.validate_referral_code(
                db=db_dup,
                organization_id=org_id,
                req=ReferralValidateRequest(code="SLNAARTI1", referee_customer_id=referee_id),
            )
    assert exc_dup.value.code == "DUPLICATE_REFERRAL"

    # 5c. First completed appointment credits both wallets via WalletService exactly once
    appt = Appointment(
        id=appt_id,
        organization_id=org_id,
        branch_id=branch_id,
        customer_id=referee_id,
        status="completed",
    )
    tx_ref = MagicMock(id=uuid.uuid4())
    tx_ee = MagicMock(id=uuid.uuid4())
    db_qual = _make_mock_db()
    db_qual.execute = AsyncMock(side_effect=[_scalar_res(appt), _scalar_res(existing_ref), _scalar_res(None)])
    with (
        patch("app.services.loyalty.loyalty_service.SettingsService.get_effective_settings", new=AsyncMock(return_value=ref_settings)),
        patch(
            "app.services.loyalty.benefits_service.WalletService.credit_wallet",
            new=AsyncMock(side_effect=[tx_ref, tx_ee]),
        ) as credit_mock,
    ):
        rewarded = await BenefitsService.process_referral_qualification_for_appointment(
            db=db_qual, organization_id=org_id, appointment_id=appt_id
        )

    assert rewarded.status == "rewarded"
    assert rewarded.reward_amount == Decimal("200")
    assert rewarded.referee_reward_amount == Decimal("100")
    assert rewarded.reward_wallet_txn_id == tx_ref.id
    assert rewarded.referee_wallet_txn_id == tx_ee.id
    assert credit_mock.await_count == 2
    assert credit_mock.await_args_list[0].kwargs["tx_type"] == "credit_referral"
    assert credit_mock.await_args_list[0].kwargs["idempotency_key"] == f"ref_referrer:{existing_ref.id}"

    # 5d. Re-running on a 2nd visit returns None because pending query finds no pending row
    db_second = _make_mock_db()
    db_second.execute = AsyncMock(side_effect=[_scalar_res(appt), _scalar_res(None)])
    second_res = await BenefitsService.process_referral_qualification_for_appointment(
        db=db_second, organization_id=org_id, appointment_id=appt_id
    )
    assert second_res is None


# ============================================================================
# 6. API RBAC PERMISSIONS
# ============================================================================


def test_step24_api_rbac_permissions():
    org_id = uuid.uuid4()
    stylist = _user(perms=["appointments.read"], org_id=org_id, role="stylist")
    receptionist = _user(perms=["customers.read", "payments.record", "appointments.write"], org_id=org_id, role="receptionist")

    db = _make_mock_db()
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: stylist
    client = TestClient(app)

    # Stylist lacks marketing.manage & payments.record -> 403
    assert client.get("/api/v1/loyalty/settings").status_code == 403
    assert client.post(
        f"/api/v1/customers/{uuid.uuid4()}/packages",
        json={"plan_id": str(uuid.uuid4())},
    ).status_code == 403

    # Receptionist still lacks marketing.manage for PUT /loyalty/settings -> 403
    app.dependency_overrides[get_current_user] = lambda: receptionist
    assert client.put("/api/v1/loyalty/settings", json={"enabled": False}).status_code == 403
