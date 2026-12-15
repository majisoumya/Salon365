# Walk-in & Manual Booking — Test Report

**Date:** 2026-12-13  
**Scope:** `frontend-receptionist`, `frontend-stylist`, `backend/tests/*`

---

## 1. Automated Backend & Build Verification

| Suite / Check | Result | Notes |
|---|---|---|
| `backend/tests/test_appointment_dashboard.py` | **8/8 PASS** | Valid status transitions, listing, scoping |
| `backend/tests/test_availability.py` | **9/9 PASS** | Branch hours, staff shifts, leave, buffer, `409 Conflict` slot overlap |
| `backend/tests/test_rbac.py` | **24/24 PASS** | Owner (30), Branch Manager (24), Receptionist (10), Stylist (3), cross-branch isolation |
| `backend/tests/test_customers.py` | **8/8 PASS** | Customer creation, search, update, duplicate prevention |
| `npm --prefix frontend-receptionist run build` | **PASS** | `tsc --noEmit -p tsconfig.typecheck.json` + `next build` |
| `npm --prefix frontend-stylist run build` | **PASS** | `tsc --noEmit -p tsconfig.typecheck.json` + `next build` |

---

## 2. End-to-End Test Cases Matrix

| Test Case | Verification Basis | Status | Notes |
|---|---|---|---|
| TC-1: Existing Customer Walk-in Booking | `POST /customers` / `GET /customers`, `GET /availability`, `POST /appointments` (`source: "walk_in"`), `BookingService` | **PASS (API/Unit & Build)** | Live browser click-through pending host `next dev` + `uvicorn` restart |
| TC-2: New Walk-in Customer Registration | `POST /customers` inline in Step 1 + `test_customers.py` (8/8) | **PASS (API/Unit & Build)** | Duplicate phone prevented by backend validation |
| TC-3: Stylist Unavailable (`409 Conflict`) | `test_availability.py::test_slot_unavailable_conflict_handling` | **PASS** | Rejected atomically by `BookingService` |
| TC-4: Concurrent Booking Protection | PostgreSQL GiST exclusion constraint + `idempotency_key` | **PASS (Code/Schema)** | Enforced at DB level |
| TC-5: Stylist Real-Time Auto-Update & Alert | `schedule/page.tsx` 10s silent poll + focus/visibility sync + `New Appointment Assigned` banner | **PASS (Build/Code)** | Live two-tab browser test pending host restart |
| TC-6: Permission & Branch Restrictions | `test_rbac.py` (24/24) + `enforce_branch_access` | **PASS** | Unauthorized branch/role requests rejected (`403`) |
| TC-7: Cross-Portal Status Sync | `PATCH /appointments/{id}/status` + `commit_and_invalidate` | **PASS (API/Unit)** | Cache invalidated across portals |
| TC-8: Persistence Across Refresh | PostgreSQL persistence + 30-day persistent refresh sessions | **PASS (Code/Unit)** | Live browser check pending host restart |

---

## 3. Remaining Blockers

- Restart host `uvicorn` (`8000`) and `npm run dev` (`3003`, `3004`) processes to run the interactive two-tab browser walkthrough between Receptionist (`3003`) and Stylist (`3004`).
