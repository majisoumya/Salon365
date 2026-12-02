# Salon360 WhatsApp Integration Setup & Webhook Guide (Step 18)

## 1. Architecture Overview
- **Primary Provider**: Meta WhatsApp Business Platform (Cloud API v21.0)
- **Provider Abstraction**: `backend/app/services/whatsapp/provider.py` defines the `WhatsAppProvider` contract so switching BSPs (Meta Cloud API, Gupshup, Twilio, Interakt) only requires swapping one adapter.
- **Safe Sandbox Mode**: When `WHATSAPP_PROVIDER=fake` (default for local dev & tests), `FakeWhatsAppProvider` simulates signed Meta webhooks, outbound messages, retries, and status updates with zero external credentials required.

## 2. Environment Variables
Configure in `.env` (never commit secrets):

| Variable | Description | Default / Dev |
|---|---|---|
| `WHATSAPP_PROVIDER` | `"fake"` (sandbox) or `"meta_cloud"` (live) | `fake` |
| `WHATSAPP_API_VERSION` | Meta Graph API version | `v21.0` |
| `WHATSAPP_ACCESS_TOKEN` | Permanent System User token from Meta Business Manager | `""` |
| `WHATSAPP_PHONE_NUMBER_ID` | Default Meta Phone Number ID (override per branch via `branches.whatsapp_phone_number_id`) | `""` |
| `WHATSAPP_BUSINESS_ACCOUNT_ID` | Meta WABA ID | `""` |
| `WHATSAPP_APP_SECRET` | Meta App Secret used for `X-Hub-Signature-256` HMAC verification | `""` |
| `WHATSAPP_VERIFY_TOKEN` | Secret string verified during Meta webhook subscription handshake | `dev-wa-webhook-verify-token` |

## 3. Meta App & Webhook Configuration
1. Verify Meta Business Manager and create/link a WhatsApp Business Account (WABA).
2. Assign each physical salon branch its Meta `whatsapp_phone_number_id` in **Branches & Operations -> Branch Profile** so inbound messages automatically route to the matching branch.
3. Configure the Meta App Webhook Callback URL:
   - **Callback URL**: `https://<your-api-domain>/api/v1/webhooks/whatsapp`
   - **Verify Token**: Must match `WHATSAPP_VERIFY_TOKEN`.
   - **Subscribed Fields**: Subscribe to `messages` (covers both inbound messages and delivery `statuses`).
4. `GET /api/v1/webhooks/whatsapp` verifies `hub.mode=subscribe` and `hub.verify_token` using constant-time comparison and echoes `hub.challenge`.
5. `POST /api/v1/webhooks/whatsapp` validates `X-Hub-Signature-256` (`sha256=<hex>`) over raw request bytes before parsing or persisting.

## 4. Policies & Compliance Enforced
- **24-Hour Customer-Service Window**: Free-form (`text`) and `interactive` button replies are allowed only when `whatsapp_conversations.last_inbound_at` is within 24 hours; outside the window, `WhatsAppService.send_message` blocks free-form sends (`OUTSIDE_24H_WINDOW`) and requires a registered approved template.
- **Opt-Out / Opt-In Keywords**: Inbound `STOP`, `UNSUBSCRIBE`, `CANCEL PROMO`, `OPT-OUT` immediately set `customers.marketing_opt_in = false` and record `marketing_opt_out_at`.
- **Idempotency & Retries**:
  - Inbound messages deduplicate via `whatsapp_messages.wa_message_id` and `webhook_events(provider, event_id)`.
  - Outbound sends accept `idempotency_key` and retry transient `429`/5xx/network errors with exponential backoff while failing fast on permanent errors.
  - Status callbacks (`sent` -> `delivered` -> `read` / `failed`) ignore duplicate or stale out-of-order updates.
- **PII-Safe Logging & Webhook Storage**: Application logs mask phone numbers to the last 4 digits (`***1234`) and never log raw message bodies or tokens. `webhook_events.payload` redacts text bodies, profile names, and phone numbers.

---

## 5. Step 21 Template Approval & Credentials Dependencies

### 5.1 Required Meta Business Manager Credentials (Live Mode)
To transition from `WHATSAPP_PROVIDER=fake` to `WHATSAPP_PROVIDER=meta_cloud`, you MUST supply:
1. Verified **Meta Business Manager** & **WhatsApp Business Account (WABA)** (`WHATSAPP_BUSINESS_ACCOUNT_ID`).
2. Approved business display name and live phone number (`WHATSAPP_PHONE_NUMBER_ID` or per-branch `branches.whatsapp_phone_number_id`).
3. Permanent System User token with `whatsapp_business_messaging` and `whatsapp_business_management` scopes (`WHATSAPP_ACCESS_TOKEN`).
4. Meta App Secret (`WHATSAPP_APP_SECRET`) for webhook signature checks and `WHATSAPP_VERIFY_TOKEN` for subscription handshake.

### 5.2 Meta Template Approval Catalogue
Outside the 24-hour customer service window (e.g., 24h/2h appointment reminders, verified payment confirmations, dashboard bookings, cancellations, reschedules, and staff escalation alerts), Meta requires pre-approved templates in `APPROVED` state inside WABA Manager matching the exact ordered positional body variables (`{{1}}`, `{{2}}`, ...):

| Internal Key (`TEMPLATE_REGISTRY`) | Meta Template Name | Category | Ordered Parameters (`{{1}}`, `{{2}}`, ...) | Trigger Condition |
|---|---|---|---|---|
| `booking_confirmation` | `salon360_booking_confirmation` | Utility | `customer_name`, `service_name`, `appointment_time`, `branch_name` | Confirmed booking (`status == 'confirmed'`) |
| `payment_link` | `salon360_payment_link` | Utility | `customer_name`, `amount`, `payment_url` | Advance payment link issued (`status == 'pending'`) |
| `payment_verified` | `salon360_payment_verified` | Utility | `customer_name`, `amount`, `service_name`, `appointment_time` | Verified gateway capture (`status == 'paid'`) |
| `payment_failed` | `salon360_payment_failed` | Utility | `customer_name`, `service_name`, `failure_note` | Gateway reported payment failure (`status == 'failed'`) |
| `appointment_reminder_24h` | `salon360_reminder_24h` | Utility | `customer_name`, `service_name`, `appointment_time`, `branch_name` | 24h before local branch start time |
| `appointment_reminder_2h` | `salon360_reminder_2h` | Utility | `customer_name`, `service_name`, `appointment_time` | 2h before local branch start time |
| `booking_rescheduled` | `salon360_booking_rescheduled` | Utility | `customer_name`, `service_name`, `new_appointment_time`, `branch_name` | Booking moved to new slot/version |
| `booking_cancelled` | `salon360_booking_cancelled` | Utility | `customer_name`, `appointment_time`, `outcome_summary` | Booking cancelled with policy outcome |
| `staff_escalation_alert` | `salon360_staff_escalation` | Utility | `branch_name`, `customer_phone`, `reason`, `summary` | Escalated AI turn or late payment exception |
| `wallet_expiry_reminder` | `salon360_wallet_expiry` | Utility | `customer_name`, `amount`, `expiry_date` | Wallet credit expiring soon |

### 5.3 Reminder Scheduler, Retries & Delivery Tracking
- **Timezone-Aware Scheduling**: Reminders convert `appointment.start_at` into `branch.timezone`, subtract `notifications.reminder_offsets_hours` (default `[24, 2]`), store `scheduled_for` in UTC, and bind `dedupe_key = "reminder:{appt_id}:v{version}:{offset}h"`.
- **Reschedule & Cancellation Safety**: Rescheduling cancels prior pending reminders and creates fresh rows for the incremented `appointment.version`. Cancellations or terminal transitions cancel all pending reminders immediately.
- **Background Execution**: Run Celery worker & beat for periodic processing (`5` minute interval):
  ```bash
  celery -A app.workers.celery_app worker --loglevel=info
  celery -A app.workers.celery_app beat --loglevel=info
  ```
  Or trigger manually in sandbox/ops via `POST /api/v1/notifications/reminders/process`.
- **Retry Backoff & Status Callbacks**: Transient provider failures transition notifications to `status='queued'` with exponential backoff (`1m`, `2m`, `4m`, up to `max_retries=3`). Permanent failures (`META_NOT_CONFIGURED`, `131026`, `132000`, `132001`, etc.) mark `status='failed'` immediately. Delivery callbacks (`sent` → `delivered` → `read` / `failed`) update both `whatsapp_messages` and `notifications`.
- **Staff Escalation Channel**: Configure `notifications.staff_escalation_phones` in branch/org settings (E.164 list) to send immediate `staff_escalation_alert` WhatsApp messages alongside the dashboard escalation queue (`GET /api/v1/notifications/escalations`).

