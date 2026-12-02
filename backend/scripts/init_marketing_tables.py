"""Initializes customer_segments, retention_rules, campaigns & campaign_recipients tables."""

import asyncio
import sys
from pathlib import Path
from sqlalchemy import text

backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.db.base import Base
from app.db.session import get_engine
from app.models import Campaign, CampaignRecipient, CustomerSegment, RetentionRule  # noqa: F401


TRIGGER_SQL = [
    "DROP TRIGGER IF EXISTS trg_segments_updated_at ON customer_segments;",
    "CREATE TRIGGER trg_segments_updated_at BEFORE UPDATE ON customer_segments FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();",
    "DROP TRIGGER IF EXISTS trg_retention_updated_at ON retention_rules;",
    "CREATE TRIGGER trg_retention_updated_at BEFORE UPDATE ON retention_rules FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();",
    "DROP TRIGGER IF EXISTS trg_campaigns_updated_at ON campaigns;",
    "CREATE TRIGGER trg_campaigns_updated_at BEFORE UPDATE ON campaigns FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();",
    "DROP TRIGGER IF EXISTS trg_campaign_recip_updated_at ON campaign_recipients;",
    "CREATE TRIGGER trg_campaign_recip_updated_at BEFORE UPDATE ON campaign_recipients FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();",
]


async def init_tables() -> None:
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(
            Base.metadata.create_all,
            tables=[
                CustomerSegment.__table__,
                RetentionRule.__table__,
                Campaign.__table__,
                CampaignRecipient.__table__,
            ],
        )
        for stmt in TRIGGER_SQL:
            try:
                await conn.execute(text(stmt))
            except Exception:
                pass
    await engine.dispose()
    print("Marketing & retention tables ready!")


if __name__ == "__main__":
    asyncio.run(init_tables())
