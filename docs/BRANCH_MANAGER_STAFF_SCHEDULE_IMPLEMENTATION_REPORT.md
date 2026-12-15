# Branch Manager Portal Staff & Schedule Implementation Report

**Date:** 2026-12-13  
**Scope:** `frontend-branch-manager/app/(portal)/staff/page.tsx`, `backend/app/services/staff_service.py`, `backend/app/api/v1/staff.py`, `backend/tests/test_owner_staff_directory.py`

---

## 1. Root Cause Identified
- `frontend-branch-manager/app/(portal)/staff/page.tsx` previously called `GET /api/v1/branches/{branchId}/staff`, which queries only the `staff` table (`Staff` model), excluding Receptionists stored in `users` + `user_branch_roles` without a `staff` row.
- The UI had no role filter (`All Staff`, `Stylists`, `Receptionists`), no search/account-status/pagination controls, and treated all entries as service-bookable Stylists.

---

## 2. Backend & RBAC Changes
- **Branch Manager Role Isolation (`backend/app/services/staff_service.py`):**
  - Updated `StaffManagementService.list_staff_directory` so non-owner users (Branch Managers) only see `stylist` and `receptionist` roles within their authorized branch(es), excluding `branch_manager` and `owner` accounts.
  - Updated `StaffManagementService.ensure_staff_profile` so non-owner Branch Managers cannot provision or alter `branch_manager` or `owner` profiles (`HTTP 403 PERMISSION_DENIED`).
- **Shared APIs Reused:**
  - `GET /api/v1/staff/directory` (branch-scoped via `_verify_branch_scope` and `allowed_branches`, supporting `role`, `account_status`, `search`, `limit`, `offset`).
  - `POST /api/v1/staff/ensure-profile` (creates a non-bookable `Staff` schedule record with `is_bookable=False` on demand for Receptionists so shifts, breaks, and leaves can be saved without duplicating user accounts).

---

## 3. Frontend Changes (`frontend-branch-manager/app/(portal)/staff/page.tsx`)
- Replaced `/branches/{branchId}/staff` with `/staff/directory?branch_id=${branchId}&...`.
- Added **Role Filter Tabs**: `All Staff`, `Stylists`, `Receptionists` with live counts.
- Added **Search** (`name`, `email`, `phone`), **Account Status Filter** (`All`, `Active`, `Inactive`), and **Pagination**.
- Added **Role-Specific Profile & Schedule Panel**:
  - **Stylist**: Contact info, `Client-Bookable` badge, Assigned Services (`/staff/{id}/services`), Weekly Working Hours & Breaks, Leave Exceptions, and link to `/appointments`.
  - **Receptionist**: Contact info, Assigned Branch, `Front Desk (Non-Bookable)` badge, Front-Desk Role & Access summary (no stylist-only service availability), Front-Desk Shifts & Breaks editor, and Leave Exceptions.
- Added **Schedule Overview** mode showing Stylist schedules and Receptionist front-desk shifts side by side.

---

## 4. Verification Results
- **`npm --prefix frontend-branch-manager run build`**: Passed (`tsc --noEmit` + `next build`, 19 routes compiled, exit code `0`).
- **Backend `pytest`** (`test_owner_staff_directory.py`, `test_stylist_portal_complete.py`, `test_receptionist_wallet_read_only.py`): **11 passed**, 0 failed — including `test_branch_manager_directory_excludes_managers_and_owners` and `test_directory_api_security_rejects_unauthorized_branch_and_missing_permission`.
- **Live Browser Test (`http://localhost:3002/login`)**: Blocked at `/login` (`POST /api/v1/auth/login` returned `500` for `manager@salon360.com` / `aarav.bm@salon360.com` with `Manager@123`, and no demo Branch Manager quick-login button was present).
