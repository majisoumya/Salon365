"""Idempotent Reporting Performance Indexes Setup Script (Step 27)."""

import asyncio
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import text
from app.db.session import get_engine


INDEX_STATEMENTS = [
    # Appointments: org + start_at and branch + status + start_at for overview & customer trends
    """
    CREATE INDEX IF NOT EXISTS idx_appointments_org_start_status
    ON appointments (organization_id, start_at, status);
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_appointments_org_completed_ar
    ON appointments (organization_id, branch_id, start_at)
    WHERE status = 'completed' AND balance_due > 0;
    """,
    # Payments: org + branch + capture time for cash collections & tender breakdown
    """
    CREATE INDEX IF NOT EXISTS idx_payments_org_branch_capture
    ON payments (organization_id, branch_id, status, COALESCE(paid_at, created_at));
    """,
    # Refunds: org + status + settled timestamp
    """
    CREATE INDEX IF NOT EXISTS idx_refunds_org_status_settled
    ON refunds (organization_id, status, COALESCE(processed_at, created_at));
    """,
    # Cancellation records: org + branch + created_at
    """
    CREATE INDEX IF NOT EXISTS idx_cancellations_org_branch_created
    ON cancellation_records (organization_id, branch_id, created_at);
    """,
    # Wallet transactions: org + branch + created_at for period flows
    """
    CREATE INDEX IF NOT EXISTS idx_wallet_tx_org_created
    ON wallet_transactions (organization_id, created_at, tx_type);
    """,
    # Customers: org + created_at (active profiles)
    """
    CREATE INDEX IF NOT EXISTS idx_customers_org_created_active
    ON customers (organization_id, created_at)
    WHERE deleted_at IS NULL;
    """,
]


async def main() -> None:
    engine = get_engine()
    async with engine.begin() as conn:
        for stmt in INDEX_STATEMENTS:
            await conn.execute(text(stmt))
    await engine.dispose()
    print("Reporting performance indexes ready!")


if __name__ == "__main__":
    asyncio.run(main())
