"""Idempotent schema bootstrapper for all Salon360 ORM models.

Ensures every domain table (beyond Alembic 0001_foundational) exists in PostgreSQL
using SQLAlchemy `Base.metadata.create_all(checkfirst=True)` without modifying
existing tables or data.
"""

import asyncio
import sys
from pathlib import Path

backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.db.base import Base
from app.db.session import get_engine
import app.models  # noqa: F401 - registers all 18 domain model modules


async def init_all_tables() -> None:
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await engine.dispose()
    print(f"Verified/created {len(Base.metadata.tables)} tables from ORM metadata.")


if __name__ == "__main__":
    asyncio.run(init_all_tables())
