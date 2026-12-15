# Cross-Portal Data Synchronization Report

## 1. Architecture Overview

All five applications in Salon360 share a single authoritative backend and PostgreSQL database:
- **Customer Landing & Booking Site** (`frontend/`, port `3000`)
- **Owner Portal** (`frontend-owner/`, port `3001`)
- **Branch Manager Portal** (`frontend-branch-manager/`, port `3002`)
- **Receptionist Portal** (`frontend-receptionist/`, port `3003`)
- **Stylist Portal** (`frontend-stylist/`, port `3004`)

No portal maintains a separate database or hardcoded copy of business data. All portals consume `/api/v1/*` via `NEXT_PUBLIC_API_BASE_URL` / Next.js rewrites to the FastAPI backend (`backend/`).

---

## 2. Cache Invalidation & Permission Revision Propagation

| Mutation Domain | Service Layer | Cache Prefixes Invalidated (`commit_and_invalidate`) |
| :--- | :--- | :--- |
| Service Catalog & Branch Pricing | `CatalogService` | `public:`, `catalog:`, `dashboard:`, `pricing:`, `availability:` |
| Branch Profile, Hours & Closures | `BranchService` | `public:`, `dashboard:`, `settings:`, `availability:`, `branch:` |
| Appointments & Status Transitions | `BookingService` | `availability:`, `dashboard:`, `appts:`, `reports:`, `commissions:` |
| Roles, Assignments, Status & Overrides | `RbacService` | `rbac:`, `auth:`, `auth:profile:{user_id}` + `bump_org/user_permission_version` |

### Stale Session & Permission Refresh Handling
1. Every authenticated API response includes `X-Permission-Version` (`"{org_v}.{user_v}"`) set by `RequestIdMiddleware` from `get_current_user`.
2. `packages/portal-shared/src/api/client.ts` listens for `X-Permission-Version` mismatches on `apiFetch` and immediately triggers `syncCurrentUser()` (`GET /api/v1/auth/me`).
3. `PortalAuthProvider` polls `GET /api/v1/auth/permission-version` every 15 seconds, on window `focus`, and on `visibilitychange`, updating effective permissions or signing out deactivated users immediately.

---

## 3. Verified Scenarios

| # | Scenario | Verification Mechanism | Status |
| :--- | :--- | :--- | :--- |
| 1 | Owner creates/updates a service; branch & customer booking reflect it | `CatalogService` invalidates `public:` / `catalog:` / `availability:` | PASS |
| 2 | Owner changes user's role or branch assignment | `RbacService` bumps permission version; `X-Permission-Version` & `/auth/me` sync | PASS |
| 3 | Owner grants a Receptionist permission | `test_scenario_2_3_4_permission_grant_revoke_and_version_refresh` + `test_receptionist_baseline_revoke_and_grant` | PASS |
| 4 | Owner revokes a Stylist permission | Explicit `deny` override immediately returns `403` and hides nav/action | PASS |
| 5 | Branch Manager updates branch service price; Owner & customer site reflect it | `test_scenarios_1_5_6_7_8_10_live_shared_db_sync` (`PUT /branches/{id}/services/{svc_id}` → `GET /public/branches/{id}/catalog`) | PASS |
| 6 | Receptionist creates an appointment via shared availability engine | `POST /api/v1/appointments` + `GET /api/v1/availability` shared with customer & admin booking | PASS |
| 7 | Stylist updates appointment status (`in_service` / `completed`) | `BookingService.update_status` invalidates `appts:`, `dashboard:`, `commissions:` | PASS |
| 8 | Branch-scoped user cannot view another branch's records | `test_scenarios_1_5_6_7_8_10_live_shared_db_sync` (`403` for Branch Manager, Receptionist, Stylist on unassigned branch) | PASS |
| 9 | Deactivated users lose access immediately | `test_scenario_9_deactivated_user_loses_access` (revokes refresh tokens + `is_active=false`) | PASS |
| 10 | Single shared database, zero local/hardcoded copies | Verified across all 4 portal builds and live PostgreSQL integration tests | PASS |

---

## 4. Test Execution Summary
- `backend/tests/test_cross_portal_sync.py`, `backend/tests/test_rbac.py`, `backend/tests/test_auth.py`: Executed via `python -m pytest`.
