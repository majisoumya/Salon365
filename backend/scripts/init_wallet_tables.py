"""Initializes wallets, wallet_transactions (with append-only trigger), cancellation_records, and wallet RBAC permissions."""

import asyncio
import sys
from pathlib import Path
from sqlalchemy import text

backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.db.base import Base
from app.db.session import get_engine
from app.models import CancellationRecord, Wallet, WalletTransaction  # noqa: F401

TRIGGER_SQL = [
    """
    CREATE OR REPLACE FUNCTION prevent_wallet_ledger_mutation()
    RETURNS TRIGGER AS $$
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'wallet_transactions is append-only: DELETE is prohibited';
        END IF;
        IF TG_OP = 'UPDATE' THEN
            IF NEW.amount <> OLD.amount
               OR NEW.tx_type <> OLD.tx_type
               OR NEW.wallet_id <> OLD.wallet_id
               OR NEW.customer_id <> OLD.customer_id
               OR NEW.expires_at IS DISTINCT FROM OLD.expires_at THEN
                RAISE EXCEPTION 'wallet_transactions financial columns are immutable';
            END IF;
            IF NEW.remaining_amount < 0 THEN
                RAISE EXCEPTION 'wallet_transactions remaining_amount cannot be negative';
            END IF;
        END IF;
        RETURN NEW;
    END;
    $$ LANGUAGE plpgsql;
    """,
    """
    DROP TRIGGER IF EXISTS trg_wallet_transactions_immutable ON wallet_transactions;
    """,
    """
    CREATE TRIGGER trg_wallet_transactions_immutable
    BEFORE UPDATE OR DELETE ON wallet_transactions
    FOR EACH ROW EXECUTE FUNCTION prevent_wallet_ledger_mutation();
    """,
    """
    INSERT INTO permissions (code, module, description) VALUES
        ('wallet.read', 'wallet', 'View customer wallets, credit lots, and cancellation outcomes'),
        ('wallet.adjust', 'wallet', 'Grant goodwill credits or manual debit adjustments to customer wallets'),
        ('wallet.extend', 'wallet', 'Extend expiration dates of customer wallet credit lots')
    ON CONFLICT (code) DO UPDATE SET
        description = EXCLUDED.description,
        module = EXCLUDED.module;
    """,
    """
    INSERT INTO role_permissions (role_id, permission_id)
    SELECT r.id, p.id
    FROM roles r
    CROSS JOIN permissions p
    WHERE r.name = 'owner' AND r.organization_id IS NULL
      AND p.code IN ('wallet.read', 'wallet.adjust', 'wallet.extend')
    ON CONFLICT DO NOTHING;
    """,
    """
    INSERT INTO role_permissions (role_id, permission_id)
    SELECT r.id, p.id
    FROM roles r
    JOIN permissions p ON p.code IN ('wallet.read', 'wallet.adjust', 'wallet.extend')
    WHERE r.name = 'branch_manager' AND r.organization_id IS NULL
    ON CONFLICT DO NOTHING;
    """,
    """
    INSERT INTO role_permissions (role_id, permission_id)
    SELECT r.id, p.id
    FROM roles r
    JOIN permissions p ON p.code IN ('wallet.read')
    WHERE r.name = 'receptionist' AND r.organization_id IS NULL
    ON CONFLICT DO NOTHING;
    """,
]


async def init_wallet_tables():
    print("Connecting to database and creating wallet & cancellation tables...")
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        for sql in TRIGGER_SQL:
            await conn.execute(text(sql))
    await engine.dispose()
    print("Wallet & cancellation tables, append-only trigger, and RBAC permissions ready!")


if __name__ == "__main__":
    asyncio.run(init_wallet_tables())
