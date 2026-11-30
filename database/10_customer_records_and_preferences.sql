-- ============================================================================
-- 10_customer_records_and_preferences.sql
-- Step 11: Centralized Customer Profiles, Preferences, Notes, and Consent
-- ============================================================================

-- 1. CENTRALIZED CUSTOMERS TABLE (Organization Scope)
CREATE TABLE IF NOT EXISTS customers (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    full_name VARCHAR(150) NOT NULL,
    phone_e164 VARCHAR(30) NOT NULL,
    email VARCHAR(255) NULL,
    gender VARCHAR(20) NULL,
    date_of_birth DATE NULL,
    source VARCHAR(30) NOT NULL DEFAULT 'walk_in',
    referral_code VARCHAR(50) NULL,
    marketing_opt_in BOOLEAN NOT NULL DEFAULT false,
    marketing_opt_in_at TIMESTAMPTZ NULL,
    marketing_opt_out_at TIMESTAMPTZ NULL,
    whatsapp_opt_in BOOLEAN NOT NULL DEFAULT true,
    preferred_language VARCHAR(10) NOT NULL DEFAULT 'en',
    preferred_branch_id UUID NULL REFERENCES branches(id) ON DELETE SET NULL,
    preferred_staff_id UUID NULL REFERENCES staff(id) ON DELETE SET NULL,
    first_visit_at TIMESTAMPTZ NULL,
    last_visit_at TIMESTAMPTZ NULL,
    deleted_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Natural Unique Identifier per organization: phone_e164 among active records
CREATE UNIQUE INDEX IF NOT EXISTS uq_customers_org_phone 
    ON customers (organization_id, phone_e164) 
    WHERE deleted_at IS NULL;

CREATE INDEX IF NOT EXISTS idx_customers_org_name 
    ON customers (organization_id, LOWER(full_name)) 
    WHERE deleted_at IS NULL;

CREATE INDEX IF NOT EXISTS idx_customers_org_email 
    ON customers (organization_id, LOWER(email)) 
    WHERE deleted_at IS NULL;

CREATE INDEX IF NOT EXISTS idx_customers_preferred_branch 
    ON customers (organization_id, preferred_branch_id);

CREATE INDEX IF NOT EXISTS idx_customers_last_visit 
    ON customers (organization_id, last_visit_at);

-- 2. CUSTOMER PREFERENCES & SENSITIVITY TABLE
CREATE TABLE IF NOT EXISTS customer_preferences (
    customer_id UUID PRIMARY KEY REFERENCES customers(id) ON DELETE CASCADE,
    allergies_sensitivities TEXT NULL,
    is_sensitive BOOLEAN NOT NULL DEFAULT false,
    preferred_time_of_day VARCHAR(30) NULL,
    quiet_hours BOOLEAN NOT NULL DEFAULT false,
    communication_channel VARCHAR(30) NOT NULL DEFAULT 'whatsapp',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 3. CUSTOMER STAFF NOTES TABLE
CREATE TABLE IF NOT EXISTS customer_notes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    customer_id UUID NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
    branch_id UUID NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
    author_user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    note TEXT NOT NULL,
    visibility VARCHAR(20) NOT NULL DEFAULT 'branch' CHECK (visibility IN ('branch', 'org')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_customer_notes_customer_branch 
    ON customer_notes (customer_id, branch_id, visibility);

-- 4. ATTACH AUTOMATIC updated_at TRIGGERS
DROP TRIGGER IF EXISTS trg_customers_updated_at ON customers;
CREATE TRIGGER trg_customers_updated_at
    BEFORE UPDATE ON customers
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

DROP TRIGGER IF EXISTS trg_customer_preferences_updated_at ON customer_preferences;
CREATE TRIGGER trg_customer_preferences_updated_at
    BEFORE UPDATE ON customer_preferences
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

DROP TRIGGER IF EXISTS trg_customer_notes_updated_at ON customer_notes;
CREATE TRIGGER trg_customer_notes_updated_at
    BEFORE UPDATE ON customer_notes
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

-- ============================================================================
-- SEED INITIAL CUSTOMERS FOR KOLKATA FLAGSHIP
-- ============================================================================

DO $$
DECLARE
    v_org_id UUID;
    v_branch_id UUID;
    v_owner_user_id UUID;
    v_staff_pooja UUID;
    v_staff_amit UUID;
    v_staff_rhea UUID;
    v_cust_1 UUID;
    v_cust_2 UUID;
    v_cust_3 UUID;
    v_cust_4 UUID;
BEGIN
    SELECT id INTO v_org_id FROM organizations LIMIT 1;
    SELECT id INTO v_branch_id FROM branches WHERE organization_id = v_org_id LIMIT 1;
    SELECT id INTO v_owner_user_id FROM users WHERE organization_id = v_org_id LIMIT 1;

    IF v_org_id IS NULL THEN
        RAISE NOTICE 'No organization found to seed customers.';
        RETURN;
    END IF;

    -- Fetch stylists
    SELECT id INTO v_staff_pooja FROM staff WHERE organization_id = v_org_id AND display_name = 'Pooja Banerjee' LIMIT 1;
    SELECT id INTO v_staff_amit FROM staff WHERE organization_id = v_org_id AND display_name = 'Amit Sharma' LIMIT 1;
    SELECT id INTO v_staff_rhea FROM staff WHERE organization_id = v_org_id AND display_name = 'Rhea Mukherjee' LIMIT 1;

    -- 1. Ananya Roy (WhatsApp Client, Balayage & Styling)
    INSERT INTO customers (
        organization_id, full_name, phone_e164, email, gender, date_of_birth,
        source, marketing_opt_in, marketing_opt_in_at, whatsapp_opt_in,
        preferred_branch_id, preferred_staff_id, first_visit_at, last_visit_at
    ) VALUES (
        v_org_id, 'Ananya Roy', '+919830022334', 'ananya.roy@example.com', 'female', '1994-08-14',
        'whatsapp', true, NOW() - INTERVAL '30 days', true,
        v_branch_id, v_staff_pooja, NOW() - INTERVAL '30 days', NOW() - INTERVAL '5 days'
    )
    ON CONFLICT (organization_id, phone_e164) WHERE deleted_at IS NULL DO NOTHING
    RETURNING id INTO v_cust_1;

    IF v_cust_1 IS NULL THEN
        SELECT id INTO v_cust_1 FROM customers WHERE organization_id = v_org_id AND phone_e164 = '+919830022334';
    END IF;

    IF v_cust_1 IS NOT NULL THEN
        INSERT INTO customer_preferences (
            customer_id, allergies_sensitivities, is_sensitive, preferred_time_of_day, quiet_hours, communication_channel
        ) VALUES (
            v_cust_1, 'Sensitive scalp to ammonia and high-heat drying.', true, 'morning', true, 'whatsapp'
        ) ON CONFLICT (customer_id) DO NOTHING;

        IF v_owner_user_id IS NOT NULL AND v_branch_id IS NOT NULL THEN
            INSERT INTO customer_notes (customer_id, branch_id, author_user_id, note, visibility)
            VALUES (
                v_cust_1, v_branch_id, v_owner_user_id,
                'Prefers warm water rinse and Olaplex bond maintenance conditioner.', 'org'
            );
        END IF;
    END IF;

    -- 2. Vikram Sengupta (Walk-in Regular, Grooming)
    INSERT INTO customers (
        organization_id, full_name, phone_e164, email, gender, date_of_birth,
        source, marketing_opt_in, marketing_opt_in_at, whatsapp_opt_in,
        preferred_branch_id, preferred_staff_id, first_visit_at, last_visit_at
    ) VALUES (
        v_org_id, 'Vikram Sengupta', '+919830044556', 'vikram.s@example.com', 'male', '1988-11-20',
        'walk_in', true, NOW() - INTERVAL '45 days', true,
        v_branch_id, v_staff_amit, NOW() - INTERVAL '45 days', NOW() - INTERVAL '12 days'
    )
    ON CONFLICT (organization_id, phone_e164) WHERE deleted_at IS NULL DO NOTHING
    RETURNING id INTO v_cust_2;

    IF v_cust_2 IS NULL THEN
        SELECT id INTO v_cust_2 FROM customers WHERE organization_id = v_org_id AND phone_e164 = '+919830044556';
    END IF;

    IF v_cust_2 IS NOT NULL THEN
        INSERT INTO customer_preferences (
            customer_id, allergies_sensitivities, is_sensitive, preferred_time_of_day, quiet_hours, communication_channel
        ) VALUES (
            v_cust_2, NULL, false, 'evening', false, 'whatsapp'
        ) ON CONFLICT (customer_id) DO NOTHING;

        IF v_owner_user_id IS NOT NULL AND v_branch_id IS NOT NULL THEN
            INSERT INTO customer_notes (customer_id, branch_id, author_user_id, note, visibility)
            VALUES (
                v_cust_2, v_branch_id, v_owner_user_id,
                'Regular precision haircut with low skin fade; beard line trim.', 'branch'
            );
        END IF;
    END IF;

    -- 3. Sneha Ganguly (Web Booking, Skin Aesthetics)
    INSERT INTO customers (
        organization_id, full_name, phone_e164, email, gender, date_of_birth,
        source, marketing_opt_in, marketing_opt_out_at, whatsapp_opt_in,
        preferred_branch_id, preferred_staff_id, first_visit_at, last_visit_at
    ) VALUES (
        v_org_id, 'Sneha Ganguly', '+919830066778', 'sneha.g@example.com', 'female', '1992-04-05',
        'web', false, NOW() - INTERVAL '10 days', true,
        v_branch_id, v_staff_rhea, NOW() - INTERVAL '60 days', NOW() - INTERVAL '20 days'
    )
    ON CONFLICT (organization_id, phone_e164) WHERE deleted_at IS NULL DO NOTHING
    RETURNING id INTO v_cust_3;

    IF v_cust_3 IS NULL THEN
        SELECT id INTO v_cust_3 FROM customers WHERE organization_id = v_org_id AND phone_e164 = '+919830066778';
    END IF;

    IF v_cust_3 IS NOT NULL THEN
        INSERT INTO customer_preferences (
            customer_id, allergies_sensitivities, is_sensitive, preferred_time_of_day, quiet_hours, communication_channel
        ) VALUES (
            v_cust_3, 'Latex sensitivity; use vinyl/nitrile gloves.', true, 'afternoon', true, 'whatsapp'
        ) ON CONFLICT (customer_id) DO NOTHING;
    END IF;

    -- 4. Devika Mukherjee (Referral, Bridal Consultation)
    INSERT INTO customers (
        organization_id, full_name, phone_e164, email, gender, date_of_birth,
        source, marketing_opt_in, marketing_opt_in_at, whatsapp_opt_in,
        preferred_branch_id, preferred_staff_id, first_visit_at, last_visit_at
    ) VALUES (
        v_org_id, 'Devika Mukherjee', '+919830088990', 'devika.m@example.com', 'female', '1996-12-01',
        'referral', true, NOW() - INTERVAL '5 days', true,
        v_branch_id, v_staff_pooja, NOW() - INTERVAL '5 days', NOW() - INTERVAL '5 days'
    )
    ON CONFLICT (organization_id, phone_e164) WHERE deleted_at IS NULL DO NOTHING
    RETURNING id INTO v_cust_4;

    IF v_cust_4 IS NULL THEN
        SELECT id INTO v_cust_4 FROM customers WHERE organization_id = v_org_id AND phone_e164 = '+919830088990';
    END IF;

    IF v_cust_4 IS NOT NULL THEN
        INSERT INTO customer_preferences (
            customer_id, allergies_sensitivities, is_sensitive, preferred_time_of_day, quiet_hours, communication_channel
        ) VALUES (
            v_cust_4, NULL, false, 'weekend', false, 'whatsapp'
        ) ON CONFLICT (customer_id) DO NOTHING;

        IF v_owner_user_id IS NOT NULL AND v_branch_id IS NOT NULL THEN
            INSERT INTO customer_notes (customer_id, branch_id, author_user_id, note, visibility)
            VALUES (
                v_cust_4, v_branch_id, v_owner_user_id,
                'Planning Royal Couture Bridal Ritual for December wedding. Pre-bridal skin prep starts October.', 'org'
            );
        END IF;
    END IF;

END $$;
