# Stylist Portal Initial Audit

**Date:** 2026-12-13  
**Scope:** `frontend-stylist`, shared `@salon360/portal-shared`, and shared FastAPI backend (`backend/app`)

---

## 1. Existing Architecture Inspected

### Frontend (`frontend-stylist`)
- **Framework:** Next.js 14 App Router (`frontend-stylist`) sharing `@salon360/portal-shared` (`PortalShell`, `PortalLoginView`, `usePortalAuth`, `PortalCard`, `PortalStatCard`, `PortalBadge`, `PortalButton`, `PortalInput`, `PortalPageHeader`, `PortalSkeletonCard`).
- **Existing Routes:**
  - `/` (`app/page.tsx`) -> redirects to `/schedule`.
  - `/login` (`app/(auth)/login/page.tsx`) -> `PortalLoginView` (enforces `stylist` role portal access).
  - `/schedule` (`app/(portal)/schedule/page.tsx`) -> Basic schedule list with 10s polling, `Check In`, `Start Service`, `Complete`, and inline detail box.
  - `/commissions` (`app/(portal)/commissions/page.tsx`) -> Personal commission summary via `GET /api/v1/commissions/summary`.
- **Navigation (`app/(portal)/layout.tsx`):** Only 2 items: `My Schedule` (`/schedule`) and `My Commissions` (`/commissions`).

### Backend & RBAC (`backend/app`)
- **Stylist Default Permissions (`backend/app/core/permissions.py`):**
  - `appointments.read`
  - `appointments.status`
  - `commissions.view`
  - *(3 baseline permissions; Owner can dynamically grant/revoke additional permissions such as `payments.read`, `payments.record`, `customers.read`, `customers.write`.)*
- **Appointment Isolation (`backend/app/services/booking_service.py`):**
  - `BookingService._resolve_stylist_scope` derives `own_staff_id` from `Staff.user_id == user.id`.
  - `list_appointments` filters strictly by `staff_id = own_staff_id`.
  - `get_appointment` and `update_status` call `_enforce_stylist_own_appointment`, returning `403 PERMISSION_DENIED` if the stylist is not assigned to the appointment.
  - `VALID_STATUS_TRANSITIONS`: `pending_payment -> {confirmed, cancelled, expired}`, `confirmed -> {checked_in, cancelled, no_show}`, `checked_in -> {in_service, cancelled}`, `in_service -> {completed, cancelled}`.
  - `update_status` blocks `cancelled` and `no_show` unless the user holds `appointments.write`.
- **Payments (`backend/app/api/v1/payments.py`):**
  - `GET /api/v1/payments` requires `payments.read`.
  - `POST /api/v1/payments/record-offline` requires `payments.record`.
  - `POST /api/v1/payments/{id}/refund` requires `payments.refund`.
- **Staff & Schedule (`backend/app/api/v1/staff.py`):**
  - All endpoints (`GET /staff/{id}`, `GET /staff/{id}/schedule`, `GET /staff/{id}/leave`) currently require `staff.manage`, which a default Stylist does not have.
- **Notifications (`backend/app/api/v1/notifications.py`):**
  - `GET /api/v1/notifications` requires `conversations.read` and returns outbound customer WhatsApp/email logs, not stylist appointment event notifications.

---

## 2. Gaps Identified

| Area | Status | Gap / Action Needed |
|---|---|---|
| **Dashboard (`/dashboard`)** | Missing | Create dedicated Stylist Dashboard with live backend KPI cards (Today, Upcoming, Completed, Pending, Checked-In, In Progress, Payment Pending), date/status/search filters, and real-time sync. |
| **My Appointments (`/appointments`)** | Missing | Create filterable, searchable appointment management page for assigned appointments. |
| **Appointment Details (`/appointments/[id]`)** | Missing | Create full appointment detail page showing customer details, service breakdown, payment status/balance, `Check In`, `Start Service`, `Collect Payment` (if `payments.record`), and `Complete Appointment` with confirmation dialogs. |
| **Appointment History (`/history`)** | Missing | Create searchable, date-filtered, status-filtered, paginated appointment history page. |
| **My Schedule (`/schedule`)** | Partial | Upgrade to show read-only working hours, breaks, approved leaves, weekly/daily schedule, and assigned appointments using `GET /api/v1/staff/me`. |
| **Notifications (`/notifications`)** | Missing | Add backend `GET /api/v1/appointments/stylist/notifications` (derived from `Appointment` + `AppointmentStatusHistory` for `own_staff_id`) and `/notifications` UI with read/unread state & click-through. |
| **My Profile (`/profile`)** | Missing | Create profile page showing user account, linked staff profile, branch, effective permissions, and read-only schedule summary. |
| **Self Staff Endpoint (`GET /staff/me`)** | Missing | Add `GET /api/v1/staff/me` in `backend/app/api/v1/staff.py` so Stylists can read their own staff profile, working hours, breaks, and leaves without needing `staff.manage`. |
| **Stylist Visibility into `pending_payment`?** | Needs Care | Dashboard/sync must only surface confirmed/active appointments (not unconfirmed/abandoned bookings) and prevent duplicate entries during polling/sync. |
| **Cross-Portal Payment Isolation** | Needs Verification | Ensure `payments.record` / `payments.read` enforce branch access and prevent overpayment or duplicate submissions. |
