"""Initializes whatsapp_conversations and whatsapp_messages tables in PostgreSQL."""

import asyncio
import sys
from pathlib import Path
from sqlalchemy import text

backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.db.base import Base
from app.db.session import get_engine
from app.models import WhatsAppConversation, WhatsAppMessage  # noqa: F401


TRIGGER_SQL = [
    """
    DROP TRIGGER IF EXISTS trg_wa_conv_updated_at ON whatsapp_conversations;
    """,
    """
    CREATE TRIGGER trg_wa_conv_updated_at
    BEFORE UPDATE ON whatsapp_conversations
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();
    """,
    """
    DROP TRIGGER IF EXISTS trg_wa_msg_updated_at ON whatsapp_messages;
    """,
    """
    CREATE TRIGGER trg_wa_msg_updated_at
    BEFORE UPDATE ON whatsapp_messages
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();
    """,
]


async def init_tables() -> None:
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(
            Base.metadata.create_all,
            tables=[WhatsAppConversation.__table__, WhatsAppMessage.__table__],
        )
        for stmt in TRIGGER_SQL:
            try:
                await conn.execute(text(stmt))
            except Exception:
                # Ignore if helper trigger function wasn't created in a standalone test DB
                pass
    await engine.dispose()
    print("WhatsApp tables ready!")


if __name__ == "__main__":
    asyncio.run(init_tables())
