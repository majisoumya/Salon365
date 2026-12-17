# Booking & Email Performance Report

| Stage / Metric | Before Optimization | After Optimization |
| --- | --- | --- |
| Notification/Email wait inside `POST /public/bookings` | Up to `18,000 ms` blocking (`asyncio.wait_for(..., timeout=18.0)`) | **`0 ms` blocking** (enqueued to `email_jobs` + `BackgroundTasks`) |
| Post-commit 4-`selectinload` `Appointment` reload | 1 extra DB round-trip (`~485–500 ms`) | **Eliminated** (built from in-memory entities) |
| Email durability & retry | None (silent drop on SMTP timeout/error) | **Durable `email_jobs` outbox** with `FOR UPDATE SKIP LOCKED` + exponential backoff |
| Frontend duplicate-click & retry safety | No client `idempotency_key` | **Stable `web-<uuid>` `idempotency_key`** + `"Confirming Booking..."` lock |
