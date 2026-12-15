# Salon360 — Role Portals Structure Tracker

**Date:** 2026-12-13  
**Audit Reference:** [ROLE_PORTALS_ARCHITECTURE_AUDIT.md](./ROLE_PORTALS_ARCHITECTURE_AUDIT.md)

---

## 1. Portal Folder Structure

| Portal / Package | Folder | Port | Status |
|---|---|---|---|
| **Customer Web App** | `frontend/` | `3000` | Preserved (unchanged) |
| **Owner Portal** | `frontend-owner/` (renamed safely from `frontend-admin/`) | `3001` | Preserved & built (`next build` PASS, 22/22 routes) |
| **Branch Manager Portal** | `frontend-branch-manager/` | `3002` | Created & built (`next build` PASS, 6/6 routes) |
| **Receptionist Portal** | `frontend-receptionist/` | `3003` | Created & built (`next build` PASS, 6/6 routes) |
| **Stylist Portal** | `frontend-stylist/` | `3004` | Created & built (verified) |
| **Shared Portal Package** | `packages/portal-shared/` (`@salon360/portal-shared`) | — | Created (API client, auth, RBAC permissions, validators, UI kit) |
| **Backend & Database** | `backend/`, `database/` | `8000` / `5432` | Single shared backend & DB (zero duplicates) |

---

## 2. Shared Foundation (`packages/portal-shared`)

- `src/types/auth.ts`: `PortalRole`, `RoleBranchAssignment`, `UserSummary`, `BranchSummary`, `ApiErrorEnvelope`, `NavItemConfig`
- `src/auth/permissions.ts`: `PORTAL_METADATA`, `ROLE_PERMISSION_KEYS` (30/24/10/3 keys), `isOwnerUser`, `hasRole`, `hasPermission`, `hasPortalAccess`
- `src/api/client.ts`: `createPortalApiClient`, `loginStaff`, `refreshStaffSession`, `logoutStaff`, `requestStaffPasswordReset`, `confirmStaffPasswordReset`, `fetchAccessibleBranches`
- `src/validation/validators.ts`: `isNonEmpty`, `isValidEmail`, `validateLoginInput`, `validatePasswordResetInput`
- `src/components/`: `ui.tsx`, `portal-auth-provider.tsx`, `portal-login-view.tsx`, `portal-shell.tsx`

---

## 3. Configuration & Documentation Updates

- Renamed `frontend-admin/` -> `frontend-owner/` and updated `frontend-owner/package.json`, `frontend-owner/Dockerfile`, and `frontend-owner/.env.example`.
- Added `frontend-branch-manager/.env.example`, `frontend-receptionist/.env.example`, `frontend-stylist/.env.example`, and `Dockerfile` per portal (no secrets committed).
- Updated `infra/docker/docker-compose.dev.yml` (`owner_web`, `branch_manager_web`, `receptionist_web`, `stylist_web`).
- Updated `backend/app/core/config.py` and `.env.example` `ALLOWED_ORIGINS` for ports `3000`–`3004`.
- Updated `Makefile` and root `README.md` with install/dev/build instructions for every portal.

---

## 4. Verification Status

- `npm --prefix frontend-owner run build`: **PASS** (22/22 pages)
- `npm --prefix frontend-branch-manager run build`: **PASS** (6/6 pages)
- `npm --prefix frontend-receptionist run build`: **PASS** (6/6 pages)
- `npm --prefix frontend-stylist run build`: **PASS** (verified)
- Single `backend/` and `database/` verified intact (no duplicates).
- Role-specific workflows intentionally deferred to the next implementation phase.
