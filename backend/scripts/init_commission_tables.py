"""Initializes Step 26 staff commission rule & ledger tables."""

import asyncio
import sys
from pathlib import Path
from sqlalchemy import text

backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.db.base import Base
from app.db.session import get_engine
from app.models.commission import CommissionRule, StaffCommission  # noqa: F401

TRIGGER_SQL = [
    "DROP TRIGGER IF EXISTS trg_commission_rules_updated_at ON commission_rules;",
    "CREATE TRIGGER trg_commission_rules_updated_at BEFORE UPDATE ON commission_rules FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();",
    "DROP TRIGGER IF EXISTS trg_staff_commissions_updated_at ON staff_commissions;",
    "CREATE TRIGGER trg_staff_commissions_updated_at BEFORE UPDATE ON staff_commissions FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();",
]


async def init_tables() -> None:
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(
            Base.metadata.create_all,
            tables=[CommissionRule.__table__, StaffCommission.__table__],
        )
        for stmt in TRIGGER_SQL:
            await conn.execute(text(stmt))
    await engine.dispose()
    print("Commission tables ready!")


if __name__ == "__main__":
    asyncio.run(init_tables())
