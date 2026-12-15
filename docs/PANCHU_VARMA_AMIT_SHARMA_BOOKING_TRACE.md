# Panchu Varma — Amit Sharma Booking Trace (Phase 1)

**Date:** 2026-12-13  
**Issue:** Public landing page booking for customer **Panchu Varma** with stylist **Amit Sharma** did not appear in Amit Sharma's Stylist Portal dashboard.

---

## 1. Exact Original Database Record

- **Customer ID:** `5edc65e6-1779-4d6b-b581-09c19ab83ef7` (`panchu varma`)
- **Appointment ID:** `9896581d-71e1-4ac1-b059-9575c71628b4`
- **Branch ID:** `f4493a11-c846-4a04-a462-abed1f89d78a` (`Kolkata Flagship`)
- **Service ID:** `94f93ac9-096a-4381-b89f-fcd52ada815c`
- **Start / End Time:** `2026-12-18 09:15:00+00:00` to `2026-12-18 12:15:00+00:00` (`14:45`–`17:45` IST)
- **Created At:** `2026-12-13 13:50:51.573345+00:00`
- **Booking Source:** `web` (Public Customer Landing Page)
- **Appointment Status:** `pending_payment`
- **Pricing / Deposit:** `grand_total = 12000.00`, `advance_required = 5800.00`, `advance_paid = 0.00`, `balance_due = 11800.00`
- **Payment Record:** `44711777-1f69-48da-b6e3-27a122236415` (`status = pending`, `amount = 5800.00`, `gateway = test_mode`, `payment_url = /payments/checkout?payment_id=44711777-1f69-48da-b6e3-27a122236415&link_id=plink_test_44711777`)

---

## 2. Stylist Identity & Branch Verification

- **Assigned `staff_id` in `appointment_services`:** `f05ea10a-97b3-4d61-b0a3-2e4378021a5a` (`Amit Sharma`, `svc_status = booked`)
- **Linked `Staff.user_id`:** `1e1caef0-363f-4b44-bb1d-dcfe2c95c7bc`
- **Linked `Staff.branch_id`:** `f4493a11-c846-4a04-a462-abed1f89d78a`
- **User Account (`users`):** `1e1caef0-363f-4b44-bb1d-dcfe2c95c7bc` (`amit@salon360.com`, `is_active = True`)
- **Role Assignment (`user_branch_roles`):** `[('stylist', 'f4493a11-c846-4a04-a462-abed1f89d78a')]`

---

## 3. Exact Root Cause

1. **Stylist ID & Branch Mapping are 100% Valid:** `appointment_services.staff_id` (`f05ea10a-...`) correctly points to Amit Sharma's `Staff` row, which is linked to `User` `1e1caef0-...` (`amit@salon360.com`) in branch `f4493a11-...`.
2. **Status Exclusion in Backend & Stylist Portal (`pending_payment`):**
   - Because the booked service requires an advance deposit (`advance_required = ₹5,800.00`), `PublicBookingService` created the appointment with `status = "pending_payment"` (holding Amit Sharma's slot via GiST `no_staff_overlap`, while awaiting advance checkout).
   - `BookingService.list_appointments` (`backend/app/services/booking_service.py`) had `exclude_unconfirmed=(is_stylist_only and not status_filter)`, which executed `WHERE Appointment.status != 'pending_payment'` for Stylists (and `frontend-stylist` also filtered `.filter(a => a.status !== "pending_payment")`).
   - Meanwhile, Owner, Branch Manager, and Receptionist portals do NOT apply `exclude_unconfirmed`, so they see `9896581d-71e1-4ac1-b059-9575c71628b4`, while Amit Sharma's Stylist Portal hid it completely.
3. **Default Date Filter on Stylist Dashboard (`today` vs `week`/`upcoming`):**
   - `frontend-stylist/app/(portal)/dashboard/page.tsx` defaulted `datePreset` to `"today"` (`2026-12-13`), whereas Panchu Varma's appointment is scheduled for `2026-12-18` (5 days ahead).
