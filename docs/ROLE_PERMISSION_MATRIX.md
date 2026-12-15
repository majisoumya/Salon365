# Salon360 — Centralized Role & Permission Matrix

**Authoritative Registry:** `backend/app/core/permissions.py`  
**Migration / Seed:** `database/12_rbac_central_registry_and_overrides.sql`, `backend/scripts/sync_rbac_registry.py`

---

## 1. Baseline Role Counts (Verified)

| System Role | Protected | Scope | Permission Count | Owner-Only Keys |
|---|---|---|---|---|
| `owner` | Yes (`PROTECTED_ROLE`, wildcard `*`) | Organization-wide (`branch_id = NULL`) | **30** | All 6 (`branches.manage`, `branches.delete`, `roles.manage`, `marketing.approve`, `ai.owner_assistant`, `audit.read`) |
| `branch_manager` | System role (customizable by Owner, non-owner keys only) | Branch-scoped | **24** | 0 |
| `receptionist` | System role (customizable by Owner, non-owner keys only) | Branch-scoped | **10** | 0 |
| `stylist` | System role (customizable by Owner, non-owner keys only) | Branch-scoped | **3** | 0 |

---

## 2. Complete Role-Permission Matrix (30 Keys)

| # | Permission Key | Module | Description | Owner-Only | Owner (30) | Branch Manager (24) | Receptionist (10) | Stylist (3) |
|---|---|---|---|---|---|---|---|---|
| 1 | `branches.manage` | `tenancy` | Create, update, and manage salon branches | Yes | Yes | — | — | — |
| 2 | `branches.delete` | `tenancy` | Delete or archive salon branches (Owner / Admin only) | Yes | Yes | — | — | — |
| 3 | `settings.manage` | `settings` | Manage organization and branch operational settings | — | Yes | Yes | — | — |
| 4 | `users.manage` | `identity` | Create, view, and manage staff users and branch role assignments | — | Yes | Yes | — | — |
| 5 | `roles.manage` | `identity` | View and modify role permission matrices and definitions | Yes | Yes | — | — | — |
| 6 | `staff.manage` | `staff` | Manage staff profiles, schedules, leaves, and services | — | Yes | Yes | — | — |
| 7 | `services.manage` | `catalog` | Manage service catalogue, categories, and branch pricing | — | Yes | Yes | — | — |
| 8 | `appointments.read` | `appointments` | View appointment calendar and details | — | Yes | Yes | Yes | Yes |
| 9 | `appointments.write` | `appointments` | Create, reschedule, and cancel appointments | — | Yes | Yes | Yes | — |
| 10 | `appointments.status` | `appointments` | Update appointment progress (check-in, in-service, complete) | — | Yes | Yes | Yes | Yes |
| 11 | `customers.read` | `customers` | View customer list, profile, and history | — | Yes | Yes | Yes | — |
| 12 | `customers.write` | `customers` | Create and edit customer records and notes | — | Yes | Yes | Yes | — |
| 13 | `payments.read` | `payments` | View payment transaction logs, invoices, and register summaries | — | Yes | Yes | Yes | — |
| 14 | `payments.record` | `payments` | Record counter payments (cash/UPI/card) and checkouts | — | Yes | Yes | Yes | — |
| 15 | `payments.refund` | `payments` | Authorize and process customer refunds | — | Yes | Yes | — | — |
| 16 | `wallet.read` | `wallet` | View customer wallets, credit lots, and cancellation outcomes | — | Yes | Yes | Yes | — |
| 17 | `wallet.adjust` | `wallet` | Grant goodwill credits or manual debit adjustments to customer wallets | — | Yes | Yes | — | — |
| 18 | `wallet.extend` | `wallet` | Extend expiration dates of customer wallet credit lots | — | Yes | Yes | — | — |
| 19 | `conversations.read` | `inbox` | Read customer WhatsApp conversations and chat history | — | Yes | Yes | Yes | — |
| 20 | `conversations.write` | `inbox` | Send messages and reply to customers in live WhatsApp chat | — | Yes | Yes | Yes | — |
| 21 | `inventory.manage` | `inventory` | Manage inventory catalogue, stock movements, and alerts | — | Yes | Yes | — | — |
| 22 | `marketing.manage` | `marketing` | Manage marketing campaigns, segments, and promotions | — | Yes | Yes | — | — |
| 23 | `marketing.approve` | `marketing` | Approve and authorize bulk marketing campaigns and promotional offers | Yes | Yes | — | — | — |
| 24 | `reports.view` | `reports` | View operational dashboard KPIs and appointment statistics | — | Yes | Yes | — | — |
| 25 | `reports.finance` | `reports` | View revenue analytics, collections, and financial reports | — | Yes | Yes | — | — |
| 26 | `reports.staff` | `reports` | View staff performance and utilisation reports | — | Yes | Yes | — | — |
| 27 | `commissions.view` | `commissions` | View staff commission earnings and accruals | — | Yes | Yes | — | Yes |
| 28 | `commissions.manage` | `commissions` | Approve and mark staff commissions as paid | — | Yes | Yes | — | — |
| 29 | `ai.owner_assistant` | `ai` | Access AI owner assistant chat and business summaries | Yes | Yes | — | — | — |
| 30 | `audit.read` | `audit` | Inspect system security and administrative audit logs | Yes | Yes | — | — | — |

---

## 3. Effective Permission Resolution & Deny Precedence

Effective permissions are computed in `AuthService._build_user_summary` (`backend/app/services/auth_service.py`) and evaluated in `UserSummary.has_permission(code, branch_id)` (`backend/app/schemas/auth.py`):

1. **Default-Deny:** Unassigned users (`roles = []`) and unregistered permission keys are always denied.
2. **Explicit Deny Precedence (`user_permissions.effect = 'deny'`):**
   - An org-wide deny (`branch_id = NULL`) or matching branch-scoped deny (`branch_id = target`) **always** overrides both role grants and Owner wildcard (`*`).
3. **Role Grants + Allow Overrides (`user_permissions.effect = 'allow'`):**
   - Granted when not denied by step 2.

---

## 4. Branch Scope Combination Rules

- `user_branch_roles` binds `(user_id, role_id, branch_id)`:
  - `branch_id = NULL` grants org-wide access for that role across all organization branches.
  - `branch_id = <UUID>` restricts that role's permissions strictly to `<UUID>`.
- `require_permission(code)` (`backend/app/core/deps.py`) extracts branch IDs from path params (`branch_id`, `b`), query param (`branch_id`), and `X-Branch-ID` header, verifying `current_user.has_permission(code, branch_id=target_branch_id)` for every branch ID present.

---

## 5. Customizable Non-System Roles & Protection Rules

- **Owner Protection:** `PUT /api/v1/roles/{role_id}/permissions`, `POST /api/v1/roles`, and `DELETE /api/v1/roles/{role_id}` all require `require_owner`. Attempting to modify `owner` permissions or delete any `is_system=True` role fails with `400 PROTECTED_ROLE`.
- **Registry Validation:** Unknown permission keys fail with `400 UNKNOWN_PERMISSION`; assigning any of the 6 `OWNER_ONLY_PERMISSIONS` to a non-owner/custom role fails with `400 OWNER_ONLY_PERMISSION_RESTRICTED`.

---

## 6. Safe Migration & Seed Process

1. Apply `database/12_rbac_central_registry_and_overrides.sql` (upserts the 30 permissions, creates `user_permissions`, ensures `owner` holds all 30 without touching existing custom role mappings).
2. Or run `python backend/scripts/sync_rbac_registry.py` to sync the 30 registry keys + `user_permissions` table and print any drift vs the 30/24/10/3 baseline (pass `--reconcile` only after review to add missing baseline grants without stripping custom grants).

---

## 7. Automatic Permission Refresh & Cache Invalidation Architecture

When the Owner updates a role's permissions, creates/deletes a branch-role assignment, toggles an employee's `is_active` status, or sets/removes a per-user `allow`/`deny` override, changes take effect without requiring the affected user to log out:

1. **Permission Version Tracking (`backend/app/core/permissions.py`):**
   - `get_permission_version(organization_id, user_id)` returns a composite version string `"{org_v}.{user_v}"`.
   - Role permission mutations call `bump_org_permission_version(organization_id)` and invalidate `rbac:` / `auth:` cache keys.
   - User-specific mutations (branch-role assignment/removal, status toggle, user permission overrides) call `bump_user_permission_version(user_id)` and invalidate `rbac:` / `auth:profile:{user_id}` cache keys.
2. **Backend Enforcement & Propagation (`backend/app/core/deps.py`, `backend/app/main.py`, `backend/app/api/v1/auth.py`):**
   - Every authenticated request resolves effective permissions fresh (or from invalidated `rbac:` cache) and sets `request.state.permission_version`.
   - `RequestIdMiddleware` emits the `X-Permission-Version` header on API responses.
   - `GET /api/v1/auth/permission-version` provides a lightweight endpoint returning `{"permission_version": "...", "is_active": ...}`.
   - Suspending/deactivating a user (`PATCH /api/v1/users/{id}/status`) immediately revokes all active `RefreshToken` rows and blocks `get_current_user` with `401`.
3. **Active & Offline Portal Synchronization (`packages/portal-shared`):**
   - `apiFetch` compares incoming `X-Permission-Version` response headers against the current user's `permission_version`; any mismatch triggers `syncCurrentUser()` (`GET /api/v1/auth/me`) to update `user.permissions` (sidebar navigation, route guards, and action buttons) immediately.
   - `PortalAuthProvider` also checks `GET /api/v1/auth/permission-version` on a 15-second background interval, on window `focus`, and on `visibilitychange`, logging the user out immediately if `is_active` becomes `false`.
   - Offline users automatically receive their updated permissions and status on their next authenticated request or portal reload.
