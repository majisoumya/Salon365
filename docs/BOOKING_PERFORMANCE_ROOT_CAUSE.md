# Booking Performance Root Cause Analysis

## Measured Bottlenecks
1. **Synchronous 18-Second Notification Block on Vercel (`backend/app/services/public_booking_service.py`):**
   - `PublicBookingService.create_booking` previously executed `await asyncio.wait_for(_dispatch_notifications_bg(...), timeout=18.0)` when `VERCEL` was set, forcing the customer's `POST /api/v1/public/bookings` HTTP request to wait for a new DB session, WhatsApp Cloud API retries, and synchronous `smtplib.SMTP` (`smtp.gmail.com:587`).
2. **Redundant Post-Commit Reload & Per-Service Queries:**
   - After committing the appointment, `create_booking` executed a 4-`selectinload` `Appointment` reload (`app_res`) even though `Branch`, `Customer`, `Service`, and `Staff` were already loaded in memory.
   - Multi-service bookings queried `BranchService` one item at a time.
3. **Frontend Retry Safety:**
   - `frontend/app/book/page.tsx` did not attach a client `idempotency_key` to `POST /api/v1/public/bookings` and lacked a `"Confirming Booking..."` processing label.
