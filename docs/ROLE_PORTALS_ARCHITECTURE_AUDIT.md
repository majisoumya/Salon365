# Salon360 — Role Portals & RBAC Architecture Audit

**Audit Date:** 2026-12-12  
**Mode:** Strictly **AUDIT-ONLY** (zero application code, folders, or database state modified).  
**Sources Inspected:** Repository structure, `frontend-admin/`, `frontend/`, `backend/`, `database/`, `infra/`, `IMPLEMENTATION_PLAN (1).md`, `docs/FULL_SYSTEM_FUNCTIONAL_AUDIT.md`, `docs/FINAL_SYSTEM_QA_REPORT.md`, `docs/QA_AND_SECURITY_REPORT.md`.

---

## 1. Repository, Apps, Backend, Database & Deployment Inventory

| Layer | Location | Details |
|---|---|---|
| **Customer Web Portal** | `frontend/` | Next.js `14.2.25` (App Router, port `3000`), `salon360-frontend`. Routes: `/`, `/book`, `/b/[branchSlug]/book`, `/account`, `/payments/checkout`. |
| **Owner / Staff Admin Portal** | `frontend-admin/` | Next.js `14.2.25` (App Router, port `3001`), `salon360-admin-frontend`. **Currently named `frontend-admin` (no `frontend-owner` directory exists).** |
| **Backend API** | `backend/` | FastAPI + SQLAlchemy 2.0 Async (`postgresql+asyncpg`), 228+ routes under `/api/v1` (`backend/app/api/v1/router.py`), Celery workers (`backend/app/workers/`), Alembic (`backend/migrations/versions/0001_foundational_tenancy_and_identity.py`) + idempotent `backend/scripts/init_*_tables.py` scripts. |
| **Database & SQL Seeds** | `database/` | 11 SQL scripts (`01_extensions_and_helpers.sql` through `11_appointments_and_scheduling.sql`). |
| **Shared Packages** | **None** | No monorepo workspace (`packages/` or `pnpm`/`turbo`) exists. `frontend/components/ui/*` and `frontend-admin/components/ui/*` are duplicated across the two Next.js apps. |
| **Authentication** | `backend/app/api/v1/auth.py`, `backend/app/core/deps.py`, `frontend-admin/lib/auth-context.tsx` | Staff JWT access token (15m TTL) in memory + HttpOnly refresh token cookie (`refresh_tokens` table with rotation). Customer portal uses a separate `salon360_customer_token` cookie & JWT (`customer_portal.py`). |
| **API Clients** | Native `fetch` | No centralized typed SDK/OpenAPI client; each page calls `fetch(\`${API_BASE_URL}/...\`)` directly or via `BranchContext.fetchWithBranch` (`X-Branch-ID` header + `Authorization: Bearer <token>`). |
| **Deployment Config** | `docker-compose.yml`, `infra/docker/docker-compose.dev.yml`, `Makefile` | Root compose delegates to `infra/docker/docker-compose.dev.yml` defining `postgres:16-alpine` (`5432`), `redis:7-alpine` (`6379`), `api` (`8000`), `web` (`3000`), `admin_web` (`3001`). No production Kubernetes/Nginx/Caddy manifest is present. |

---

## 2. Owner Portal Identification & Route/Component Map

- **Confirmed Name:** `frontend-admin/` (there is no `frontend-owner/` folder).
- **Root Layout & Providers:** `frontend-admin/app/layout.tsx` -> `AuthProvider` -> `BranchProvider` -> `AdminThemeProvider` -> `ToastProvider`.
- **Navigation Shell:** `frontend-admin/components/layout/dashboard-shell.tsx` wraps all `(dashboard)` routes, filtering `NAV_ITEMS` via `hasPermission(item.permission)` and `isOwner`.

### All `frontend-admin` Routes & RBAC Checks

| Route | File (`frontend-admin/app/...`) | Frontend RBAC Check | Key Backend APIs Called |
|---|---|---|---|
| `/` | `app/page.tsx` | None (redirects) | — |
| `/login` | `(auth)/login/page.tsx` | Public | `/auth/login`, `/auth/forgot-password`, `/auth/reset-password` |
| `/dashboard` | `(dashboard)/dashboard/page.tsx` | None (any logged-in staff) | `/dashboard/summary`, `/reports/overview`, `/reports/wallet-liability` |
| `/branches` | `(dashboard)/branches/page.tsx` | `isOwner`, `branches.manage`, `branches.delete` | `/branches*`, `/cancellations/policy`, `/whatsapp/*`, `/ai/receptionist/turn` |
| `/appointments` | `(dashboard)/appointments/page.tsx` | Nav: `appointments.read` (no in-page gate) | `/appointments*`, `/cancellations/*`, `/branches/*/services`, `/branches/*/staff`, `/customers*`, `/appointment-services/*/consumption` |
| `/customers` | `(dashboard)/customers/page.tsx` | `customers.read`, `customers.write` | `/customers*`, `/staff?limit=100` |
| `/services` | `(dashboard)/services/page.tsx` | `isOwner`, `services.manage` | `/services*`, `/service-categories`, `/branches/*/services*`, `/pricing/rules*`, `/public/branches/*/catalog` |
| `/staff` | `(dashboard)/staff/page.tsx` | `isOwner`, `staff.manage` | `/staff*`, `/branches/*/staff`, `/branches/*/services`, `/public/branches/*/staff` |
| `/commissions` | `(dashboard)/commissions/page.tsx` | Nav: `commissions.view` (no in-page gate) | `/commissions*`, `/commission-rules*`, `/reports/staff-performance`, `/services` |
| `/payments` | `(dashboard)/payments/page.tsx` | `isOwner`, `payments.read`, `payments.record`, `appointments.write` | `/payments*`, `/appointments` |
| `/wallets` | `(dashboard)/wallets/page.tsx` | `isOwner`, `wallet.read`, `wallet.adjust`, `wallet.extend` | `/wallets/*`, `/cancellations/history`, `/customers` |
| `/inbox` | `(dashboard)/inbox/page.tsx` | Nav: `conversations.read` (no in-page gate) | `/branches/*/conversations`, `/conversations/*`, `/whatsapp/*`, `/ai/*`, `/notifications*` |
| `/marketing` | `(dashboard)/marketing/page.tsx` | Nav: `marketing.manage` (no in-page gate) | `/marketing/*`, `/branches/*/services` |
| `/loyalty` | `(dashboard)/loyalty/page.tsx` | `appointments.write`, `marketing.manage`, `payments.record` | `/loyalty/*`, `/customers/*/loyalty|memberships|packages|referrals` |
| `/inventory` | `(dashboard)/inventory/page.tsx` | Nav: `inventory.manage` (no in-page gate) | `/branches/*/products`, `/products/*`, `/branches/*/inventory/*`, `/branch-services/*/products*` |
| `/reports` | `(dashboard)/reports/page.tsx` | Nav: `reports.view` (no in-page gate) | `/reports/*`, `/branches/*/staff` |
| `/assistant` | `(dashboard)/assistant/page.tsx` | `isOwner` (Nav: `ownerOnly` + `ai.owner_assistant`) | `/ai/assistant/*`, `/ai/logs` |
| `/roles` | `(dashboard)/roles/page.tsx` | `isOwner` (Nav: `roles.manage`) | `/roles`, `/permissions`, `/roles/*/permissions`, `/audit/logs` |
| `/design-system` | `(dashboard)/design-system/page.tsx` | `roles.manage` | None (UI showcase) |

### Shared UI & Lib in `frontend-admin`
- **UI Primitives (`components/ui/`):** `badge`, `button`, `card`, `data-table`, `dialog`, `empty-state`, `error-panel`, `input`, `skeleton`, `stat-card`, `toast`.
- **Layout & Auth Components (`components/`):** `layout/dashboard-shell.tsx`, `layout/page-header.tsx`, `layout/module-placeholder.tsx`, `dashboard-navigation.tsx`, `permission-gate.tsx`, `reports/analytics-charts-grid.tsx`.
- **Lib (`lib/`):** `auth-context.tsx`, `branch-context.tsx`, `admin-cache.ts`, `theme-context.tsx`, `utils.ts`.

---

## 3. Existing User-Management & Role-Permission Screens Audit

- **Role-Permission Matrix (`/roles` — `frontend-admin/app/(dashboard)/roles/page.tsx`):**
  - Displays system/org roles (`owner`, `branch_manager`, `receptionist`, `stylist`), search & module filters, permission checkboxes grouped by module, `PUT /api/v1/roles/{role_id}/permissions` (Owner-only), and an **Audit Logs** tab (`GET /api/v1/audit/logs`).
- **User Management & Branch-Role Assignment UI — MISSING IN FRONTEND:**
  - Backend `backend/app/api/v1/users.py` exposes `GET /api/v1/users`, `POST /api/v1/users` (`users.manage`), `POST /api/v1/users/{user_id}/branch-roles` (`require_owner`), and `DELETE /api/v1/users/{user_id}/branch-roles/{assignment_id}` (`require_owner`).
  - **However, `frontend-admin` has NO `/users` page and NO UI calls to `/users` or `/users/*/branch-roles`.** Currently, creating login accounts (`users`) and assigning branch roles (`user_branch_roles`) can only be done via API/scripts, not in the Owner portal UI.

---

## 4. Database Schema & Seed Audit (`users`, `roles`, `permissions`, `branches`, `staff`)

- **`users` (`database/02_tenancy_and_identity.sql:60`):** `id`, `organization_id`, `email` (`UNIQUE (organization_id, email)`), `phone`, `password_hash`, `full_name`, `is_active`, `last_login_at`, `failed_login_count`, `locked_until`, `mfa_enabled`, `deleted_at`.
- **`roles` (`02_tenancy_and_identity.sql:89`):** `id`, `organization_id` (`NULL` for system roles), `name` (`owner`, `branch_manager`, `receptionist`, `stylist`), `description`, `is_system`.
- **`permissions` (`02_tenancy_and_identity.sql:104`):** `id`, `code` (`UNIQUE`), `module`, `description`.
- **`role_permissions` (`02_tenancy_and_identity.sql:118`):** `(role_id, permission_id)` primary key.
- **`user_branch_roles` (`02_tenancy_and_identity.sql:126`):** `id`, `user_id`, `role_id`, `branch_id` (`NULL` = org-wide; non-null = single branch), `UNIQUE (user_id, role_id, branch_id)`.
- **`user_permissions` (Per-User Overrides):** **DOES NOT EXIST** in the schema or ORM models. Permissions are resolved strictly via `user_branch_roles -> roles -> role_permissions -> permissions`.
- **`branches` (`02_tenancy_and_identity.sql:31`):** `id`, `organization_id`, `name`, `code`, `address`, `city`, `phone`, `whatsapp_phone_number_id`, `timezone`, `is_active`, `public_slug`, `deleted_at`.
- **`staff` (`backend/app/models/staff.py:25`):** `id`, `organization_id`, `branch_id` (required FK), `user_id` (nullable FK to `users.id` — a staff profile may exist without a login user, or link 1:1 to a `users` row), `display_name`, `designation`, `is_bookable`, `is_active`, `commission_rule_id`.

---

## 5. Verified Role-Permission Matrix (30 / 24 / 10 / 3)

All **30** permission keys verified across `database/03_seed_foundational_data.sql` (24 keys), `database/06_rbac_and_users_permissions.sql` (+5 keys), and `backend/scripts/init_marketing_tables.py` (+1 key):

| # | Permission Key | Module | Verified Description | Owner (30) | Branch Manager (24) | Receptionist (10) | Stylist (3) |
|---|---|---|---|---|---|---|---|
| 1 | `branches.manage` | `tenancy` | Create, update, and manage salon branches | Yes | — | — | — |
| 2 | `branches.delete` | `tenancy` | Delete or archive salon branches (Owner / Admin only) | Yes | — | — | — |
| 3 | `settings.manage` | `settings` | Manage organization and branch operational settings | Yes | Yes | — | — |
| 4 | `users.manage` | `identity` | Create, view, and manage staff users and branch role assignments | Yes | Yes | — | — |
| 5 | `roles.manage` | `identity` | View and modify role permission matrices and definitions | Yes | — | — | — |
| 6 | `staff.manage` | `staff` | Manage staff profiles, schedules, leaves, and services | Yes | Yes | — | — |
| 7 | `services.manage` | `catalog` | Manage service catalogue, categories, and branch pricing | Yes | Yes | — | — |
| 8 | `appointments.read` | `appointments` | View appointment calendar and details | Yes | Yes | Yes | Yes |
| 9 | `appointments.write` | `appointments` | Create, reschedule, and cancel appointments | Yes | Yes | Yes | — |
| 10 | `appointments.status` | `appointments` | Update appointment progress (check-in, in-service, complete) | Yes | Yes | Yes | Yes |
| 11 | `customers.read` | `customers` | View customer list, profile, and history | Yes | Yes | Yes | — |
| 12 | `customers.write` | `customers` | Create and edit customer records and notes | Yes | Yes | Yes | — |
| 13 | `payments.read` | `payments` | View payment transaction logs, invoices, and register summaries | Yes | Yes | Yes | — |
| 14 | `payments.record` | `payments` | Record counter payments (cash/UPI/card) and checkouts | Yes | Yes | Yes | — |
| 15 | `payments.refund` | `payments` | Authorize and process customer refunds | Yes | Yes | — | — |
| 16 | `wallet.read` | `wallet` | View customer wallets, credit lots, and cancellation outcomes | Yes | Yes | Yes | — |
| 17 | `wallet.adjust` | `wallet` | Grant goodwill credits or manual debit adjustments to customer wallets | Yes | Yes | — | — |
| 18 | `wallet.extend` | `wallet` | Extend expiration dates of customer wallet credit lots | Yes | Yes | — | — |
| 19 | `conversations.read` | `inbox` | Read customer WhatsApp conversations and chat history | Yes | Yes | Yes | — |
| 20 | `conversations.write` | `inbox` | Send messages and reply to customers in live WhatsApp chat | Yes | Yes | Yes | — |
| 21 | `inventory.manage` | `inventory` | Manage inventory catalogue, stock movements, and alerts | Yes | Yes | — | — |
| 22 | `marketing.manage` | `marketing` | Manage marketing campaigns, segments, and promotions | Yes | Yes | — | — |
| 23 | `marketing.approve` | `marketing` | Approve and authorize bulk marketing campaigns and promotional offers | Yes | — | — | — |
| 24 | `reports.view` | `reports` | View operational dashboard KPIs and appointment statistics | Yes | Yes | — | — |
| 25 | `reports.finance` | `reports` | View revenue analytics, collections, and financial reports | Yes | Yes | — | — |
| 26 | `reports.staff` | `reports` | View staff performance and utilisation reports | Yes | Yes | — | — |
| 27 | `commissions.view` | `commissions` | View staff commission earnings and accruals | Yes | Yes | — | Yes |
| 28 | `commissions.manage` | `commissions` | Approve and mark staff commissions as paid | Yes | Yes | — | — |
| 29 | `ai.owner_assistant` | `ai` | Access AI owner assistant chat and business summaries | Yes | — | — | — |
| 30 | `audit.read` | `audit` | Inspect system security and administrative audit logs | Yes | — | — | — |

*(Note: `Owner` also receives wildcard `"*"` in `AuthService._build_user_summary`.)*

---

## 6. Logged-In User Routing & Branch Scope Representation

- **Post-Login Routing (`frontend-admin/lib/auth-context.tsx:281`):** `login()` unconditionally executes `router.push("/dashboard")` for every role (`owner`, `branch_manager`, `receptionist`, `stylist`). There is no role-based landing redirect.
- **Session Payload (`UserSummary`):** `roles: [{ role, branch_id, permissions }]` and flattened `permissions: string[]`.
- **Branch Scope (`frontend-admin/lib/branch-context.tsx` & `backend/app/core/deps.py`):**
  - Frontend fetches `GET /api/v1/branches` (which filters to user's assigned `branch_id`s unless org-wide `branch_id=None`), stores `activeBranchId` in `localStorage` (`salon360_active_branch_id`), and `fetchWithBranch` attaches `X-Branch-ID` + `Authorization: Bearer <token>`.
  - Backend `require_permission(code)` inspects `path_params["branch_id"]`, `query_params["branch_id"]`, and `X-Branch-ID` header against `current_user.has_permission(code, branch_id)`.

---

## 7. Reusable vs Role-Specific Across the 4 Portals

| Component / Capability | Reusable Across Portals | Role-Specific |
|---|---|---|
| **Auth, Refresh Rotation, Forgot/Reset Password** | `auth-context.tsx`, `/auth/*` APIs, `/login` UI | Post-login portal redirect by role |
| **Branch Context & Theme/Toast/UI Kit** | `branch-context.tsx`, `theme-context.tsx`, `components/ui/*`, `admin-cache.ts` | Branch switcher hidden/locked when user has 1 branch |
| **Owner Portal (`owner`)** | Shell, Reports, Branches, Services, Staff, Commissions | Org-wide KPIs, `branches.manage/delete`, `roles.manage`, `marketing.approve`, `ai.owner_assistant`, `audit.read`, user-role management |
| **Branch Manager Portal (`branch_manager`)** | Appointments, Customers, Staff, Inventory, Payments, Wallets, Inbox, Reports | Single-branch scoped operational dashboard, staff shift/leave approvals, local stock & register closeout |
| **Receptionist Portal (`receptionist`)** | Appointments calendar, Customers, Payments, Inbox, Wallets (read) | Front-desk check-in/checkout workflow, walk-in quick booking, live WhatsApp reply queue (no finance reports, refunds, or catalog edits) |
| **Stylist Portal (`stylist`)** | Appointment status actions (`appointments.status`), Commission ledger (`commissions.view`) | **"My Today" schedule** (filtered to own `staff_id`), own commission earnings & payout history, own leave requests (needs self-service backend filter!) |

---

## 8. Proposed Folder & Routing Map

Recommended unified multi-portal structure inside `frontend-admin` (or extracted workspace `packages/ui` if split into separate deployments later):

```text
frontend-admin/
├── app/
│   ├── (auth)/login/                     # Shared staff login -> role-based redirect
│   ├── (owner)/owner/                    # Owner Portal (org-wide)
│   │   ├── dashboard/
│   │   ├── branches/
│   │   ├── users/                        # NEW: User & branch-role assignment UI
│   │   ├── roles/
│   │   ├── services/
│   │   ├── staff/
│   │   ├── commissions/
│   │   ├── reports/
│   │   ├── marketing/
│   │   └── assistant/
│   ├── (manager)/manager/                # Branch Manager Portal (branch-scoped)
│   │   ├── dashboard/
│   │   ├── appointments/
│   │   ├── staff/
│   │   ├── customers/
│   │   ├── inventory/
│   │   ├── payments/
│   │   ├── wallets/
│   │   ├── inbox/
│   │   └── reports/
│   ├── (receptionist)/desk/              # Receptionist Front-Desk Portal
│   │   ├── queue/                        # Today's check-ins, walk-ins, quick checkout
│   │   ├── appointments/
│   │   ├── customers/
│   │   ├── payments/
│   │   └── inbox/
│   └── (stylist)/stylist/                # Stylist Self-Service Portal
│       ├── schedule/                     # Own appointments & status updates
│       └── commissions/                  # Own commission earnings
└── components/
    ├── portals/                          # Role-specific layouts & nav configs
    └── shared/                           # Reused appointments, inbox, customer, UI primitives
```

---

## 9. Risks, Missing Foundations & Dependencies

1. **Missing User Management UI (`users.manage`):** Backend `/api/v1/users*` exists, but `frontend-admin` has no screen to create staff logins or assign `user_branch_roles`.
2. **No Stylist Self-Scoping on Backend Endpoints:** `GET /api/v1/appointments` and `GET /api/v1/commissions` check `appointments.read` / `commissions.view` at the branch level, **not** `staff.user_id == current_user.id` — meaning a Stylist could query other stylists' appointments or commissions in the same branch unless self-scoping is added.
3. **No Per-User Permission Overrides:** Only role-level permissions exist (`role_permissions`). If individual exceptions are needed later, a `user_permissions` table would be required.
4. **In-Page Route Guards Missing on 7 Admin Pages:** `appointments`, `commissions`, `dashboard`, `inbox`, `inventory`, `marketing`, and `reports` rely on sidebar link hiding (`dashboard-shell.tsx`) rather than wrapping page content in `<PermissionGate>` / `hasPermission()`.
5. **No Shared UI Package:** `frontend/` and `frontend-admin/` duplicate `components/ui/*`; splitting into separate portal apps without extracting a shared package would quadruple UI duplication.
6. **Implementation Plan Drift:** `IMPLEMENTATION_PLAN (1).md` describes 5 cooperating surfaces (`Web`, `Admin`, etc.) on one backend; `PROJECT_PROPOSAL.md` is not present in the repository.
