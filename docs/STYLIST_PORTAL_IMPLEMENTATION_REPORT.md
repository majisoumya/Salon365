# Stylist Portal Implementation Report

**Date:** 2026-12-13  
**Scope:** `frontend-stylist`, shared `@salon360/portal-shared`, and shared FastAPI backend (`backend/app`)

---

## 1. Existing Architecture Inspected
- **Frontend (`frontend-stylist`):** Next.js 14 App Router sharing `@salon360/portal-shared` (`PortalShell`, `PortalLoginView`, `usePortalAuth`, `PortalCard`, `PortalStatCard`, `PortalBadge`, `PortalButton`, `PortalInput`, `PortalPageHeader`, `PortalSkeletonCard`).
- **Backend & RBAC (`backend/app`):**
  - Default Stylist permissions in `backend/app/core/permissions.py`: `appointments.read`, `appointments.status`, `commissions.view` (3 baseline permissions).
  - Stylist appointment scoping in `BookingService._resolve_stylist_scope` and `_enforce_stylist_own_appointment` (`backend/app/services/booking_service.py`) derives `own_staff_id` from `Staff.user_id == user.id`.
  - Shared payment recording (`POST /api/v1/payments/record-offline` requiring `payments.record`) and customer PII masking (`customers.read`).

---

## 2. Pages Implemented & Modified (`frontend-stylist`)
- `lib/stylist-types.ts` — Shared types, INR/date/time formatters, status/payment badge helpers, and `BroadcastChannel("salon360_appt_sync")` helper.
- `app/page.tsx` — Entry redirect to `/dashboard`.
- `app/(portal)/layout.tsx` — Permission-driven sidebar navigation (`Dashboard`, `My Appointments`, `My Schedule`, `Appointment History`, `Notifications`, conditional `Customers` on `customers.read`, `My Commissions`, `My Profile`).
- `app/(portal)/dashboard/page.tsx` — Live KPI cards (`Today`, `Upcoming`, `Checked In`, `In Progress`, `Completed`, `Payment Due`), `Today`/`Tomorrow`/`This Week`/`All`/`Custom Range` filters, status & search filters, real-time 10s polling + focus/visibility + `BroadcastChannel` sync, new-assignment alert banner, and confirmation dialogs for `Check In`, `Start Service`, and `Complete`.
- `app/(portal)/appointments/page.tsx` — Searchable/filterable My Appointments workspace with status tabs and quick lifecycle actions.
- `app/(portal)/appointments/[id]/page.tsx` — Complete Appointment Details page with Customer Info (PII-protected unless `customers.read`), Service Breakdown, Status History, Payment Summary, `Check In` -> `Start Service` -> `Complete Appointment` lifecycle with confirmation modals, `Appointment Completed` confirmation card, and `Collect Payment` modal (strictly gated by `payments.record`; read-only otherwise).
- `app/(portal)/schedule/page.tsx` — Read-only Weekly Working Hours & Breaks (`Monday`–`Sunday` from `GET /api/v1/staff/me`), Approved/Pending Leaves, and Upcoming Booked Slots.
- `app/(portal)/history/page.tsx` — Paginated, searchable, date- and status-filtered Appointment History scoped to the authenticated stylist.
- `app/(portal)/notifications/page.tsx` — In-app Notifications feed powered by `GET /api/v1/appointments/stylist/notifications` with read/unread persistence and click-through to `/appointments/[id]`.
- `app/(portal)/profile/page.tsx` — Authenticated stylist identity, staff designation, branch assignment, and effective permissions.
- `app/(portal)/customers/page.tsx` — Conditional customer lookup accessible only when `customers.read` is granted.

---

## 3. Backend APIs Added & Hardened
- **`GET /api/v1/staff/me`** (`backend/app/api/v1/staff.py`): Derives `Staff.id` from `Staff.user_id == current_user.id` and returns the authenticated stylist's own profile, weekly schedule (`weekday`, `start_time`, `end_time`, `kind`), and leave records without requiring `staff.manage`.
- **`GET /api/v1/appointments/stylist/notifications`** (`backend/app/api/v1/appointments.py`, `BookingService.get_stylist_notifications`): Queries `AppointmentStatusHistory` + `Appointment` (`status != "pending_payment"`) joined to `DBAppointmentService.staff_id == own_staff_id` for real booking/walk-in/reschedule/cancellation events.
- **`BookingService.update_status` Async Eager-Load Fix** (`backend/app/services/booking_service.py`): Added `.options(selectinload(Appointment.services))` to `select(Appointment)...with_for_update()` to prevent `MissingGreenlet` 500 errors when `_enforce_stylist_own_appointment` checks `appointment.services`.
- **Unconfirmed Booking Filtering** (`BookingService.list_appointments`): Excluded `pending_payment` appointments from default stylist queries (`exclude_unconfirmed=True`).

---

## 4. Verification Summary
- **`npm --prefix frontend-stylist run build`**: Passed (`tsc --noEmit` + `next build`, 13 routes compiled, exit code `0`).
- **Backend `pytest`** (`test_stylist_portal_complete.py`, `test_receptionist_wallet_read_only.py`, `test_notifications_and_reminders.py`): **17 passed**, 0 failed.
- **Live Browser End-to-End Test (`http://localhost:3004`)**:
  - Signed in as `pooja@salon360.com`; verified RBAC sidebar (no `Customers`), `/dashboard`, `/appointments`, `/schedule` (`Monday`–`Sunday` shifts & breaks), `/history`, `/notifications`, `/commissions`, `/profile`.
  - Executed full lifecycle on `/appointments/b276d2d0-459c-417b-b705-5261323c8ecf`: `Check In` (`200 OK`) -> `Start Service` (`200 OK`) -> `Complete Appointment` (`200 OK`), verified `Appointment Completed` card, and confirmed persistence across page reload, `/dashboard`, and `/history` with **0 console errors** and **0 4xx/5xx API errors**.
