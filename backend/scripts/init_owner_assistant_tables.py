"""Initializes Step 28 Owner AI Assistant & Executive Briefing Schedule tables."""

import asyncio
from pathlib import Path
import sys
from sqlalchemy import text

backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.db.base import Base
from app.db.session import get_engine
import app.models  # noqa: F401
from app.models.ai import (
    ExecutiveBriefingRun,
    ExecutiveBriefingSchedule,
    OwnerAssistantPendingAction,
    OwnerAssistantSession,
)

TRIGGER_SQL = [
    "DROP TRIGGER IF EXISTS trg_owner_ai_sessions_updated_at ON owner_assistant_sessions;",
    "CREATE TRIGGER trg_owner_ai_sessions_updated_at BEFORE UPDATE ON owner_assistant_sessions FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();",
    "DROP TRIGGER IF EXISTS trg_owner_ai_pending_updated_at ON owner_assistant_pending_actions;",
    "CREATE TRIGGER trg_owner_ai_pending_updated_at BEFORE UPDATE ON owner_assistant_pending_actions FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();",
    "DROP TRIGGER IF EXISTS trg_briefing_sched_updated_at ON executive_briefing_schedules;",
    "CREATE TRIGGER trg_briefing_sched_updated_at BEFORE UPDATE ON executive_briefing_schedules FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();",
    "DROP TRIGGER IF EXISTS trg_briefing_run_updated_at ON executive_briefing_runs;",
    "CREATE TRIGGER trg_briefing_run_updated_at BEFORE UPDATE ON executive_briefing_runs FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();",
]


async def init_tables() -> None:
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(
            Base.metadata.create_all,
            tables=[
                OwnerAssistantSession.__table__,
                OwnerAssistantPendingAction.__table__,
                ExecutiveBriefingSchedule.__table__,
                ExecutiveBriefingRun.__table__,
            ],
        )
        for stmt in TRIGGER_SQL:
            await conn.execute(text(stmt))
    await engine.dispose()
    print("Owner AI assistant & briefing tables ready!")


if __name__ == "__main__":
    asyncio.run(init_tables())
