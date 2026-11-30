-- ============================================================================
-- 09_staff_profiles_and_schedules.sql
-- Step 10: Staff Profiles, Status, Service Assignments, Working Hours, Breaks & Leave
-- ============================================================================

-- 1. STAFF PROFILES TABLE
CREATE TABLE IF NOT EXISTS staff (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    branch_id UUID NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
    user_id UUID NULL REFERENCES users(id) ON DELETE SET NULL,
    display_name VARCHAR(150) NOT NULL,
    phone VARCHAR(30) NULL,
    photo_url VARCHAR(1024) NULL,
    bio TEXT NULL,
    designation VARCHAR(100) NOT NULL DEFAULT 'Stylist',
    is_bookable BOOLEAN NOT NULL DEFAULT true,
    is_active BOOLEAN NOT NULL DEFAULT true,
    commission_rule_id UUID NULL,
    deleted_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_staff_branch_active_bookable 
    ON staff (branch_id, is_active, is_bookable) 
    WHERE deleted_at IS NULL;

CREATE INDEX IF NOT EXISTS idx_staff_organization_id 
    ON staff (organization_id);

CREATE INDEX IF NOT EXISTS idx_staff_user_id 
    ON staff (user_id);

-- 2. STAFF SCHEDULES TABLE (Recurring weekly work shifts and breaks)
CREATE TABLE IF NOT EXISTS staff_schedules (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    staff_id UUID NOT NULL REFERENCES staff(id) ON DELETE CASCADE,
    weekday SMALLINT NOT NULL CHECK (weekday >= 0 AND weekday <= 6),
    start_time TIME NOT NULL,
    end_time TIME NOT NULL,
    kind VARCHAR(20) NOT NULL DEFAULT 'work' CHECK (kind IN ('work', 'break')),
    valid_from DATE NOT NULL DEFAULT CURRENT_DATE,
    valid_to DATE NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_staff_schedules_time CHECK (end_time > start_time),
    CONSTRAINT chk_staff_schedules_dates CHECK (valid_to IS NULL OR valid_to >= valid_from)
);

CREATE INDEX IF NOT EXISTS idx_staff_schedules_lookup 
    ON staff_schedules (staff_id, weekday, kind);

-- 3. STAFF LEAVE / EXCEPTIONS TABLE
CREATE TABLE IF NOT EXISTS staff_leave (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    staff_id UUID NOT NULL REFERENCES staff(id) ON DELETE CASCADE,
    start_time TIMESTAMPTZ NOT NULL,
    end_time TIMESTAMPTZ NOT NULL,
    reason TEXT NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'approved' CHECK (status IN ('approved', 'pending', 'rejected', 'cancelled')),
    created_by UUID NULL REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_staff_leave_time CHECK (end_time > start_time)
);

CREATE INDEX IF NOT EXISTS idx_staff_leave_staff_dates 
    ON staff_leave (staff_id, start_time, end_time);

-- 4. STAFF SERVICES ASSIGNMENT TABLE (Which staff can perform which branch service)
CREATE TABLE IF NOT EXISTS staff_services (
    staff_id UUID NOT NULL REFERENCES staff(id) ON DELETE CASCADE,
    branch_service_id UUID NOT NULL REFERENCES branch_services(id) ON DELETE CASCADE,
    duration_override_min INT NULL CHECK (duration_override_min IS NULL OR duration_override_min > 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (staff_id, branch_service_id)
);

CREATE INDEX IF NOT EXISTS idx_staff_services_branch_service 
    ON staff_services (branch_service_id);

-- 5. ATTACH AUTOMATIC updated_at TRIGGERS
DROP TRIGGER IF EXISTS trg_staff_updated_at ON staff;
CREATE TRIGGER trg_staff_updated_at
    BEFORE UPDATE ON staff
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

DROP TRIGGER IF EXISTS trg_staff_schedules_updated_at ON staff_schedules;
CREATE TRIGGER trg_staff_schedules_updated_at
    BEFORE UPDATE ON staff_schedules
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

DROP TRIGGER IF EXISTS trg_staff_leave_updated_at ON staff_leave;
CREATE TRIGGER trg_staff_leave_updated_at
    BEFORE UPDATE ON staff_leave
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

-- ============================================================================
-- SEED FOUNDATIONAL STAFF FOR KOLKATA FLAGSHIP
-- ============================================================================

DO $$
DECLARE
    v_org_id UUID;
    v_branch_id UUID;
    v_owner_user_id UUID;
    v_staff_pooja UUID;
    v_staff_amit UUID;
    v_staff_rhea UUID;
    v_bs_haircut UUID;
    v_bs_balayage UUID;
    v_bs_hydra UUID;
    v_bs_manicure UUID;
    v_bs_bridal UUID;
    v_day INT;
BEGIN
    SELECT id INTO v_org_id FROM organizations LIMIT 1;
    SELECT id INTO v_branch_id FROM branches WHERE organization_id = v_org_id LIMIT 1;
    SELECT id INTO v_owner_user_id FROM users WHERE organization_id = v_org_id LIMIT 1;

    IF v_org_id IS NULL OR v_branch_id IS NULL THEN
        RAISE NOTICE 'No organization or branch found to seed staff.';
        RETURN;
    END IF;

    -- 1. Insert Pooja Banerjee (Master Stylist & Bridal Specialist)
    INSERT INTO staff (
        organization_id, branch_id, user_id, display_name, phone, designation,
        photo_url, bio, is_bookable, is_active
    ) VALUES (
        v_org_id, v_branch_id, NULL, 'Pooja Banerjee', '+91 98301 11222', 'Senior Master Stylist',
        'https://images.unsplash.com/photo-1594744803329-e58b31de8bf5?w=800&auto=format&fit=crop&q=80',
        'Expert in French balayage, precision cuts, and luxury royal bridal transformations with 8+ years experience.',
        true, true
    )
    RETURNING id INTO v_staff_pooja;

    -- 2. Insert Amit Sharma (Creative Color Director)
    INSERT INTO staff (
        organization_id, branch_id, user_id, display_name, phone, designation,
        photo_url, bio, is_bookable, is_active
    ) VALUES (
        v_org_id, v_branch_id, NULL, 'Amit Sharma', '+91 98301 33444', 'Creative Color Director',
        'https://images.unsplash.com/photo-1507003211169-0a1dd7228f2d?w=800&auto=format&fit=crop&q=80',
        'Specialist in dimensional hair coloring, Olaplex treatments, and customized smoothing therapies.',
        true, true
    )
    RETURNING id INTO v_staff_amit;

    -- 3. Insert Rhea Mukherjee (Senior Aesthetician & Nail Artist)
    INSERT INTO staff (
        organization_id, branch_id, user_id, display_name, phone, designation,
        photo_url, bio, is_bookable, is_active
    ) VALUES (
        v_org_id, v_branch_id, NULL, 'Rhea Mukherjee', '+91 98301 55666', 'Senior Aesthetician & Nail Artist',
        'https://images.unsplash.com/photo-1573496359142-b8d87734a5a2?w=800&auto=format&fit=crop&q=80',
        'Certified HydraFacial clinical technician and Russian manicure artisan specializing in glow rejuvenation.',
        true, true
    )
    RETURNING id INTO v_staff_rhea;

    -- 4. Seed Standard Weekly Schedules (Mon to Sat: 10:00 - 19:00 with 13:30 - 14:30 break)
    FOR v_day IN 0..5 LOOP
        -- Pooja schedule
        INSERT INTO staff_schedules (staff_id, weekday, start_time, end_time, kind)
        VALUES 
            (v_staff_pooja, v_day, '10:00:00', '19:00:00', 'work'),
            (v_staff_pooja, v_day, '13:30:00', '14:30:00', 'break');

        -- Amit schedule
        INSERT INTO staff_schedules (staff_id, weekday, start_time, end_time, kind)
        VALUES 
            (v_staff_amit, v_day, '10:00:00', '19:00:00', 'work'),
            (v_staff_amit, v_day, '13:30:00', '14:30:00', 'break');

        -- Rhea schedule
        INSERT INTO staff_schedules (staff_id, weekday, start_time, end_time, kind)
        VALUES 
            (v_staff_rhea, v_day, '10:00:00', '19:00:00', 'work'),
            (v_staff_rhea, v_day, '14:00:00', '15:00:00', 'break');
    END LOOP;

    -- 5. Seed Staff Service Assignments
    -- Find branch_service IDs for Kolkata Flagship
    SELECT bs.id INTO v_bs_haircut
    FROM branch_services bs JOIN services s ON s.id = bs.service_id
    WHERE bs.branch_id = v_branch_id AND s.name = 'Signature Precision Cut & Blowout';

    SELECT bs.id INTO v_bs_balayage
    FROM branch_services bs JOIN services s ON s.id = bs.service_id
    WHERE bs.branch_id = v_branch_id AND s.name = 'Custom French Balayage & Gloss';

    SELECT bs.id INTO v_bs_hydra
    FROM branch_services bs JOIN services s ON s.id = bs.service_id
    WHERE bs.branch_id = v_branch_id AND s.name = 'HydraFacial Elite Deep Radiance';

    SELECT bs.id INTO v_bs_manicure
    FROM branch_services bs JOIN services s ON s.id = bs.service_id
    WHERE bs.branch_id = v_branch_id AND s.name = 'Luxury Russian Gel Manicure';

    SELECT bs.id INTO v_bs_bridal
    FROM branch_services bs JOIN services s ON s.id = bs.service_id
    WHERE bs.branch_id = v_branch_id AND s.name = 'Royal Couture Bridal Day Ritual';

    -- Pooja does Haircut, Balayage, Bridal
    IF v_bs_haircut IS NOT NULL THEN
        INSERT INTO staff_services (staff_id, branch_service_id) VALUES (v_staff_pooja, v_bs_haircut) ON CONFLICT DO NOTHING;
    END IF;
    IF v_bs_balayage IS NOT NULL THEN
        INSERT INTO staff_services (staff_id, branch_service_id) VALUES (v_staff_pooja, v_bs_balayage) ON CONFLICT DO NOTHING;
    END IF;
    IF v_bs_bridal IS NOT NULL THEN
        INSERT INTO staff_services (staff_id, branch_service_id) VALUES (v_staff_pooja, v_bs_bridal) ON CONFLICT DO NOTHING;
    END IF;

    -- Amit does Haircut, Balayage
    IF v_bs_haircut IS NOT NULL THEN
        INSERT INTO staff_services (staff_id, branch_service_id) VALUES (v_staff_amit, v_bs_haircut) ON CONFLICT DO NOTHING;
    END IF;
    IF v_bs_balayage IS NOT NULL THEN
        INSERT INTO staff_services (staff_id, branch_service_id) VALUES (v_staff_amit, v_bs_balayage) ON CONFLICT DO NOTHING;
    END IF;

    -- Rhea does HydraFacial, Russian Gel Manicure
    IF v_bs_hydra IS NOT NULL THEN
        INSERT INTO staff_services (staff_id, branch_service_id) VALUES (v_staff_rhea, v_bs_hydra) ON CONFLICT DO NOTHING;
    END IF;
    IF v_bs_manicure IS NOT NULL THEN
        INSERT INTO staff_services (staff_id, branch_service_id) VALUES (v_staff_rhea, v_bs_manicure) ON CONFLICT DO NOTHING;
    END IF;

END $$;
