# Booking Performance Optimization

## Backend Changes
- **`backend/app/api/v1/public_booking.py`:** Injects FastAPI `BackgroundTasks` into `PublicBookingService.create_booking`.
- **`backend/app/services/public_booking_service.py`:**
  - Removed the blocking `18.0s` `asyncio.wait_for` notification wait from the HTTP response path.
  - Enqueues a durable `EmailJob` row (`<50 ms`) and schedules both email delivery and WhatsApp/reminder dispatch via `BackgroundTasks`.
  - Batched `BranchService` lookups for multi-service requests.
  - Reused already-loaded `Branch`, `Customer`, `Service`, and `Staff` objects in `PublicBookingService._build_response(...)` instead of executing a post-commit 4-`selectinload` reload.
  - Preserved GiST `no_staff_overlap` conflict protection (`409`), inline customer registration/update, wallet FEFO debit, and Razorpay advance link generation.

## Frontend Changes
- **`frontend/app/book/page.tsx`:**
  - Generates a stable `bookingIdemKeyRef` (`web-<uuid>`) per booking attempt so retries never create duplicate appointments.
  - Disables the button while `isSubmitting` is true and displays `"Confirming Booking..."`.
  - Immediately renders the confirmation screen (or redirects to `payment_url` if `pending_payment`) without waiting for email delivery.
