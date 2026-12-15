# Owner Portal Staff Directory & Role-Based Schedule Implementation Report

**Date:** 2026-12-13  
**Scope:** `frontend-owner/app/(dashboard)/staff/page.tsx`, `backend/app/api/v1/staff.py`, `backend/app/services/staff_service.py`, `backend/app/schemas/staff.py`

---

## 1. Root Cause Identified
- `GET /api/v1/branches/{branch_id}/staff` only queried the `staff` table (`Staff`), whereas Branch Managers and Receptionists created via `POST /api/v1/users` reside in `users` + `user_branch_roles` (`User`, `UserBranchRole`, `Role`) without a linked `staff` row.
- `frontend-owner/app/(dashboard)/staff/page.tsx` always queried `activeBranch.id` only, lacked a role filter (`All Staff`, `Stylists`, `Receptionists`, `Branch Managers`) and `All Authorized Branches` option, and treated all staff rows as service-bookable stylists.

---

## 2. Files Modified & Created
- **`backend/app/schemas/staff.py`**: Added `StaffBranchAssignmentItem`, `StaffDirectoryItem`, `StaffDirectoryResponse`, and `EnsureStaffProfileRequest`.
- **`backend/app/services/staff_service.py`**:
  - Added `StaffManagementService.list_staff_directory(...)` merging `User` + `UserBranchRole` + `Role` + `Branch` with linked `Staff` profiles (`Staff.user_id == User.id`) and unlinked `Staff` profiles (`Staff.user_id IS NULL`), computing `counts_by_role` (`all`, `stylist`, `receptionist`, `branch_manager`), enforcing branch scope (`_verify_branch_scope` / `allowed_branches`), and supporting `branch_id`, `role`, `account_status`, `employment_status`, `search`, and pagination (`limit`, `offset`).
  - Added `StaffManagementService.ensure_staff_profile(...)` to provision a non-bookable `Staff` schedule record (`is_bookable=False`) on demand when configuring working shifts, breaks, or leaves for Receptionists or Branch Managers without duplicating `User` accounts.
- **`backend/app/api/v1/staff.py`**: Added `GET /api/v1/staff/directory` and `POST /api/v1/staff/ensure-profile` (both protected by `require_permission("staff.manage")`).
- **`frontend-owner/app/(dashboard)/staff/page.tsx`**:
  - Added `All Authorized Branches` + per-branch selector, Role filter tabs (`All Staff`, `Stylists`, `Receptionists`, `Branch Managers` with live counts), `Account Status` and `Employment Status` filters, search (`name`, `email`, `phone`, `designation`), and pagination.
  - Added Role-Based Schedule View (`Staff Directory` vs `Role-Based Schedules`) distinguishing `Client-Bookable` Stylists, `Front-Desk Shifts` for Receptionists, and `Management Hours` for Branch Managers without exposing stylist-only service assignments to non-stylists.
  - Added Role-Specific Profile Detail Modal with account activation/deactivation (`PATCH /api/v1/users/{user_id}/status`) and link to `/roles`.
- **`backend/tests/test_owner_staff_directory.py`**: Added unit & RBAC integration tests.

---

## 3. Verification Results
- **`npm --prefix frontend-owner run build`**: Passed (`next build`, 22 static pages compiled, exit code `0`).
- **Backend `pytest`** (`test_owner_staff_directory.py`, `test_stylist_portal_complete.py`, `test_receptionist_wallet_read_only.py`): **10 passed**, 0 failed.
- **Live Browser Test (`http://localhost:3001/login`)**: Blocked at `/login` (`401 Unauthorized` with default `owner@salon360.com` / `Owner@123`; no demo Owner button present, and production Owner credentials were not modified).
