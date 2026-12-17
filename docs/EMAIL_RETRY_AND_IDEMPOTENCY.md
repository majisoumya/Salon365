# Email Retry & Idempotency Strategy

## Idempotency
- Every booking confirmation email job uses `idempotency_key = "email:booking_confirmation:{appointment_id}:v{version}"` with a `UNIQUE` database constraint.
- `EmailJobService.enqueue_booking_confirmation` uses PostgreSQL `ON CONFLICT (idempotency_key) DO NOTHING`, ensuring duplicate triggers never enqueue duplicate emails.
- `PublicBookingService` passes `skip_email=True` to `NotificationService.on_booking_confirmed` so WhatsApp dispatch never sends a duplicate email.

## Exponential Backoff & Permanent Failure
- `max_attempts = 5` (configurable).
- On transient SMTP error/timeout, `status` returns to `'pending'` with `next_retry_at = now + min(900s, 2^attempt_count * 15s)` (`30s`, `60s`, `120s`, `240s`).
- Once `attempt_count >= max_attempts`, `status` transitions to `'failed'` and `last_error` is preserved for operator inspection.
