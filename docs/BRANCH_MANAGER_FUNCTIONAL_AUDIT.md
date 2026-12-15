# Branch Manager Portal — Complete Functional Audit

**Date:** 2026-12-13  
**Portal:** `frontend-branch-manager` (Port `3002`)  
**Shared Packages:** `@salon360/portal-shared`, `backend/app/api/v1/*`

---

## 1. Route & Module Inventory

| Route | Component / File | Required Permission | Primary Backend Endpoints | Pre-Fix Audit Status |
|---|---|---|---|---|
| `/login` | `app/(auth)/login/page.tsx` (`PortalLoginView`) | Public | `POST /auth/login`, `/auth/forgot-password`, `/auth/reset-password` | PASS |
| `/dashboard` | `app/(portal)/dashboard/page.tsx` | `reports.view`, `reports.finance`, `appointments.read`, `wallet.read` | `GET /dashboard/summary`, `/reports/overview`, `/reports/wallet-liability`, `/appointments` | PASS |
| `/appointments` | `app/(portal)/appointments/page.tsx` | `appointments.read`, `appointments.status`, `appointments.write` | `GET /appointments`, `PATCH /appointments/{id}/status`, `DELETE /appointments/{id}` | PASS |
| `/staff` | `app/(portal)/staff/page.tsx` | `staff.manage` | `GET/POST /branches/{id}/staff`, `PATCH /staff/{id}`, `GET/PUT /staff/{id}/schedule`, `GET/POST /staff/{id}/leave` | PARTIALLY WORKING |
| `/team-access` | `app/(portal)/team-access/page.tsx` | `users.manage` | `GET/POST /users`, `PATCH /users/{id}/status`, `PATCH /users/{id}/password` | PASS |
| `/customers` | `app/(portal)/customers/page.tsx` | `customers.read`, `customers.write` | `GET/POST /customers`, `PATCH /customers/{id}` | PARTIALLY WORKING |
| `/services` | `app/(portal)/services/page.tsx` | `services.manage` | `GET /branches/{id}/services`, `PUT /branches/{id}/services/{service_id}` | PARTIALLY WORKING |
| `/inventory` | `app/(portal)/inventory/page.tsx` | `inventory.manage` | `GET/POST /branches/{id}/products`, `POST /products/{id}/stock`, `PATCH /products/{id}` | PARTIALLY WORKING |
| `/settings` | `app/(portal)/settings/page.tsx` | `settings.manage` | `GET/PATCH /branches/{id}`, `GET/PUT /branches/{id}/hours`, `GET/POST/DELETE /branches/{id}/closures`, `GET/PUT /branches/{id}/settings` | NONFUNCTIONAL (Policies tab) |
| `/reports` | `app/(portal)/reports/page.tsx` | `reports.view`, `reports.finance` | `GET /reports/overview`, `GET /reports/staff-utilization` | PASS |
| `/payments` | `app/(portal)/payments/page.tsx` | `payments.read` | `GET /payments?branch_id={id}` | PASS |
| `/commissions` | `app/(portal)/commissions/page.tsx` | `commissions.view` | None (was unwired placeholder) | NOT IMPLEMENTED (UI stub) |
| `/wallets` | `app/(portal)/wallets/page.tsx` | `wallet.read` | None (was unwired placeholder) | NOT IMPLEMENTED (UI stub) |
| `/inbox` | `app/(portal)/inbox/page.tsx` | `conversations.read` | None (was unwired placeholder) | NOT IMPLEMENTED (UI stub) |
| `/marketing` | `app/(portal)/marketing/page.tsx` | `marketing.manage` | None (was unwired placeholder) | NOT IMPLEMENTED (UI stub) |

---

## 2. Identified Nonfunctional / Partially Working Features & Root Causes

1. **HIGH — Branch Operational Policies Save Fails (`settings/page.tsx`)**
   - **UI Element:** Policies tab -> `Save Branch Policies` button (`handleSavePolicies`).
   - **Root Cause:** `PUT /branches/{branchId}/settings` expects `BusinessSettingsUpdate` (`{ settings: {...} }`), but `settings/page.tsx` sent `JSON.stringify(settingsJson)` directly without the `settings` wrapper, causing `422 Unprocessable Entity`.
   - **Files:** `frontend-branch-manager/app/(portal)/settings/page.tsx`, `backend/app/api/v1/branches.py`.

2. **MEDIUM — Stale Selection State After Mutations (`staff`, `services`, `inventory`, `customers`)**
   - **Staff (`staff/page.tsx`)**: `toggleStaffActive` updated the backend via `PATCH /staff/{id}` and reloaded `staffList`, but did not update `selected`, leaving the Activate/Deactivate button label stale.
   - **Services (`services/page.tsx`)**: `executeSave` updated the backend via `PUT /branches/{branchId}/services/{service_id}` and reloaded `services`, but did not refresh `selected`.
   - **Inventory (`inventory/page.tsx`)**: `handleStockMove` recorded stock changes via `POST /products/{id}/stock` and reloaded `products`, but `selected.current_stock` remained stale in the detail panel.
   - **Customers (`customers/page.tsx`)**: `handleUpdate` saved via `PATCH /customers/{id}` and reloaded `customers`, but `selected.full_name` in the detail header remained stale.

3. **MEDIUM — Unwired `BranchModuleShell` Modules (`commissions`, `wallets`, `inbox`, `marketing`)**
   - **Root Cause:** These four pages rendered `<BranchModuleShell>` without an `endpoint` prop, displaying a static ready message instead of querying existing backend APIs (`GET /commissions`, `GET /wallets/liability`, `GET /branches/{branchId}/conversations`, `GET /campaigns`). Also `BranchModuleShell` did not substitute `{branchId}` or wrap single-object responses like `/wallets/liability`.

4. **HIGH — Session Persistence & Multi-Portal Cookie Collision (Fixed across Shared Auth & Backend)**
   - **Root Cause:** Shared `salon360_refresh` cookie across `localhost:3001`–`3004`, missing proactive token renewal before 15-minute JWT expiry, and non-deduplicated StrictMode `/auth/refresh` requests. (See `docs/THREE_PORTALS_RUNTIME_AND_SESSION_FIX_REPORT.md`.)

---

## 3. Permissions & Branch Isolation Audit

- **Permission Registry Enforcement**: All 15 routes gate both navigation visibility (`PortalShell` via `hasPermission(perm, activeBranch?.id)`) and page rendering. Backend endpoints enforce `require_permission(...)` and branch scope via `X-Branch-ID` / `branch_id` / `UserSummary.can_access_branch(...)`.
- **Owner-Only Protection**: Branch Manager `team-access` only permits creating `receptionist` and `stylist` logins (`roleName: "receptionist" | "stylist"`), while Owner roles/permissions remain restricted to the Owner portal.
