"""Initializes and safely updates pricing_rules, payments, payment_transactions, webhook_events, refunds, and reconciliation tables."""

import asyncio
import sys
from pathlib import Path
from sqlalchemy import text

# Add backend root to path
backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.db.base import Base
from app.db.session import get_engine
from app.models import (
    Payment,
    PaymentReconciliationException,
    PaymentTransaction,
    PricingRule,
    Refund,
    WebhookEvent,
)

ALTER_STATEMENTS = [
    "ALTER TABLE payments ADD COLUMN IF NOT EXISTS attempt_no INTEGER NOT NULL DEFAULT 1",
    "ALTER TABLE payments ADD COLUMN IF NOT EXISTS refunded_amount NUMERIC(10, 2) NOT NULL DEFAULT 0.00",
    "ALTER TABLE payments ADD COLUMN IF NOT EXISTS failure_reason TEXT",
    "ALTER TABLE payments ADD COLUMN IF NOT EXISTS last_synced_at TIMESTAMPTZ",
    "ALTER TABLE payment_transactions ADD COLUMN IF NOT EXISTS currency VARCHAR(10) NOT NULL DEFAULT 'INR'",
    "ALTER TABLE payment_transactions ADD COLUMN IF NOT EXISTS status_before VARCHAR(50)",
    "ALTER TABLE payment_transactions ADD COLUMN IF NOT EXISTS status_after VARCHAR(50)",
    "ALTER TABLE payment_transactions ALTER COLUMN event_type TYPE VARCHAR(80)",
    "ALTER TABLE payment_transactions ALTER COLUMN gateway_event_id TYPE VARCHAR(120)",
]


async def init_tables():
    print("Connecting to database and synchronizing pricing & payment tables...")
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        for stmt in ALTER_STATEMENTS:
            await conn.execute(text(stmt))
    await engine.dispose()
    print("Pricing, payment, webhook, refund, and reconciliation tables ready!")


if __name__ == "__main__":
    asyncio.run(init_tables())
