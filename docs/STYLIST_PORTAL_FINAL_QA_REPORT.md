# Stylist Portal Final QA Report

**Date:** 2026-12-13  
**Environment:** Local FastAPI (`http://localhost:8000`) + Next.js (`http://localhost:3004`) + Pytest isolated FastAPI `TestClient` suite

---

## 1. Module-Wise PASS / FAIL Status

| Module / Workflow | Status | Verification Evidence |
|---|---|---|
| **Authentication & Role Gate (`/login`)** | **PASS** | Signed in as `pooja@salon360.com` (`stylist` at `KOL01`); sidebar reflects exact 3 default permissions (`appointments.read`, `appointments.status`, `commissions.view`). |
| **Stylist Dashboard (`/dashboard`)** | **PASS** | All 6 KPI cards (`Today`, `Upcoming`, `Checked In`, `In Progress`, `Completed`, `Payment Due`), date presets, status/search filters, and 10s + `BroadcastChannel` sync verified (`200 OK`, 0 console errors). |
| **Assigned Appointments & Sync (`/appointments`)** | **PASS** | Confirmed walk-in bookings (`#f5d3cfd6`, `#b276d2d0`) loaded automatically; `pending_payment` unconfirmed bookings excluded from stylist view. |
| **Stylist Isolation (Cross-Stylist Access)** | **PASS** | `test_stylist_isolation_blocks_other_stylist_appointment` verified `403 PERMISSION_DENIED` on both `GET /appointments/{id}` and `PATCH /appointments/{id}/status` for another stylist's appointment. |
| **Appointment Details (`/appointments/[id]`)** | **PASS** | Customer info (phone masked without `customers.read`), service breakdown, status history, and payment summary verified (`200 OK`). |
| **Customer Check-In (`confirmed` -> `checked_in`)** | **PASS** | Live browser transition on `#b276d2d0` returned `200 OK`; status updated to `Checked In`. |
| **Start Service (`checked_in` -> `in_service`)** | **PASS** | Live browser transition on `#b276d2d0` returned `200 OK`; status updated to `In Progress`. |
| **Complete Appointment (`in_service` -> `completed`)** | **PASS** | Live browser transition on `#b276d2d0` returned `200 OK`; `Appointment Completed` card rendered and persisted across reload, `/dashboard`, and `/history`. Invalid direct jump `confirmed -> completed` rejected with `400` in pytest. |
| **Payment Read-Only & Collection RBAC** | **PASS** | Live browser confirmed 0 `Collect Payment` buttons for default Stylist without `payments.record`. Pytest verified `403` on `POST /payments/record-offline` without `payments.record` and `200` when granted. |
| **Appointment History (`/history`)** | **PASS** | Search, date/status filters, pagination, and persisted `Completed` state verified (`200 OK`). |
| **My Schedule & Leaves (`/schedule`)** | **PASS** | `GET /api/v1/staff/me` (`200 OK`) rendered `Monday`–`Sunday` shifts (`10:00:00 – 19:00:00`) and breaks (`13:30:00 – 14:30:00`) cleanly. |
| **In-App Notifications (`/notifications`)** | **PASS** | `GET /api/v1/appointments/stylist/notifications` (`200 OK`) displayed real walk-in events with read/unread state and click-through. |
| **My Commissions (`/commissions`) & Profile (`/profile`)** | **PASS** | Both routes loaded `200 OK` with 0 console errors. |
| **Production Build & Backend Suite** | **PASS** | `npm --prefix frontend-stylist run build` exited `0`; `pytest` (`17 passed`) exited `0`. |

---

## 2. Unresolved Blockers
- None. All identified issues (`MissingGreenlet` 500 in `BookingService.update_status` and `weekday`/`kind` mapping in `/schedule`) were resolved and re-verified.
