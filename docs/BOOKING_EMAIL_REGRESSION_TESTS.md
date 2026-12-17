# Booking & Email Regression Test Report

## Automated Backend Suite (`pytest`)
Command: `python -m pytest backend\tests\test_public_booking.py backend\tests\test_notifications_and_reminders.py -v`
Result: **18 passed** (`1.30s`) after final edits:
- `test_public_booking_zero_advance_confirmed` — PASSED
- `test_public_booking_advance_required_pending_payment` — PASSED
- `test_public_booking_conflict_rejected_409` — PASSED
- `test_api_public_booking_endpoint` — PASSED
- `test_api_calendar_ics_download` — PASSED
- `test_public_booking_releases_checkout_hold_id` — PASSED
- `test_email_job_service_processes_and_retries_with_backoff` — PASSED
- `test_email_jobs_cron_endpoint_requires_secret` — PASSED
- Plus all 10 existing notification/reminder/RBAC tests — PASSED

## Customer Website Build (`frontend`)
Command: `npm run build`
Result: **Passed** (`7/7` static/dynamic pages built cleanly; `/book` compiled at `177 B` / `123 kB` First Load JS).
