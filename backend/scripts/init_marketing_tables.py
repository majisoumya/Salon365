"""Initializes & migrates Step 22/23 marketing, retention, and campaign tables."""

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


MIGRATION_SQL = [
    "ALTER TABLE campaigns ADD COLUMN IF NOT EXISTS description TEXT;",
    "ALTER TABLE campaigns ADD COLUMN IF NOT EXISTS pricing_rule_id UUID REFERENCES pricing_rules(id) ON DELETE SET NULL;",
    "ALTER TABLE campaigns ADD COLUMN IF NOT EXISTS offer_details JSONB NOT NULL DEFAULT '{}'::jsonb;",
    "ALTER TABLE campaigns ADD COLUMN IF NOT EXISTS approval_status VARCHAR(30) NOT NULL DEFAULT 'pending_approval';",
    "ALTER TABLE campaigns ADD COLUMN IF NOT EXISTS created_by UUID REFERENCES users(id) ON DELETE SET NULL;",
    "ALTER TABLE campaigns ADD COLUMN IF NOT EXISTS approved_by UUID REFERENCES users(id) ON DELETE SET NULL;",
    "ALTER TABLE campaigns ADD COLUMN IF NOT EXISTS approved_at TIMESTAMPTZ;",
    "ALTER TABLE campaigns ADD COLUMN IF NOT EXISTS approval_note TEXT;",
    "ALTER TABLE campaigns DROP CONSTRAINT IF EXISTS chk_campaign_status;",
    """
    DO $$
    DECLARE
        r RECORD;
    BEGIN
        FOR r IN (
            SELECT conname
            FROM pg_constraint
            WHERE conrelid = 'campaigns'::regclass
              AND contype = 'c'
              AND (conname LIKE '%campaign_status%' OR conname LIKE '%campaign_approval%')
        ) LOOP
            EXECUTE format('ALTER TABLE campaigns DROP CONSTRAINT IF EXISTS %I', r.conname);
        END LOOP;
    END $$;
    """,
    "ALTER TABLE campaigns ADD CONSTRAINT chk_campaign_status CHECK (status IN ('draft', 'pending_approval', 'scheduled', 'running', 'paused', 'completed', 'cancelled'));",
    "ALTER TABLE campaigns ADD CONSTRAINT chk_campaign_approval_status CHECK (approval_status IN ('pending_approval', 'approved', 'rejected'));",
    "ALTER TABLE campaign_recipients ADD COLUMN IF NOT EXISTS booked_appointment_id UUID REFERENCES appointments(id) ON DELETE SET NULL;",
    "ALTER TABLE campaign_recipients ADD COLUMN IF NOT EXISTS delivered_at TIMESTAMPTZ;",
    "ALTER TABLE campaign_recipients ADD COLUMN IF NOT EXISTS read_at TIMESTAMPTZ;",
    "INSERT INTO permissions (code, module, description) VALUES ('marketing.approve', 'marketing', 'Approve and authorize bulk marketing campaigns and promotional offers') ON CONFLICT (code) DO UPDATE SET description = EXCLUDED.description;",
    "INSERT INTO role_permissions (role_id, permission_id) SELECT r.id, p.id FROM roles r CROSS JOIN permissions p WHERE r.name = 'owner' AND r.organization_id IS NULL AND p.code = 'marketing.approve' ON CONFLICT DO NOTHING;",
]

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
        for stmt in MIGRATION_SQL + TRIGGER_SQL:
            try:
                await conn.execute(text(stmt))
            except Exception as exc:
                print(f"Note executing SQL: {exc}")
    await engine.dispose()
    print("Marketing & campaign tables ready!")


if __name__ == "__main__":
    asyncio.run(init_tables())
