-- ============================================================================
-- Salon360 - Supabase Script 07: Branch Hours, Closures & Operational Settings
-- Copy and paste this directly into your Supabase Dashboard SQL Editor if desired.
-- ============================================================================

-- 1. Create branch_hours table
CREATE TABLE IF NOT EXISTS branch_hours (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    branch_id UUID NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
    weekday SMALLINT NOT NULL CHECK (weekday BETWEEN 0 AND 6),
    open_time TIME NOT NULL DEFAULT '09:00:00',
    close_time TIME NOT NULL DEFAULT '20:00:00',
    is_closed BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_branch_hours_branch_weekday UNIQUE (branch_id, weekday),
    CONSTRAINT chk_branch_hours_times CHECK (is_closed = TRUE OR close_time > open_time)
);

CREATE INDEX IF NOT EXISTS ix_branch_hours_branch ON branch_hours(branch_id);

-- 2. Create branch_closures table
CREATE TABLE IF NOT EXISTS branch_closures (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    branch_id UUID NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    reason VARCHAR(255) NOT NULL,
    override_open_time TIME NULL,
    override_close_time TIME NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_branch_closures_dates CHECK (end_date >= start_date)
);

CREATE INDEX IF NOT EXISTS ix_branch_closures_branch_dates ON branch_closures(branch_id, start_date, end_date);

-- 3. Seed default 7-day operating hours for existing branches
INSERT INTO branch_hours (branch_id, weekday, open_time, close_time, is_closed)
SELECT 
    b.id,
    w.weekday,
    CASE WHEN w.weekday = 6 THEN '10:00:00'::TIME ELSE '09:00:00'::TIME END as open_time,
    CASE WHEN w.weekday = 6 THEN '19:00:00'::TIME ELSE '20:00:00'::TIME END as close_time,
    FALSE as is_closed
FROM branches b
CROSS JOIN (
    SELECT 0 AS weekday UNION ALL
    SELECT 1 UNION ALL
    SELECT 2 UNION ALL
    SELECT 3 UNION ALL
    SELECT 4 UNION ALL
    SELECT 5 UNION ALL
    SELECT 6
) w
ON CONFLICT (branch_id, weekday) DO NOTHING;

-- 4. Seed default organization business settings
INSERT INTO business_settings (organization_id, branch_id, key, value)
SELECT 
    o.id,
    NULL,
    s.key,
    s.value::jsonb
FROM organizations o
CROSS JOIN (
    VALUES
        ('booking.slot_interval_min', '{"value": 15}'),
        ('booking.min_notice_minutes', '{"value": 60}'),
        ('booking.max_advance_days', '{"value": 30}'),
        ('booking.allow_stylist_selection', '{"value": true}'),
        ('payment.advance_default_type', '{"value": "percent"}'),
        ('payment.advance_default_value', '{"value": 20}'),
        ('payment.allow_counter_cash', '{"value": true}'),
        ('cancellation.refund_window_hours', '{"value": 4}'),
        ('cancellation.fee_percent', '{"value": 0}'),
        ('notifications.reminder_offsets_hours', '{"value": [24, 2]}')
) AS s(key, value)
ON CONFLICT ON CONSTRAINT uq_business_settings_org_branch_key DO NOTHING;
