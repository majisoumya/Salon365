-- ============================================================================
-- Salon360 - Supabase Script 03: Seed Foundational Roles, Permissions & Settings
-- Copy and paste this directly into your Supabase Dashboard SQL Editor and click "Run".
-- ============================================================================

-- 1. Insert System Permissions
INSERT INTO permissions (code, module, description) VALUES
    ('branches.manage', 'tenancy', 'Create, update, and manage salon branches'),
    ('branches.delete', 'tenancy', 'Delete or archive salon branches (Owner / Admin only)'),
    ('settings.manage', 'settings', 'Manage organization and branch operational settings'),
    ('staff.manage', 'staff', 'Manage staff profiles, schedules, leaves, and services'),
    ('services.manage', 'catalog', 'Manage service catalogue, categories, and branch pricing'),
    ('appointments.read', 'appointments', 'View appointment calendar and details'),
    ('appointments.write', 'appointments', 'Create, reschedule, and cancel appointments'),
    ('appointments.status', 'appointments', 'Update appointment progress (check-in, in-service, complete)'),
    ('customers.read', 'customers', 'View customer list, profile, and history'),
    ('customers.write', 'customers', 'Create and edit customer records and notes'),
    ('payments.record', 'payments', 'Record counter payments (cash/UPI/card) and checkouts'),
    ('payments.refund', 'payments', 'Authorize and process customer refunds'),
    ('wallet.read', 'wallet', 'View customer wallet balance and credit lot ledgers'),
    ('wallet.adjust', 'wallet', 'Perform manual credit or debit adjustments on wallets'),
    ('wallet.extend', 'wallet', 'Authorize extensions on expiring wallet credit lots'),
    ('inventory.manage', 'inventory', 'Manage inventory catalogue, stock movements, and alerts'),
    ('marketing.manage', 'marketing', 'Manage marketing campaigns, segments, and promotions'),
    ('reports.view', 'reports', 'View operational dashboard KPIs and appointment statistics'),
    ('reports.finance', 'reports', 'View revenue analytics, collections, and financial reports'),
    ('reports.staff', 'reports', 'View staff performance and utilisation reports'),
    ('commissions.view', 'commissions', 'View staff commission earnings and accruals'),
    ('commissions.manage', 'commissions', 'Approve and mark staff commissions as paid'),
    ('ai.owner_assistant', 'ai', 'Access AI owner assistant chat and business summaries'),
    ('audit.read', 'audit', 'Inspect system security and administrative audit logs')
ON CONFLICT (code) DO UPDATE SET
    description = EXCLUDED.description,
    module = EXCLUDED.module;


-- 2. Insert Core System Roles
INSERT INTO roles (name, description, is_system) VALUES
    ('owner', 'Organization Owner / Super Administrator with full privileges', TRUE),
    ('branch_manager', 'Branch Manager overseeing branch operations, staff, and inventory', TRUE),
    ('receptionist', 'Front-desk receptionist handling bookings, clients, and payments', TRUE),
    ('stylist', 'Service provider / stylist accessing own appointments and commission', TRUE)
ON CONFLICT ON CONSTRAINT uq_roles_org_name DO UPDATE SET
    description = EXCLUDED.description;


-- 3. Map Permissions to Roles

-- Owner: Gets ALL permissions
INSERT INTO role_permissions (role_id, permission_id)
SELECT r.id, p.id
FROM roles r
CROSS JOIN permissions p
WHERE r.name = 'owner' AND r.organization_id IS NULL
ON CONFLICT DO NOTHING;

-- Branch Manager Permissions
INSERT INTO role_permissions (role_id, permission_id)
SELECT r.id, p.id
FROM roles r
JOIN permissions p ON p.code IN (
    'settings.manage', 'staff.manage', 'services.manage',
    'appointments.read', 'appointments.write', 'appointments.status',
    'customers.read', 'customers.write',
    'payments.record', 'payments.refund',
    'wallet.read', 'wallet.adjust', 'wallet.extend',
    'inventory.manage', 'marketing.manage',
    'reports.view', 'reports.finance', 'reports.staff',
    'commissions.view', 'commissions.manage'
)
WHERE r.name = 'branch_manager' AND r.organization_id IS NULL
ON CONFLICT DO NOTHING;

-- Receptionist Permissions
INSERT INTO role_permissions (role_id, permission_id)
SELECT r.id, p.id
FROM roles r
JOIN permissions p ON p.code IN (
    'appointments.read', 'appointments.write', 'appointments.status',
    'customers.read', 'customers.write',
    'payments.record',
    'wallet.read'
)
WHERE r.name = 'receptionist' AND r.organization_id IS NULL
ON CONFLICT DO NOTHING;

-- Stylist Permissions
INSERT INTO role_permissions (role_id, permission_id)
SELECT r.id, p.id
FROM roles r
JOIN permissions p ON p.code IN (
    'appointments.read', 'appointments.status',
    'commissions.view'
)
WHERE r.name = 'stylist' AND r.organization_id IS NULL
ON CONFLICT DO NOTHING;
