"""Initializes ai_action_logs and knowledge_articles tables in PostgreSQL."""

import asyncio
import sys
from pathlib import Path
from sqlalchemy import text

backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.db.base import Base
from app.db.session import get_engine
from app.models import AIActionLog, AIPendingAction, KnowledgeArticle  # noqa: F401


TRIGGER_SQL = [
    """
    DROP TRIGGER IF EXISTS trg_knowledge_updated_at ON knowledge_articles;
    """,
    """
    CREATE TRIGGER trg_knowledge_updated_at
    BEFORE UPDATE ON knowledge_articles
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();
    """,
    """
    DROP TRIGGER IF EXISTS trg_ai_pending_updated_at ON ai_pending_actions;
    """,
    """
    CREATE TRIGGER trg_ai_pending_updated_at
    BEFORE UPDATE ON ai_pending_actions
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();
    """,
]


async def init_tables() -> None:
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(
            Base.metadata.create_all,
            tables=[AIActionLog.__table__, AIPendingAction.__table__, KnowledgeArticle.__table__],
        )
        for stmt in TRIGGER_SQL:
            try:
                await conn.execute(text(stmt))
            except Exception:
                pass
    await engine.dispose()
    print("AI action log & knowledge tables ready!")


if __name__ == "__main__":
    asyncio.run(init_tables())
