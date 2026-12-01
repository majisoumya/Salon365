-- ============================================================================
-- Salon360 - Supabase Script 06: Expanded Roles, Permissions & Identity Scoping
-- Copy and paste this directly into your Supabase Dashboard SQL Editor if desired.
-- ============================================================================

-- 1. Insert Additional System Permissions
INSERT INTO permissions (code, module, description) VALUES
    ('users.manage', 'identity', 'Create, view, and manage staff users and branch role assignments'),
    ('roles.manage', 'identity', 'View and modify role permission matrices and definitions'),
    ('payments.read', 'payments', 'View payment transaction logs, invoices, and register summaries'),
    ('wallet.read', 'wallet', 'View customer wallets, credit lots, and cancellation outcomes'),
    ('wallet.adjust', 'wallet', 'Grant goodwill credits or manual debit adjustments to customer wallets'),
    ('wallet.extend', 'wallet', 'Extend expiration dates of customer wallet credit lots'),
    ('conversations.read', 'inbox', 'Read customer WhatsApp conversations and chat history'),
    ('conversations.write', 'inbox', 'Send messages and reply to customers in live WhatsApp chat')
ON CONFLICT (code) DO UPDATE SET
    description = EXCLUDED.description,
    module = EXCLUDED.module;

-- 2. Partial Unique Index to prevent duplicate system roles
CREATE UNIQUE INDEX IF NOT EXISTS uq_roles_system_name ON roles (name) WHERE organization_id IS NULL;

-- 3. Ensure Core System Roles Exist
INSERT INTO roles (name, description, is_system) VALUES
    ('owner', 'Organization Owner / Super Administrator with full privileges', TRUE),
    ('branch_manager', 'Branch Manager overseeing branch operations, staff, and inventory', TRUE),
    ('receptionist', 'Front-desk receptionist handling bookings, clients, and payments', TRUE),
    ('stylist', 'Service provider / stylist accessing own appointments and commission', TRUE)
ON CONFLICT (name) WHERE organization_id IS NULL DO UPDATE SET
    description = EXCLUDED.description;

-- 4. Update Role Permissions Mapping

-- Owner: Gets ALL permissions (org-wide)
INSERT INTO role_permissions (role_id, permission_id)
SELECT r.id, p.id
FROM roles r
CROSS JOIN permissions p
WHERE r.name = 'owner' AND r.organization_id IS NULL
ON CONFLICT DO NOTHING;

-- Branch Manager: Add new management, payment read, and inbox permissions
INSERT INTO role_permissions (role_id, permission_id)
SELECT r.id, p.id
FROM roles r
JOIN permissions p ON p.code IN (
    'users.manage',
    'payments.read',
    'conversations.read',
    'conversations.write'
)
WHERE r.name = 'branch_manager' AND r.organization_id IS NULL
ON CONFLICT DO NOTHING;

-- Receptionist: Add payment read and inbox conversation permissions
INSERT INTO role_permissions (role_id, permission_id)
SELECT r.id, p.id
FROM roles r
JOIN permissions p ON p.code IN (
    'payments.read',
    'conversations.read',
    'conversations.write'
)
WHERE r.name = 'receptionist' AND r.organization_id IS NULL
ON CONFLICT DO NOTHING;

-- Stylist: Restricted to appointments.read, appointments.status, commissions.view
