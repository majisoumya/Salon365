# Branch Manager Portal Staff & Schedule Root Cause Audit

**Date:** 2026-12-13  
**Scope:** `frontend-branch-manager/app/(portal)/staff/page.tsx`, `backend/app/api/v1/staff.py`, `backend/app/services/staff_service.py`

---

## 1. Root Cause Summary

When a Branch Manager opens **Staff, Schedules & Leave** (`frontend-branch-manager/app/(portal)/staff/page.tsx`), only Stylists appear and Receptionists are missing due to:

1. **Frontend Queries Stylist-Only Endpoint (`GET /api/v1/branches/{branch_id}/staff`):**
   - `BranchStaffPage` (`line 73`) calls `/branches/${branchId}/staff`, which queries **only** the `staff` table (`Staff` model).
   - Receptionists created via `POST /api/v1/users` reside in `users` + `user_branch_roles` (`User`, `UserBranchRole`, `Role`) and do not have a `staff` row unless explicitly provisioned.
2. **Missing Role Filter & Role-Specific Schedule/Detail Views:**
   - The left panel (`line 303`) is hardcoded as `Branch Stylists` with no role filter (`All Staff`, `Stylists`, `Receptionists`), no search/status filters, no pagination, and no distinction between Stylist client-bookable schedules and Receptionist front-desk shifts.
3. **Backend Role Scoping Gap in `list_staff_directory`:**
   - `StaffManagementService.list_staff_directory` (`backend/app/services/staff_service.py`) currently includes `branch_manager` in `role_priority`. For a non-owner Branch Manager, `list_staff_directory` must restrict returned staff to `stylist` and `receptionist` roles within the manager's authorized branch(es) only (excluding `branch_manager` and `owner` accounts), matching `users.py` RBAC rules.

---

## 2. Remediation Plan
1. **Backend (`backend/app/services/staff_service.py`):**
   - Scope `StaffManagementService.list_staff_directory` for non-owner Branch Managers to **only** `stylist` and `receptionist` roles within their authorized branch(es), excluding `branch_manager` and `owner`.
   - In `ensure_staff_profile`, forbid non-owner Branch Managers from provisioning or altering `branch_manager` or `owner` profiles (`403 PERMISSION_DENIED`).
2. **Frontend (`frontend-branch-manager/app/(portal)/staff/page.tsx`):**
   - Connect to `GET /api/v1/staff/directory?branch_id=${branchId}&...` (backend derives and enforces branch scope).
   - Add Role Filter tabs (`All Staff`, `Stylists`, `Receptionists` with live counts), Search (`name`, `email`, `phone`), Account Status filter, and Pagination.
   - Add Role-Specific Details & Schedule panel:
     - **Stylist**: Services performed (`/staff/{id}/services`), client-bookable indicator, working hours, breaks, and leave.
     - **Receptionist**: Contact info, assigned branch, front-desk working hours, shifts, breaks, leave (auto-provisioning non-bookable `Staff` schedule record via `POST /staff/ensure-profile` when saving shifts/leave), and no stylist-only service availability.
