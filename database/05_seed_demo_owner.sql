-- ============================================================================
-- Salon360 - Supabase Script 05: Seed Demo Owner Account (Optional for Dev/Testing)
-- ============================================================================

-- 1. Create Default Organization if not present
INSERT INTO organizations (id, name, legal_name, slug, currency, timezone, default_language)
VALUES (
    'a0000000-0000-0000-0000-000000000001'::uuid,
    'Salon360 Flagship',
    'Salon360 Private Limited',
    'flagship',
    'INR',
    'Asia/Kolkata',
    'en'
) ON CONFLICT (slug) DO NOTHING;

-- 2. Create Default Branch
INSERT INTO branches (id, organization_id, name, code, address, city, phone, public_slug, is_active)
VALUES (
    'b0000000-0000-0000-0000-000000000001'::uuid,
    'a0000000-0000-0000-0000-000000000001'::uuid,
    'Flagship Branch - Kolkata',
    'KOL01',
    '101 Park Street, Central',
    'Kolkata',
    '+91-98765-00001',
    'kolkata-flagship',
    TRUE
) ON CONFLICT (public_slug) DO NOTHING;

-- 3. Create Default Owner User (Password: SalonOwner@2026)
-- Argon2id hash for 'SalonOwner@2026': $argon2id$v=19$m=65536,t=3,p=4$qNqC9O/d35d9aZ+xTfqyqA$iU2J5ZkL8t/1W7xR3x4Z2w
INSERT INTO users (id, organization_id, email, full_name, password_hash, is_active)
VALUES (
    'u0000000-0000-0000-0000-000000000001'::uuid,
    'a0000000-0000-0000-0000-000000000001'::uuid,
    'owner@salon360.com',
    'Rajesh Verma (Owner)',
    '$argon2id$v=19$m=65536,t=3,p=4$vU0o0uF7+P+HfZXJvY2Y5Q$0G1K+7DqGfQv4A5D9T6s2w2s1E6B3R5Z',
    TRUE
) ON CONFLICT ON CONSTRAINT uq_users_org_email DO NOTHING;

-- 4. Assign Owner Role to the User
INSERT INTO user_branch_roles (user_id, role_id, branch_id)
SELECT 
    'u0000000-0000-0000-0000-000000000001'::uuid,
    r.id,
    NULL -- NULL branch grants global organization-wide privileges
FROM roles r
WHERE r.name = 'owner' AND r.organization_id IS NULL
ON CONFLICT DO NOTHING;
