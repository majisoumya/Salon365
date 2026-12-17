# Production Deployment & Rollback Checklist

## 1. Database Migration (Completed)
- Applied `database/13_email_jobs_outbox.sql` (`CREATE TABLE IF NOT EXISTS email_jobs` + indexes) to Supabase (`EMAIL_JOBS_TABLE: email_jobs`). Non-destructive; no existing tables altered.

## 2. Environment Variables (`salon365` on Vercel)
- `CRON_SECRET`: Set a strong random secret in Vercel `salon365` Production environment variables to protect `POST /api/v1/notifications/email-jobs/process`.
- Existing SMTP variables (`SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_USE_TLS`, `COMPANY_EMAIL`, `EMAIL_FROM`) remain unchanged.

## 3. Scheduled Cron Trigger (Optional / Recommended for Retry Recovery)
- Call `POST https://salon365.vercel.app/api/v1/notifications/email-jobs/process` with header `Authorization: Bearer <CRON_SECRET>` on a 1–5 minute schedule (via Vercel Pro Cron or an external cron/GitHub Actions/Upstash schedule).

## 4. Deploy & Verify
1. Commit and push changes to `origin main` (after user approval).
2. Confirm `salon365` and `frontend` deployments are `Ready` on Vercel.
3. Book a test appointment on the Customer Website and verify:
   - Instant confirmation UI (`"Confirming Booking..."` -> Step 5)
   - `email_jobs` row transitions `pending` -> `sent`
   - Appointment appears in Owner, Branch Manager, Receptionist, and Stylist portals.

## 5. Rollback
- Revert the commit on `main` and redeploy; the `email_jobs` table is additive and does not break prior code.
