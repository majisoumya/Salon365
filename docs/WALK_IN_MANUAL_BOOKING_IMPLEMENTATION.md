# Walk-in Customer & Manual Appointment Booking — Implementation Guide

**Date:** 2026-12-13  
**Portals:** `frontend-receptionist`, `frontend-stylist`, `frontend-owner`, `frontend-branch-manager`  
**Shared Backend:** `backend/app/api/v1/appointments.py`, `backend/app/services/booking_service.py`

---

## 1. Existing Booking Architecture Reused

All four portals and the public customer booking site share the same PostgreSQL tables (`appointments`, `appointment_services`, `appointment_status_history`), the same availability engine (`GET /api/v1/availability`), and the same atomic creation path (`POST /api/v1/appointments` → `BookingService.create_appointment`). No duplicate booking engine or separate walk-in table was created.

---

## 2. Receptionist Manual / Walk-in Booking Workflow

- **Entry Points:**
  - `frontend-receptionist/app/(portal)/desk/page.tsx`: `+ Walk-in Booking` action button (gated by `appointments.write`) routing to `/appointments?new=walk_in`.
  - `frontend-receptionist/app/(portal)/appointments/page.tsx`: `Create Manual / Walk-in Booking` 3-step wizard:
    1. **Step 1 — Customer**: Search existing customers (`GET /customers?search=...`) or register a new walk-in guest inline (`POST /customers` gated by `customers.write`, preventing duplicates).
    2. **Step 2 — Branch, Service, Stylist, Booking Type & Availability**:
       - Auto-selects Receptionist's authorized `activeBranch` (switchable only among authorized branches).
       - Loads branch services (`GET /public/branches/{branchId}/catalog`) and bookable stylists (`GET /staff?branch_id={branchId}&bookable_only=true`).
       - Booking Type selector: `walk_in` (`override_notice_restrictions: true`) vs `dashboard` (`Manual / Phone`).
       - Queries live slots via `GET /availability` (`override_notice=true` for walk-ins).
    3. **Step 3 — Payment & Final Confirmation**:
       - Displays complete summary (customer, service, price, assigned stylist, date/time, booking type).
       - Optional counter payment capture (`POST /payments/record-offline` gated by `payments.record`) after appointment creation.
       - Sends `idempotency_key` on `POST /appointments` and displays the confirmed appointment reference ID.

---

## 3. Database, Availability & Double-Booking Protection

- **Booking Source:** Uses existing `AppointmentCreate.source` (`"walk_in"` | `"dashboard"` | `"web"` | `"whatsapp"`) and `override_notice_restrictions`. No schema migration was needed.
- **Double-Booking Prevention:** `BookingService.create_appointment` runs inside an atomic database transaction backed by PostgreSQL's **GiST exclusion constraint** on `appointment_services` (`409 Conflict` if two concurrent receptionists attempt to book the same stylist/slot).
- **Cache Invalidation:** `commit_and_invalidate(db, "availability:", "dashboard:", "appts:", "reports:", "commissions:")` clears cached queries immediately so Owner, Branch Manager, Receptionist, Stylist, and public availability stay synchronized.

---

## 4. Stylist Dashboard Integration & Real-Time Notifications

- **Stylist-Scoped Queries:** `BookingService.list_appointments` automatically resolves `own_staff_id` via `_resolve_stylist_scope(...)` and masks customer PII when `customers.read` is absent.
- **Automatic Updates & Notification (`frontend-stylist/app/(portal)/schedule/page.tsx`):**
  - Fixed field mapping to display `primary_service_name || service_name` and `source` (`Walk-in` badge).
  - Added silent 10-second background polling + `focus`/`visibilitychange` refresh (`loadSchedule({ silent: true })`) so newly assigned walk-in bookings appear automatically without manual page refresh.
  - Detects newly assigned appointment IDs and displays an in-app **`New Appointment Assigned`** banner with customer name, service, time, and booking type (`Walk-in`).

---

## 5. Permission Requirements

- **Receptionist Baseline (10 permissions):** `appointments.read`, `appointments.write`, `appointments.status`, `customers.read`, `customers.write`, `payments.read`, `payments.record`, `wallet.read`, `conversations.read`, `conversations.write`.
- **Stylist Baseline (3 permissions):** `appointments.read`, `appointments.status`, `commissions.view`.
- If `appointments.write` or `customers.write` is revoked by the Owner in `frontend-owner/roles`, the Receptionist loses access both in the UI and at the backend (`require_permission`).
