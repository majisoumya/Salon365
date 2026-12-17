# Durable Email Queue Architecture

## Components
1. **Transactional Outbox Table (`email_jobs`):**
   - Defined in `backend/app/models/notification.py` (`EmailJob`) and `database/13_email_jobs_outbox.sql` (applied to Supabase).
   - Stores `recipient_email`, `template_type`, pre-rendered `payload` (JSONB), `status` (`pending | processing | sent | failed`), `attempt_count`, `max_attempts`, `next_retry_at`, `last_attempted_at`, `sent_at`, `last_error`, and unique `idempotency_key`.
2. **Immediate Non-Blocking Dispatch (`BackgroundTasks`):**
   - `PublicBookingService.create_booking` enqueues `EmailJob` and schedules `EmailJobService.process_job_in_background(job_id)` via FastAPI `BackgroundTasks` so emails send immediately after `201 Created` returns.
3. **Durable Retry & Recovery Endpoint (`POST /api/v1/notifications/email-jobs/process`):**
   - Protected by `CRON_SECRET` (`Authorization: Bearer <CRON_SECRET>` or `X-Cron-Secret`).
   - Uses `FOR UPDATE SKIP LOCKED` so concurrent workers never double-send, and recovers `processing` jobs stuck for >5 minutes.
4. **Monitoring Endpoint (`GET /api/v1/notifications/email-jobs/stats`):**
   - Protected by `conversations.read`, returns `{pending, processing, sent, failed}` counts scoped to `organization_id`.
