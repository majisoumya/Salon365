# Email Delivery Root Cause Analysis

## Why Confirmation Emails Were Delayed or Lost
1. **No Durable Outbox Table:** `Notification` (`chk_notif_channel`) only tracked `'whatsapp'` and `'staff_dashboard'`. Email sends were not persisted in PostgreSQL.
2. **Synchronous `smtplib` Timeout:** `NotificationService.send_booking_confirmation_email` ran `smtplib.SMTP(smtp.gmail.com, 587, timeout=7)` wrapped in `asyncio.wait_for(..., timeout=8.0)`. If SMTP took >8s or failed transiently on Vercel, the exception was logged as a warning and the email was silently dropped with zero retries.
3. **Blocking Booking Request:** Because email dispatch was inside the `18s` `asyncio.wait_for` block of `POST /api/v1/public/bookings`, slow SMTP directly stalled customer booking confirmation (and contributed to `30s` Vercel timeouts).
