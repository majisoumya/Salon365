# Salon360 Role Portals — Independent QA & Security Audit Report

**Audit Date:** 2026-12-13  
**Scope:** `frontend-owner` (`:3001`), `frontend-branch-manager` (`:3002`), `frontend-receptionist` (`:3003`), `frontend-stylist` (`:3004`), `packages/portal-shared`, `frontend/` (`:3000` regression), and `backend/` (FastAPI + PostgreSQL).

---

## 1. Executive Summary

Across the 4 role portals and shared backend:
- **Full Backend Suite (`python -m pytest --tb=short`)**: **232 passed, 1 failed** (out of 233 collected tests). The single failure (`test_scenarios_1_5_6_7_8_10_live_shared_db_sync`) is a test-runner `asyncpg` pool/event-loop reuse issue (`QA-01`); running `pytest tests/test_cross_portal_sync.py tests/test_rbac.py tests/test_auth.py` in isolation passes **43/43**.
- **TypeScript & Production Builds (`tsc --noEmit` + `next build`)**: **PASS** across all 5 frontends (`frontend`, `frontend-owner`, `frontend-branch-manager`, `frontend-receptionist`, `frontend-stylist`).

---

## 2. Role Baseline & Permission Matrix Verification

| Role | Registry Count | Verified Enforcement & Scope | Status |
| :--- | :---: | :--- | :--- |
| **Owner** | 30 (`*`) | Full org-wide access; `owner` system role locked (`400 PROTECTED_ROLE`); non-owners blocked from Owner-only keys (`400 OWNER_ONLY_PERMISSION_RESTRICTED`); creates `branch_manager` logins. | **PASS** |
| **Branch Manager** | 24 | Branch-scoped (`X-Branch-ID` / `branch_id`); creates/manages `receptionist` & `stylist` logins in own branch; blocked from Owner routes & unassigned branches (`403`). | **PASS** |
| **Receptionist** | 10 | Front-desk scoped (`appointments.*`, `customers.*`, `payments.read/record`, `wallet.read`, `conversations.read/reply`); blocked from roles, catalog config, inventory, refunds, and other branches (`403`). | **PASS** |
| **Stylist** | 3 | Least privilege (`appointments.read`, `appointments.status`, `commissions.view`); scoped to own `Staff.user_id` appointments & commissions; `customer_phone` masked without `customers.read`; blocked from cancelling (`403`). | **PASS** |

---

## 3. Security Audit Results

| Security Check | Mechanism & Evidence | Status |
| :--- | :--- | :--- |
| Direct URL access without permission | `PortalShell` + page-level `hasPermission(...)` guards render Access Denied; unauthenticated redirects to `/login`. | **PASS** |
| API calls without permission | `require_permission(...)` & `require_owner` enforce `403 PERMISSION_DENIED` / `401 UNAUTHORIZED` (`test_rbac.py`, `test_auth.py`). | **PASS** |
| Forged role or branch IDs | Server resolves roles from DB in `AuthService`; invalid branch UUIDs return `400 INVALID_BRANCH_ID`; wrong-portal logins denied (`test_role_portal_login_and_wrong_portal_denial`). | **PASS** |
| Cross-branch record access | `enforce_branch_access` & `UserSummary.can_access_branch` return `403` across dashboard, services, staff, inventory, and appointments. | **PASS** |
| User self-escalation attempts | `RbacService.update_user_status` & `upsert_user_override` reject self-modification (`400 SELF_MODIFICATION_FORBIDDEN`); non-owners cannot modify `owner` or assign Owner-only keys. | **PASS** |
| Stale permission cache after revocation | Mutations call `commit_and_invalidate(db, "rbac:", "auth:profile:{user_id}", "auth:")` and bump `permission_version`; `X-Permission-Version` + 15s/focus sync updates active portals. | **PASS** |
| Suspended / deactivated user access | `PATCH /users/{id}/status` sets `is_active=false` & revokes all `RefreshToken` rows; `get_current_user` / login reject inactive accounts. | **PASS** |
| Session expiry & logout | `POST /auth/logout` revokes refresh token & deletes cookie; rotating refresh token reuse revokes all active tokens. | **PASS** |
| Sensitive data exposure | Password hashes never returned; Stylists without `customers.read` receive `customer_phone=None`; Swagger/OpenAPI disabled when `APP_ENV == "production"`. | **PASS** |
| Unauthorized bulk export / destructive ops | `GET /commissions/export` requires `commissions.view` (`CommissionService` restricts non-managers to own ID); destructive UI actions require `ConfirmDialog` / `ConfirmModal`. | **PASS** |
| CSRF / CORS / Cookie protections | `CORSMiddleware` restricts origins to `settings.allowed_origins_list`; refresh cookie uses `httponly=True`, `samesite="lax"`, `path="/api/v1/auth"`, `secure=settings.COOKIE_SECURE`. | **PASS** |

---

## 4. Functional & Regression Audit Results

| Area | Details & Observed Evidence | Status |
| :--- | :--- | :--- |
| Role-specific navigation | `PortalShell` filters `NAV_ITEMS` dynamically from `hasPermission(item.permission, activeBranch?.id)` across all 4 portals. | **PASS** |
| CRUD, search & filters | Verified in `frontend-owner` (`/roles` matrix, custom roles, users, overrides), `frontend-branch-manager` (`/settings`, `/services`, `/staff`, `/customers`, `/appointments`, `/inventory`, `/reports`, `/team-access`), `frontend-receptionist` (`/desk`, `/appointments`, `/customers`, `/payments`), `frontend-stylist` (`/schedule`, `/commissions`). | **PASS** |
| Availability & booking integrity | Receptionist `/appointments` uses live `GET /availability` + `POST /appointments` (GiST exclusion constraint & notice/closure/leave validation). | **PASS** |
| Cross-portal & customer sync | `test_scenarios_1_5_6_7_8_10_live_shared_db_sync` verified Branch Manager price update reflected in `GET /public/branches/{id}/catalog` (restored cleanly). | **PASS** |
| Existing Owner & Customer site regression | `frontend-owner` (22 routes) and `frontend/` (7 routes) passed `tsc --noEmit` and `next build` with exit code `0`. | **PASS** |
| Interactive multi-viewport browser E2E | `next dev` verified `GET /login 200` on all 3 new portals; automated headless browser click-through at 375px/768px/1440px not run. | **BLOCKED** |

---

## 5. Findings, Defects & Unresolved Blockers

| ID | Severity | Module | Finding & Reproduction | Recommended Action |
| :--- | :---: | :--- | :--- | :--- |
| **QA-01** | **Medium** | `backend/tests/test_cross_portal_sync.py` / `db/session.py` | **Actual:** When running full `python -m pytest` (233 tests), `test_scenarios_1_5_6_7_8_10_live_shared_db_sync` fails with `RuntimeError: Event loop is closed` because `get_engine()` caches a pooled `AsyncEngine` across `pytest-asyncio` function loops. Passes **43/43** when run in `test_cross_portal_sync.py test_rbac.py test_auth.py`. | Use `NullPool` when `"PYTEST_CURRENT_TEST" in os.environ` (or dispose engine in a pytest fixture) so live-DB tests compose cleanly in full-suite runs. |
| **QA-02** | **Low** | `frontend-branch-manager` & `frontend-receptionist` | **Actual:** Secondary guarded routes (`/wallets`, `/inbox`, `/marketing`, `/commissions` in Branch Manager; `/wallets`, `/inbox` in Receptionist) are currently permission-guarded shells without full interactive forms. | Implement full CRUD/reply workflows in those secondary routes if included in the next sprint. |
| **QA-03** | **Low** | `frontend-owner` & `frontend-branch-manager` | **Actual:** Issued plaintext passwords are only visible during the browser session in which the user was created or reset (existing accounts show Argon2id encrypted status until reset). | Expected security behavior; document for salon onboarding. |
| **QA-04** | **Blocked** | Live Browser & External Providers | Interactive headless browser click-through across mobile/tablet/desktop viewports and live Meta WhatsApp / Razorpay production webhooks were not executed in this environment. | Run Playwright E2E against running servers and verify sandbox/production webhooks in staging. |

---

## 6. Observed Verification Commands

- `python -m pytest --tb=short` (in `backend/`): **232 passed, 1 failed (`QA-01`), 8 warnings**.
- `python -m pytest tests/test_cross_portal_sync.py tests/test_rbac.py tests/test_auth.py --tb=short`: **43 passed, 0 failed**.
- `npm --prefix frontend run typecheck` & `npm --prefix frontend run build`: **Exit code 0** (7 routes).
- `npm --prefix frontend-owner run typecheck` & `build`: **Exit code 0** (22 routes).
- `npm --prefix frontend-branch-manager run typecheck` & `build`: **Exit code 0** (19 routes).
- `npm --prefix frontend-receptionist run typecheck` & `build`: **Exit code 0** (11 routes).
- `npm --prefix frontend-stylist run typecheck` & `build`: **Exit code 0** (7 routes).
