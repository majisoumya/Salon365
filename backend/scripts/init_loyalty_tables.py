"""Initializes Step 24 tables: loyalty, memberships, prepaid packages & referrals."""

import asyncio
import sys
from pathlib import Path
from sqlalchemy import text

backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.db.base import Base
from app.db.session import get_engine
from app.models.loyalty import (  # noqa: F401
    CustomerMembership,
    CustomerPackage,
    LoyaltyAccount,
    LoyaltyTransaction,
    MembershipPlan,
    PackagePlan,
    PackageTransaction,
    Referral,
)

TRIGGER_SQL = [
    "DROP TRIGGER IF EXISTS trg_loyalty_acc_updated_at ON loyalty_accounts;",
    "CREATE TRIGGER trg_loyalty_acc_updated_at BEFORE UPDATE ON loyalty_accounts FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();",
    "DROP TRIGGER IF EXISTS trg_loyalty_tx_updated_at ON loyalty_transactions;",
    "CREATE TRIGGER trg_loyalty_tx_updated_at BEFORE UPDATE ON loyalty_transactions FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();",
    "DROP TRIGGER IF EXISTS trg_membership_plans_updated_at ON membership_plans;",
    "CREATE TRIGGER trg_membership_plans_updated_at BEFORE UPDATE ON membership_plans FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();",
    "DROP TRIGGER IF EXISTS trg_memberships_updated_at ON memberships;",
    "CREATE TRIGGER trg_memberships_updated_at BEFORE UPDATE ON memberships FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();",
    "DROP TRIGGER IF EXISTS trg_package_plans_updated_at ON package_plans;",
    "CREATE TRIGGER trg_package_plans_updated_at BEFORE UPDATE ON package_plans FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();",
    "DROP TRIGGER IF EXISTS trg_customer_packages_updated_at ON customer_packages;",
    "CREATE TRIGGER trg_customer_packages_updated_at BEFORE UPDATE ON customer_packages FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();",
    "DROP TRIGGER IF EXISTS trg_pkg_tx_updated_at ON package_transactions;",
    "CREATE TRIGGER trg_pkg_tx_updated_at BEFORE UPDATE ON package_transactions FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();",
    "DROP TRIGGER IF EXISTS trg_referrals_updated_at ON referrals;",
    "CREATE TRIGGER trg_referrals_updated_at BEFORE UPDATE ON referrals FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();",
    "CREATE INDEX IF NOT EXISTS idx_customers_org_referral_code ON customers (organization_id, UPPER(referral_code));",
]


async def init_tables() -> None:
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(
            Base.metadata.create_all,
            tables=[
                LoyaltyAccount.__table__,
                LoyaltyTransaction.__table__,
                MembershipPlan.__table__,
                CustomerMembership.__table__,
                PackagePlan.__table__,
                CustomerPackage.__table__,
                PackageTransaction.__table__,
                Referral.__table__,
            ],
        )
        for stmt in TRIGGER_SQL:
            await conn.execute(text(stmt))
    await engine.dispose()
    print("Loyalty, membership, package & referral tables ready!")


if __name__ == "__main__":
    asyncio.run(init_tables())
