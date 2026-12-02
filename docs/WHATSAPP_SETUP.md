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
