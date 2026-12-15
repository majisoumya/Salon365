# Receptionist Customer Creation — Root Cause & Bug Fix Report

**Date:** 2026-12-13  
**Scope:** `frontend-receptionist`, `frontend-branch-manager`, `packages/portal-shared`, `backend/app/schemas/customer.py`

---

## 1. Exact Root Cause of the React Runtime Error

1. **Frontend/Backend Schema Mismatch (`422 Unprocessable Entity`):**
   - `POST /api/v1/customers` (`CustomerCreate` in `backend/app/schemas/customer.py`) expects `phone_e164` and `preferred_branch_id` (and returns `phone_e164` in `CustomerSummaryResponse`).
   - `WalkInBookingWizard` (`frontend-receptionist/components/walk-in-booking-wizard.tsx`), `ReceptionistCustomersPage` (`frontend-receptionist/app/(portal)/customers/page.tsx`), and `BranchCustomersPage` (`frontend-branch-manager/app/(portal)/customers/page.tsx`) were sending `phone` and `home_branch_id`, causing FastAPI to reject every customer creation request with HTTP `422` and `detail: [{ type: "missing", loc: ["body", "phone_e164"], msg: "Field required", input: {...} }]`.
2. **Rendering Raw Validation Objects as React Children:**
   - The error handler read `err?.error?.message || err?.detail || ...`, which evaluated to the FastAPI validation error object/array `{ type, loc, msg, input }` and passed it to React state (`setCustomerFormErr(...)`), throwing:
     `Error: Objects are not valid as a React child (found: object with keys {type, loc, msg, input}).`

---

## 2. Files Modified

- `packages/portal-shared/src/api/client.ts` — Hardened `extractApiError(res, fallback)` to safely parse FastAPI `detail` arrays, single `{ type, loc, msg, input }` objects, and `error.message` strings into human-readable strings without ever returning raw objects.
- `frontend-receptionist/components/walk-in-booking-wizard.tsx`:
  - Fixed `POST /customers` payload to send `phone_e164`, `preferred_branch_id`, and `source: "walk_in"`.
  - Updated `WizardCustomer` display to read `phone_e164 || phone`.
  - Replaced raw error extraction with `extractApiError`.
  - Added automatic selection of the saved customer (`setSelectedCustomer(created)`), automatic closure of the inline form (`setShowNewCustomer(false)`), and automatic progression to Step 2 (`setStep(2)`) upon `201 Created`.
  - Added `409 Conflict` duplicate phone handling using `error.details.existing_customer_id` with a one-click **Select Existing Customer** button (`GET /customers/{id}`).
- `frontend-receptionist/app/(portal)/customers/page.tsx` & `frontend-branch-manager/app/(portal)/customers/page.tsx` — Fixed `POST /customers` and `PATCH /customers/{id}` payloads (`phone_e164`, `preferred_branch_id`), display (`phone_e164 || phone`), and error handling (`extractApiError`).

---

## 3. Verification Results

- **`backend/tests/test_customers.py`**: **8/8 PASS** (creation, E.164 normalization, duplicate `409` detection, search, and update).
- **`npm --prefix frontend-receptionist run build`** & **`npm --prefix frontend-branch-manager run build`**: Typecheck + `next build` passed with 0 errors.
- **Live Browser Walkthrough Note**: Restart host `npm run dev` (`3003`, `3002`) if running prior to these edits so the dev server serves the updated customer creation handlers.
