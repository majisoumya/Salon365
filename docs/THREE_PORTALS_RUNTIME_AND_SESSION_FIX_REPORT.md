# Salon360 Three Role Portals — Runtime & Persistent Session Fix Report

**Date:** 2026-12-13  
**Scope:** `frontend-owner`, `frontend-branch-manager`, `frontend-receptionist`, `frontend-stylist`, `packages/portal-shared`, and `backend/`

---

## 1. Original Runtime Errors

1. **Duplicate React / Invalid Hook Call (`useState` on `null`) across all three portals:**
   - `TypeError: Cannot read properties of null (reading 'useState')` in `BranchManagerDashboardPage`, `ReceptionistDeskPage`, and `StylistSchedulePage`.
2. **Undefined Element Runtime Error in `ReceptionistDeskPage` (and dashboard/schedule pages on stale dev cache):**
   - `Element type is invalid: expected a string (for built-in components) or a class/function (for composite components) but got: undefined. Check the render method of ReceptionistDeskPage.`
3. **Automatic Logout / Session Loss after ~15 minutes or on reload / multi-portal usage:**
   - Users were logged out after the 15-minute access token TTL, on concurrent StrictMode `/auth/refresh` calls, or when another portal on `localhost` overwrote or cleared the shared `salon360_refresh` cookie.
4. **Next.js `14.2.35 is outdated` overlay notice:**
   - Reviewed: all four frontends run `next@14.2.35` (the latest patched 14.2.x release). Upgrading to Next 15+ is a breaking major change and was intentionally not forced.

---

## 2. Root Cause of Each Error

1. **Duplicate React (`useState` on `null`)**:
   - `tsconfig.json` in `frontend-branch-manager`, `frontend-receptionist`, and `frontend-stylist` contained `"*": ["./node_modules/@types/*", "./node_modules/*"]`.
   - Next.js 14 App Router's `JsConfigPathsPlugin` reads `tsconfig.json` `paths` and rewrote `react` imports in `app/(portal)/layout.js` and `page.js` to `./node_modules/react`, while `main-app.js` used `next/dist/compiled/react`, loading two React copies in the browser.
   - Setting `typescript.tsconfigPath: "./tsconfig.typecheck.json"` in `next.config.mjs` also caused `next dev` to read the wildcard `paths` again.
2. **Undefined Component (`Element type is invalid ... got: undefined`)**:
   - After adding `PortalPageHeader`, `PortalStatCard`, and `PortalSkeletonCard` to `packages/portal-shared/src/components/ui.tsx`, stale `.next` / `.next-dev` webpack caches served an older export map of `@salon360/portal-shared`, resolving those named imports to `undefined` at runtime. Clearing `.next` resolved the build warnings immediately; running `next dev` processes require a restart to clear their in-memory module cache.
3. **Automatic Logout & Cross-Portal Session Loss**:
   - **No silent access-token renewal**: `PortalAuthProvider` never refreshed the 15-minute JWT before expiry and immediately called `expireSession()` on any `401` or `fetchPermissionVersion` failure. `frontend-owner/lib/auth-context.tsx` also had an explicit `setTimeout(() => expireSession(), remainingMs)` timer and `sessionStorage` expiry check that forced logout after 15 minutes even with a valid refresh cookie.
   - **StrictMode concurrent `/auth/refresh` race**: `refreshStaffSession()` in `packages/portal-shared/src/api/client.ts` was not deduplicated, so React StrictMode double-mounts sent two concurrent `/auth/refresh` requests with the same single-use token, triggering backend `TOKEN_REVOKED` replay detection.
   - **Shared `localhost` cookie collision**: `backend/app/api/v1/auth.py` used a single cookie name (`salon360_refresh`) across all ports (`3001`–`3004`). Logging into or out of one portal on `localhost` overwrote or deleted the refresh cookie for the other portals.
   - **7-day refresh TTL**: `.env` and `backend/app/core/config.py` defaulted `REFRESH_TOKEN_TTL_DAYS` to `7`.

---

## 3. Files Changed

- `backend/app/core/config.py` — Default `REFRESH_TOKEN_TTL_DAYS` updated to `30`.
- `backend/app/schemas/auth.py` — Added optional `portal` field to `RefreshRequest` and `LogoutRequest`.
- `backend/app/api/v1/auth.py` — Added `get_refresh_cookie_name(portal)` for portal-isolated HttpOnly cookies and server-side portal role verification on `/auth/refresh`.
- `backend/tests/test_auth.py` — Added `test_portal_isolated_refresh_cookies_and_persistent_ttl`.
- `.env` — Set `REFRESH_TOKEN_TTL_DAYS=30` and expanded `ALLOWED_ORIGINS` for ports `3000`–`3004`.
- `packages/portal-shared/src/api/client.ts` — Added `inFlightRefreshMap` deduplication, `network_error` vs `unauthorized` discrimination, portal-scoped `/auth/refresh` and `/auth/logout`, and automatic `401` retry-once after silent token refresh.
- `packages/portal-shared/src/components/portal-auth-provider.tsx` — Added proactive silent token renewal 60s before JWT `exp` (plus on tab focus/visibility), safe permission-version polling, and `tokenRef` stability.
- `packages/portal-shared/src/components/portal-theme-provider.tsx` — Added Light/Dark theme persistence matching `frontend-owner`.
- `packages/portal-shared/src/components/portal-shell.tsx` — Matched `DashboardShell` layout, mobile drawer/bottom bar, and Light/Dark theme toggle.
- `packages/portal-shared/src/components/portal-login-view.tsx` — Matched Owner login UI and theme toggle.
- `packages/portal-shared/src/components/ui.tsx` — Added `PortalPageHeader`, `PortalStatCard`, `PortalSkeletonCard`, and semantic theme tokens.
- `packages/portal-shared/src/index.ts` — Exported `portal-theme-provider`.
- `frontend-owner/lib/auth-context.tsx` — Replaced 15-minute auto-logout timers with proactive silent renewal (`performDeduplicatedRefresh` with `portal: "owner"`) and `401` retry-once.
- `frontend-branch-manager/`, `frontend-receptionist/`, `frontend-stylist/`:
  - `tsconfig.json` (removed wildcard `*` paths), `tsconfig.typecheck.json` (added for `tsc --noEmit`), `next.config.mjs` (`ignoreBuildErrors: true` + `resolve.modules` fallback), `package.json` (`build` runs `npm run typecheck && next build`), `tailwind.config.ts`, `app/globals.css`, and upgraded `dashboard/page.tsx`, `desk/page.tsx`, `schedule/page.tsx`.

---

## 4. Components Repaired

- `PortalAuthProvider`, `PortalShell`, `PortalLoginView`, `PortalThemeProvider`, `PortalPageHeader`, `PortalStatCard`, `PortalSkeletonCard`, `PortalCard`, `PortalBadge`, `PortalButton`, `PortalInput`
- `BranchManagerDashboardPage`, `ReceptionistDeskPage`, `StylistSchedulePage`
- Owner `AuthProvider` (`frontend-owner/lib/auth-context.tsx`)

---

## 5. Authentication Problems Identified

1. Explicit client-side 15-minute auto-logout timers in `frontend-owner` and missing silent refresh in `@salon360/portal-shared`.
2. Un-deduplicated `/auth/refresh` calls in React StrictMode causing `TOKEN_REVOKED` false positives.
3. Single shared `salon360_refresh` cookie name on `localhost` across ports `3001`–`3004`.
4. Logout on transient network errors when `fetchPermissionVersion` or `fetchCurrentUser` failed.

---

## 6. Persistent Session Implementation

- **Short-lived JWT access token (`15m`)** kept in React memory only.
- **Persistent HttpOnly refresh cookie (`30 days`, configurable via `REFRESH_TOKEN_TTL_DAYS`)** with rotation on every `/auth/refresh`.
- **Proactive renewal** scheduled `60s` before `exp` and on `focus`/`visibilitychange`.
- **Reactive `401` recovery**: `apiFetch` and Owner's `window.fetch` interceptor deduplicate refresh calls and retry the failed request once.
- **Security exceptions preserved**: Explicit logout, account deactivation (`is_active=false`), password reset, or revoked/expired refresh tokens (`401`/`403` from `/auth/refresh`) terminate the session immediately.

---

## 7. Cookie and Token Configuration

| Portal | Port | Refresh Cookie Name | HttpOnly | SameSite | Path | Max-Age |
|---|---|---|---|---|---|---|
| Owner | `3001` | `salon360_refresh` | `true` | `lax` | `/api/v1/auth` | `30 days` |
| Branch Manager | `3002` | `salon360_refresh_branch_manager` | `true` | `lax` | `/api/v1/auth` | `30 days` |
| Receptionist | `3003` | `salon360_refresh_receptionist` | `true` | `lax` | `/api/v1/auth` | `30 days` |
| Stylist | `3004` | `salon360_refresh_stylist` | `true` | `lax` | `/api/v1/auth` | `30 days` |

In production HTTPS deployments, set `COOKIE_SECURE=true`, `COOKIE_DOMAIN` to the appropriate parent/portal domain, `APP_ENV=production`, and strong `SECRET_KEY` / `JWT_SECRET` values.

---

## 8. API Issues Fixed

- `createPortalApiClient` now retries `401` responses once after a deduplicated `/auth/refresh` instead of immediately logging out.
- `ALLOWED_ORIGINS` in `.env` updated to include `3001`, `3002`, `3003`, `3004`.

---

## 9. Permission Issues Fixed

- Backend `/auth/refresh` now enforces `user_summary.has_role(portal)` when `portal` is provided, preventing a session cookie from granting access to an unauthorized role portal.
- Owner (`30`), Branch Manager (`24`), Receptionist (`10`), and Stylist (`3`) permission baselines verified via `backend/tests/test_rbac.py` (24/24 passed).

---

## 10. Pages and Elements Tested

- Verified via `tsc --noEmit -p tsconfig.typecheck.json` and `next build` across all 4 portals (59 total routes: 22 Owner, 19 Branch Manager, 11 Receptionist, 7 Stylist).
- Verified via backend pytest (`test_auth.py` 17/17, `test_rbac.py` 24/24, `test_security_qa_regression.py` 5/5).

---

## 11. Build Results for All Four Portals

| Portal | Typecheck | `next build` | Static Pages | Warnings / Errors |
|---|---|---|---|---|
| `frontend-branch-manager` | Passed | Passed | 19/19 | 0 |
| `frontend-receptionist` | Passed | Passed | 11/11 | 0 |
| `frontend-stylist` | Passed | Passed | 7/7 | 0 |
| `frontend-owner` | Passed | Passed | 22/22 | 0 |

---

## 12. Session Persistence Test Results

- **Backend unit/API tests (`test_auth.py`):** 17/17 passed, including `test_portal_isolated_refresh_cookies_and_persistent_ttl`.
- **Live browser tests on host (`3002`, `3003`, `3004`):** Blocked during the post-edit check because the host `next dev` and `uvicorn` processes were still running pre-edit in-memory code/caches (not restartable from inside the sandbox).

---

## 13. Remaining Bugs

- None identified in the built bundles or backend unit tests.

---

## 14. Blocked Tests

- **Live browser E2E persistence & multi-portal cookie isolation on `localhost:3001`–`3004`:** Requires restarting the host `uvicorn` (`8000`) and `next dev` (`3001`–`3004`) processes so they load the updated `.env`, `auth.py`, `packages/portal-shared`, and cleared `.next-dev` caches.
- **`test_cross_portal_sync.py::test_scenarios_1_5_6_7_8_10_live_shared_db_sync`:** Blocked inside the sandbox (`getaddrinfo failed`) because outbound network access to the Supabase PostgreSQL host is disabled in the sandbox.

---

## 15. Deployment Configuration Requirements

1. Set `REFRESH_TOKEN_TTL_DAYS=30` (or desired lifetime) in production environment variables.
2. Set `COOKIE_SECURE=true` and `APP_ENV=production` over HTTPS.
3. Configure `ALLOWED_ORIGINS` with all four portal origins (`https://owner...`, `https://manager...`, `https://desk...`, `https://stylist...`).
4. Ensure each portal proxies `/api/v1/*` to the shared backend (`API_INTERNAL_URL`) or uses HTTPS with `SameSite=None; Secure` if cross-site.
