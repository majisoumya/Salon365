-- ============================================================================
-- 08_service_catalogue_and_pricing.sql
-- Step 9: Service Categories, Salon Services, Branch Availability & Pricing Engine
-- ============================================================================

-- 1. SERVICE CATEGORIES TABLE
CREATE TABLE IF NOT EXISTS service_categories (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    name VARCHAR(100) NOT NULL,
    description TEXT,
    icon VARCHAR(50) NOT NULL DEFAULT 'Sparkles',
    sort_order INT NOT NULL DEFAULT 0,
    is_active BOOLEAN NOT NULL DEFAULT true,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_service_categories_org_name UNIQUE (organization_id, name)
);

CREATE INDEX IF NOT EXISTS idx_service_categories_org_active 
    ON service_categories(organization_id, is_active, sort_order);

-- 2. SERVICES CATALOGUE TABLE (Organization Scope)
CREATE TABLE IF NOT EXISTS services (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    category_id UUID REFERENCES service_categories(id) ON DELETE SET NULL,
    name VARCHAR(150) NOT NULL,
    description TEXT,
    default_duration_min INT NOT NULL CHECK (default_duration_min > 0),
    default_price NUMERIC(10, 2) NOT NULL CHECK (default_price >= 0),
    image_urls JSONB NOT NULL DEFAULT '[]'::jsonb,
    is_active BOOLEAN NOT NULL DEFAULT true,
    requires_patch_test BOOLEAN NOT NULL DEFAULT false,
    repeat_interval_days INT CHECK (repeat_interval_days IS NULL OR repeat_interval_days > 0),
    sort_order INT NOT NULL DEFAULT 0,
    deleted_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Unique name per organization among non-deleted services
CREATE UNIQUE INDEX IF NOT EXISTS uq_services_org_name_active 
    ON services (organization_id, LOWER(name)) 
    WHERE deleted_at IS NULL;

CREATE INDEX IF NOT EXISTS idx_services_org_cat_active 
    ON services (organization_id, category_id, is_active) 
    WHERE deleted_at IS NULL;

CREATE INDEX IF NOT EXISTS idx_services_deleted_at 
    ON services (deleted_at);

-- 3. BRANCH SERVICES TABLE (Branch-specific enablement and configuration)
CREATE TABLE IF NOT EXISTS branch_services (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    branch_id UUID NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
    service_id UUID NOT NULL REFERENCES services(id) ON DELETE CASCADE,
    duration_min INT NOT NULL CHECK (duration_min > 0),
    buffer_before_min INT NOT NULL DEFAULT 0 CHECK (buffer_before_min >= 0),
    buffer_after_min INT NOT NULL DEFAULT 0 CHECK (buffer_after_min >= 0),
    base_price NUMERIC(10, 2) NOT NULL CHECK (base_price >= 0),
    advance_type VARCHAR(20) NOT NULL DEFAULT 'none' CHECK (advance_type IN ('none', 'percent', 'fixed')),
    advance_value NUMERIC(10, 2) NOT NULL DEFAULT 0.00 CHECK (advance_value >= 0),
    is_active BOOLEAN NOT NULL DEFAULT true,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_branch_services UNIQUE (branch_id, service_id)
);

CREATE INDEX IF NOT EXISTS idx_branch_services_branch_active 
    ON branch_services (branch_id, is_active);

-- 4. SERVICE PRICES TABLE (Staff or Seasonal Overrides)
CREATE TABLE IF NOT EXISTS service_prices (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    branch_service_id UUID NOT NULL REFERENCES branch_services(id) ON DELETE CASCADE,
    staff_id UUID NULL REFERENCES users(id) ON DELETE CASCADE,
    price NUMERIC(10, 2) NOT NULL CHECK (price >= 0),
    valid_from TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    valid_to TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_price_dates CHECK (valid_to IS NULL OR valid_to > valid_from)
);

CREATE INDEX IF NOT EXISTS idx_service_prices_lookup 
    ON service_prices (branch_service_id, staff_id);

-- 5. ATTACH AUTOMATIC updated_at TRIGGERS
DROP TRIGGER IF EXISTS trg_service_categories_updated_at ON service_categories;
CREATE TRIGGER trg_service_categories_updated_at
    BEFORE UPDATE ON service_categories
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

DROP TRIGGER IF EXISTS trg_services_updated_at ON services;
CREATE TRIGGER trg_services_updated_at
    BEFORE UPDATE ON services
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

DROP TRIGGER IF EXISTS trg_branch_services_updated_at ON branch_services;
CREATE TRIGGER trg_branch_services_updated_at
    BEFORE UPDATE ON branch_services
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

-- ============================================================================
-- SEED INITIAL FOUNDATIONAL CATEGORIES & SERVICES FOR KOLKATA FLAGSHIP
-- ============================================================================

DO $$
DECLARE
    v_org_id UUID;
    v_branch_id UUID;
    v_cat_hair UUID;
    v_cat_color UUID;
    v_cat_skin UUID;
    v_cat_nail UUID;
    v_cat_bridal UUID;
    v_srv_haircut UUID;
    v_srv_balayage UUID;
    v_srv_hydra UUID;
    v_srv_manicure UUID;
    v_srv_bridal UUID;
BEGIN
    -- Select first active organization and branch
    SELECT id INTO v_org_id FROM organizations LIMIT 1;
    SELECT id INTO v_branch_id FROM branches WHERE organization_id = v_org_id LIMIT 1;

    IF v_org_id IS NULL THEN
        RAISE NOTICE 'No organization found to seed services.';
        RETURN;
    END IF;

    -- 1. Insert Categories
    INSERT INTO service_categories (organization_id, name, description, icon, sort_order)
    VALUES 
        (v_org_id, 'Hair Styling & Cuts', 'Precision haircuts, blowouts, styling and textures', 'Scissors', 1)
    ON CONFLICT (organization_id, name) DO UPDATE SET description = EXCLUDED.description
    RETURNING id INTO v_cat_hair;

    INSERT INTO service_categories (organization_id, name, description, icon, sort_order)
    VALUES 
        (v_org_id, 'Color & Chemical Treatments', 'Balayage, highlights, organic coloring and keratin smoothing', 'Sparkles', 2)
    ON CONFLICT (organization_id, name) DO UPDATE SET description = EXCLUDED.description
    RETURNING id INTO v_cat_color;

    INSERT INTO service_categories (organization_id, name, description, icon, sort_order)
    VALUES 
        (v_org_id, 'Facials & Skin Aesthetics', 'HydraFacial, collagen anti-aging, peels and detox treatments', 'Smile', 3)
    ON CONFLICT (organization_id, name) DO UPDATE SET description = EXCLUDED.description
    RETURNING id INTO v_cat_skin;

    INSERT INTO service_categories (organization_id, name, description, icon, sort_order)
    VALUES 
        (v_org_id, 'Nails & Pedicure Lounge', 'Gel extensions, luxury pedicures, chrome art and hand therapy', 'Heart', 4)
    ON CONFLICT (organization_id, name) DO UPDATE SET description = EXCLUDED.description
    RETURNING id INTO v_cat_nail;

    INSERT INTO service_categories (organization_id, name, description, icon, sort_order)
    VALUES 
        (v_org_id, 'Bridal & Royal Makeovers', 'Bridal makeup, couture hair design and pre-wedding rituals', 'Crown', 5)
    ON CONFLICT (organization_id, name) DO UPDATE SET description = EXCLUDED.description
    RETURNING id INTO v_cat_bridal;

    -- 2. Insert Services (Org Scope)
    INSERT INTO services (organization_id, category_id, name, description, default_duration_min, default_price, image_urls, requires_patch_test, repeat_interval_days, sort_order)
    VALUES (
        v_org_id,
        v_cat_hair,
        'Signature Precision Cut & Blowout',
        'Consultation, clarifying hair bath, customized precision cut, and salon signature volume blowout.',
        45,
        1200.00,
        '["https://images.unsplash.com/photo-1562322140-8baeececf3df?w=800&auto=format&fit=crop&q=80"]'::jsonb,
        false,
        30,
        1
    )
    ON CONFLICT DO NOTHING
    RETURNING id INTO v_srv_haircut;

    IF v_srv_haircut IS NULL THEN
        SELECT id INTO v_srv_haircut FROM services WHERE organization_id = v_org_id AND name = 'Signature Precision Cut & Blowout';
    END IF;

    INSERT INTO services (organization_id, category_id, name, description, default_duration_min, default_price, image_urls, requires_patch_test, repeat_interval_days, sort_order)
    VALUES (
        v_org_id,
        v_cat_color,
        'Custom French Balayage & Gloss',
        'Hand-painted dimensional contouring with tone glossing and Olaplex bond repair infusion.',
        150,
        4500.00,
        '["https://images.unsplash.com/photo-1522337360788-8b13dee7a37e?w=800&auto=format&fit=crop&q=80"]'::jsonb,
        true,
        60,
        2
    )
    ON CONFLICT DO NOTHING
    RETURNING id INTO v_srv_balayage;

    IF v_srv_balayage IS NULL THEN
        SELECT id INTO v_srv_balayage FROM services WHERE organization_id = v_org_id AND name = 'Custom French Balayage & Gloss';
    END IF;

    INSERT INTO services (organization_id, category_id, name, description, default_duration_min, default_price, image_urls, requires_patch_test, repeat_interval_days, sort_order)
    VALUES (
        v_org_id,
        v_cat_skin,
        'HydraFacial Elite Deep Radiance',
        'Vortex exfoliation, gentle vacuum pore extraction, antioxidant infusion and LED red light therapy.',
        60,
        3200.00,
        '["https://images.unsplash.com/photo-1570172619644-dfd03ed5d881?w=800&auto=format&fit=crop&q=80"]'::jsonb,
        false,
        30,
        3
    )
    ON CONFLICT DO NOTHING
    RETURNING id INTO v_srv_hydra;

    IF v_srv_hydra IS NULL THEN
        SELECT id INTO v_srv_hydra FROM services WHERE organization_id = v_org_id AND name = 'HydraFacial Elite Deep Radiance';
    END IF;

    INSERT INTO services (organization_id, category_id, name, description, default_duration_min, default_price, image_urls, requires_patch_test, repeat_interval_days, sort_order)
    VALUES (
        v_org_id,
        v_cat_nail,
        'Luxury Russian Gel Manicure',
        'E-file precision cuticle care, strengthening builder base, vegan gel color and warm butter hand massage.',
        45,
        1500.00,
        '["https://images.unsplash.com/photo-1632345031435-8727f6897d53?w=800&auto=format&fit=crop&q=80"]'::jsonb,
        false,
        21,
        4
    )
    ON CONFLICT DO NOTHING
    RETURNING id INTO v_srv_manicure;

    IF v_srv_manicure IS NULL THEN
        SELECT id INTO v_srv_manicure FROM services WHERE organization_id = v_org_id AND name = 'Luxury Russian Gel Manicure';
    END IF;

    INSERT INTO services (organization_id, category_id, name, description, default_duration_min, default_price, image_urls, requires_patch_test, repeat_interval_days, sort_order)
    VALUES (
        v_org_id,
        v_cat_bridal,
        'Royal Couture Bridal Day Ritual',
        'HD airbrush bridal makeup, jewelry setting, couture dupatta draping, and luxury floral hair styling.',
        180,
        12000.00,
        '["https://images.unsplash.com/photo-1487412720507-e7ab37603c6f?w=800&auto=format&fit=crop&q=80"]'::jsonb,
        true,
        NULL,
        5
    )
    ON CONFLICT DO NOTHING
    RETURNING id INTO v_srv_bridal;

    IF v_srv_bridal IS NULL THEN
        SELECT id INTO v_srv_bridal FROM services WHERE organization_id = v_org_id AND name = 'Royal Couture Bridal Day Ritual';
    END IF;

    -- 3. Enable all services for Flagship Branch with default pricing & buffer
    IF v_branch_id IS NOT NULL THEN
        INSERT INTO branch_services (branch_id, service_id, duration_min, buffer_before_min, buffer_after_min, base_price, advance_type, advance_value, is_active)
        VALUES 
            (v_branch_id, v_srv_haircut, 45, 0, 10, 1200.00, 'none', 0.00, true),
            (v_branch_id, v_srv_balayage, 150, 0, 15, 4500.00, 'percent', 20.00, true),
            (v_branch_id, v_srv_hydra, 60, 5, 10, 3200.00, 'fixed', 500.00, true),
            (v_branch_id, v_srv_manicure, 45, 0, 5, 1500.00, 'none', 0.00, true),
            (v_branch_id, v_srv_bridal, 180, 15, 30, 12000.00, 'percent', 50.00, true)
        ON CONFLICT (branch_id, service_id) DO NOTHING;
    END IF;

END $$;
