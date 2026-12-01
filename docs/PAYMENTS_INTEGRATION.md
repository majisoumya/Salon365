# Salon360 Payment Gateway Integration & Setup Guide

## 1. Current Integration Status

- **Interface & Adapter Architecture:** Complete (`PaymentProvider`, `RazorpayPaymentProvider`, `TestPaymentProvider`, `PaymentService`).
- **Active Environment Mode:** Currently running in **safe test mode** (`PAYMENT_PROVIDER=fake`, `RAZORPAY_KEY_ID=rzp_test_placeholder`) because live/sandbox Razorpay secrets (`RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`) have not been provisioned in `.env`.
- **Do Not Claim Live Mode:** Live payment processing requires merchant KYC approval and valid Razorpay API + webhook keys configured in the deployment environment.

---

## 2. Security & Trust Boundaries (PCI SAQ-A)

1. **Hosted Links Only:** Customers pay through gateway-hosted payment links (`PaymentLinkResult.payment_url`). No card numbers, CVVs, or expiries are collected, transmitted, or stored on Salon360 servers (`sanitize_payment_payload` explicitly strips PCI-sensitive keys if ever received in webhook payloads).
2. **Trusted Confirmation Rule:** Neither the frontend return page (`/payments/checkout`) nor any AI assistant tool can mark a booking or payment as `paid`. State transitions to `paid` occur strictly via:
   - Cryptographically signed gateway webhooks (`POST /api/v1/payments/webhook/{provider}` using raw body HMAC-SHA256 verification),
   - Authoritative backend-to-gateway polling (`POST /api/v1/payments/{id}/verify` or `/public/{id}/sync`), or
   - Authorized staff offline counter settlement (`POST /api/v1/payments/record-offline`).

---

## 3. Enabling Razorpay Sandbox or Live Mode

Set the following environment variables in `.env` (never commit real secrets to Git):

```env
PAYMENT_PROVIDER=razorpay
RAZORPAY_KEY_ID=rzp_test_xxxxxxxxxxxxxx        # Use rzp_live_... in production
RAZORPAY_KEY_SECRET=xxxxxxxxxxxxxxxxxxxxxxxx
RAZORPAY_WEBHOOK_SECRET=whsec_xxxxxxxxxxxxxxxx
```

### Webhook Configuration in Razorpay Dashboard

1. Register the backend webhook endpoint:
   - `https://<your-api-domain>/api/v1/payments/webhook/razorpay`
2. Set the secret to match `RAZORPAY_WEBHOOK_SECRET`.
3. Subscribe to the following events:
   - `payment_link.paid`
   - `payment_link.expired`
   - `payment_link.cancelled`
   - `payment.captured`
   - `payment.failed`
   - `refund.processed`
   - `refund.failed`

Verify active configuration safely (without exposing secrets) via:
- `GET /api/v1/payments/gateway-status`

---

## 4. Reliability, Failure & Edge-Case Handling

| Scenario | Implemented Behavior |
|---|---|
| **Invalid Webhook Signature** | Rejected with `HTTP 400` (`INVALID_SIGNATURE`); zero DB state mutation. |
| **Duplicate Webhook Delivery** | Enforced via unique `(provider, event_id)` in `webhook_events` + `Payment.status` guard -> returns `200 OK` (`ignored_duplicate`). |
| **Amount / Currency Mismatch** | Appointment is **not** confirmed; creates an open `PaymentReconciliationException` (`amount_mismatch`). |
| **Out-of-Order `payment.failed` After `paid`** | Ignored safely (`ignored_out_of_order`); payment and booking remain confirmed. |
| **Late `paid` After Link Expiry** | If appointment slots remain free, auto-reconfirms and logs a resolved exception; if slot was taken or booking cancelled, logs an open exception for staff refund/wallet credit without double-booking. |
| **Delayed Webhooks** | Staff or return page invokes `POST /api/v1/payments/{id}/verify` (or `/public/{id}/sync`) to poll gateway status directly. |
| **Stale Unpaid Links** | `POST /api/v1/payments/expire-stale` expires overdue links and cancels unpaid `appointment_services` slots so `no_staff_overlap` frees availability. |
| **Refunds** | `POST /api/v1/payments/{id}/refund` validates net refundable balance, enforces `Idempotency-Key`, records `refunds` + `payment_transactions` rows. |
| **Reconciliation** | `POST /api/v1/payments/reconcile` compares local `payments` against gateway settlement records in range and logs discrepancies to `payment_reconciliation_exceptions`. |
