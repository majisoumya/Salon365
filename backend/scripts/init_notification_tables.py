"""Initializes the notifications table and updated_at trigger in PostgreSQL."""

import asyncio
import sys
from pathlib import Path
from sqlalchemy import text

backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.db.base import Base
from app.db.session import get_engine
from app.models import Notification  # noqa: F401


TRIGGER_SQL = [
    """
    DROP TRIGGER IF EXISTS trg_notifications_updated_at ON notifications;
    """,
    """
    CREATE TRIGGER trg_notifications_updated_at
    BEFORE UPDATE ON notifications
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();
    """,
]


async def init_tables() -> None:
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(
            Base.metadata.create_all,
            tables=[Notification.__table__],
        )
        for stmt in TRIGGER_SQL:
            try:
                await conn.execute(text(stmt))
            except Exception:
                pass
    await engine.dispose()
    print("Notifications table ready!")


if __name__ == "__main__":
    asyncio.run(init_tables())
