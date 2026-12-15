-- ============================================================================
-- Salon360 - Script 12: Central Permission Registry & User Overrides
-- Safe, idempotent migration/seed. Never overwrites custom role permissions.
-- ============================================================================

-- 1. Upsert all 30 verified system permissions
INSERT INTO permissions (code, module, description) VALUES
    ('branches.manage', 'tenancy', 'Create, update, and manage salon branches'),
    ('branches.delete', 'tenancy', 'Delete or archive salon branches (Owner / Admin only)'),
    ('settings.manage', 'settings', 'Manage organization and branch operational settings'),
    ('users.manage', 'identity', 'Create, view, and manage staff users and branch role assignments'),
    ('roles.manage', 'identity', 'View and modify role permission matrices and definitions'),
    ('staff.manage', 'staff', 'Manage staff profiles, schedules, leaves, and services'),
    ('services.manage', 'catalog', 'Manage service catalogue, categories, and branch pricing'),
    ('appointments.read', 'appointments', 'View appointment calendar and details'),
    ('appointments.write', 'appointments', 'Create, reschedule, and cancel appointments'),
    ('appointments.status', 'appointments', 'Update appointment progress (check-in, in-service, complete)'),
    ('customers.read', 'customers', 'View customer list, profile, and history'),
    ('customers.write', 'customers', 'Create and edit customer records and notes'),
    ('payments.read', 'payments', 'View payment transaction logs, invoices, and register summaries'),
    ('payments.record', 'payments', 'Record counter payments (cash/UPI/card) and checkouts'),
    ('payments.refund', 'payments', 'Authorize and process customer refunds'),
    ('wallet.read', 'wallet', 'View customer wallets, credit lots, and cancellation outcomes'),
    ('wallet.adjust', 'wallet', 'Grant goodwill credits or manual debit adjustments to customer wallets'),
    ('wallet.extend', 'wallet', 'Extend expiration dates of customer wallet credit lots'),
    ('conversations.read', 'inbox', 'Read customer WhatsApp conversations and chat history'),
    ('conversations.write', 'inbox', 'Send messages and reply to customers in live WhatsApp chat'),
    ('inventory.manage', 'inventory', 'Manage inventory catalogue, stock movements, and alerts'),
    ('marketing.manage', 'marketing', 'Manage marketing campaigns, segments, and promotions'),
    ('marketing.approve', 'marketing', 'Approve and authorize bulk marketing campaigns and promotional offers'),
    ('reports.view', 'reports', 'View operational dashboard KPIs and appointment statistics'),
    ('reports.finance', 'reports', 'View revenue analytics, collections, and financial reports'),
    ('reports.staff', 'reports', 'View staff performance and utilisation reports'),
    ('commissions.view', 'commissions', 'View staff commission earnings and accruals'),
    ('commissions.manage', 'commissions', 'Approve and mark staff commissions as paid'),
    ('ai.owner_assistant', 'ai', 'Access AI owner assistant chat and business summaries'),
    ('audit.read', 'audit', 'Inspect system security and administrative audit logs')
ON CONFLICT (code) DO UPDATE SET
    module = EXCLUDED.module,
    description = EXCLUDED.description;

-- 2. Ensure Owner system role holds all 30 permissions
INSERT INTO role_permissions (role_id, permission_id)
SELECT r.id, p.id
FROM roles r
CROSS JOIN permissions p
WHERE r.name = 'owner' AND r.is_system = TRUE
ON CONFLICT DO NOTHING;

-- 3. Create user_permissions table for explicit allow/deny overrides
CREATE TABLE IF NOT EXISTS user_permissions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    permission_id UUID NOT NULL REFERENCES permissions(id) ON DELETE CASCADE,
    branch_id UUID NULL REFERENCES branches(id) ON DELETE CASCADE,
    effect VARCHAR(10) NOT NULL DEFAULT 'deny' CHECK (effect IN ('allow', 'deny')),
    reason VARCHAR(255) NULL,
    created_by_user_id UUID NULL REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_user_permission_branch UNIQUE (user_id, permission_id, branch_id)
);

CREATE INDEX IF NOT EXISTS ix_user_permissions_user_id ON user_permissions(user_id);
CREATE INDEX IF NOT EXISTS ix_user_permissions_branch_id ON user_permissions(branch_id);
