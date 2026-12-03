"""Adds password_hash and profile_image_url columns to customers table idempotently."""

import asyncio
import sys
from pathlib import Path
from sqlalchemy import text

backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.db.session import get_engine


ALTER_STATEMENTS = [
    "ALTER TABLE customers ADD COLUMN IF NOT EXISTS password_hash VARCHAR(255) NULL;",
    "ALTER TABLE customers ADD COLUMN IF NOT EXISTS profile_image_url TEXT NULL;",
]


async def migrate_customer_columns() -> None:
    engine = get_engine()
    async with engine.begin() as conn:
        for stmt in ALTER_STATEMENTS:
            await conn.execute(text(stmt))
    await engine.dispose()
    print("Customer portal columns added/verified cleanly.")


if __name__ == "__main__":
    asyncio.run(migrate_customer_columns())
