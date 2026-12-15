# Owner Portal Staff & Schedule Root Cause Audit

**Date:** 2026-12-13  
**Scope:** `frontend-owner/app/(dashboard)/staff/page.tsx`, `backend/app/api/v1/staff.py`, `backend/app/services/staff_service.py`, `backend/app/models/staff.py`, `backend/app/models/identity.py`

---

## 1. Root Cause Summary

When the Owner opens **Staff & Schedule** (`frontend-owner/app/(dashboard)/staff/page.tsx`), only Stylists appear and Branch Managers / Receptionists are missing due to **four compounding issues**:

1. **Disjoint `staff` vs. `users` / `user_branch_roles` tables:**
   - `GET /api/v1/branches/{branch_id}/staff` (`StaffManagementService._query_staff`) queries **only** the `staff` table (`Staff` model).
   - Staff user accounts created through `POST /api/v1/users` (`RbacService.create_staff_user`) — including **Branch Managers** and **Receptionists** — are inserted into `users` and `user_branch_roles` (`User` + `UserBranchRole` + `Role`), **not** into `staff`.
   - As a result, Branch Managers and Receptionists without a linked `staff` row are completely invisible to `/branches/{branch_id}/staff`.

2. **Missing Role Metadata & Role Filter in Staff APIs:**
   - `StaffSummaryResponse` (`backend/app/schemas/staff.py`) does not return the linked user's RBAC `role_name` (`branch_manager`, `receptionist`, `stylist`), `email`, or `user_is_active` (account status).
   - `StaffManagementService.list_staff` has no `role` filter and only supports filtering by `active_only`, `bookable_only`, and `search`.

3. **Branch-Locked Frontend Query (`activeBranch.id` only):**
   - `frontend-owner/app/(dashboard)/staff/page.tsx` always fetches `GET /api/v1/branches/${activeBranch.id}/staff`.
   - There is no `"All Authorized Branches"` mode or organization-wide branch filter on the Staff & Schedule page, nor any role filter (`All Staff`, `Stylists`, `Receptionists`, `Branch Managers`).

4. **Stylist-Only UI & Schedule Assumptions:**
   - The Staff Directory cards, Profile modal, and Schedule workflow assume every staff row is a service-bookable Stylist (`services_count`, `Assign Services`, `is_bookable`), rather than distinguishing:
     - **Stylists:** service-bookable (`is_bookable=True`), assigned services, appointment availability, shifts, breaks, leave.
     - **Receptionists:** non-bookable (`is_bookable=False`), front-desk shifts, breaks, leave, effective permissions, contact & account status.
     - **Branch Managers:** non-bookable (`is_bookable=False`), management working hours/shifts, breaks, leave, assigned branch(es), effective permissions, account status.

---

## 2. Database & Architecture Compatibility

- `Staff` (`backend/app/models/staff.py`) already has `user_id` (FK to `users.id`) and `is_bookable` (`Boolean`), and `StaffSchedule` / `StaffLeave` store working hours, breaks, and leaves for **any** `Staff` row regardless of `is_bookable`.
- `User`, `Role`, and `UserBranchRole` (`backend/app/models/identity.py`) store login accounts, emails, phones, `is_active`, and branch-role assignments (`branch_manager`, `receptionist`, `stylist`, `owner`).
- **Fix Strategy (No duplicate staff database):**
  - Add a unified, RBAC-scoped **Organization/Branch Staff Directory** query (`GET /api/v1/staff/directory`) that joins `User` + `UserBranchRole` + `Role` + `Branch` with any linked `Staff` profile (`Staff.user_id == User.id`), **plus** any unlinked `Staff` rows (`Staff.user_id IS NULL`), while supporting filtering by `branch_id` (or all authorized branches), `role` (`all`, `stylist`, `receptionist`, `branch_manager`), `account_status` (`all`, `active`, `inactive`), `employment_status`, `search` (`name`, `email`, `phone`, `designation`), and pagination (`limit`, `offset`).
  - Provide a safe backend helper to ensure/provision a non-bookable `Staff` schedule record (`is_bookable=False`) on demand when the Owner manages working shifts, breaks, or leaves for a Receptionist or Branch Manager who only had a `User` account.
  - Update `frontend-owner/app/(dashboard)/staff/page.tsx` with Role filters, Branch filter (`All Authorized Branches` + individual branches), Account/Employment status filters, Search, Pagination, Role-specific Detail Drawers/Modals, and Role-based Schedule Views.
