# Salon360 — Vercel Environment Variables Inventory

> **Security Rule:** Never expose private secrets via `NEXT_PUBLIC_*` variables. Never commit `.env` files to GitHub.

## 1. Backend Project (`salon360-api`, Root: `backend`)

### Core & Security (Private)
- `APP_ENV=production`
- `APP_NAME=Salon360 Platform`
- `APP_BASE_URL=https://salon360-customer.vercel.app` *(or your custom domain)*
- `API_BASE_URL=https://salon360-api.vercel.app`
- `ALLOWED_ORIGINS=https://salon360-customer.vercel.app,https://salon360-owner.vercel.app,https://salon360-manager.vercel.app,https://salon360-reception.vercel.app,https://salon360-stylist.vercel.app`
- `SECRET_KEY=<32+ char random secret>`
- `JWT_SECRET=<32+ char random secret>`
- `JWT_ALGORITHM=HS256`
- `ACCESS_TOKEN_TTL_MINUTES=15`
- `REFRESH_TOKEN_TTL_DAYS=30`
- `COOKIE_DOMAIN=localhost` *(leave as `localhost` or omit so `domain=None` host-only cookies work on each portal's `.vercel.app` domain via Next.js rewrites; set to `.yourdomain.com` only if all portals share one custom apex domain)*
- `COOKIE_SECURE=true` *(required when `APP_ENV=production`)*

### Supabase PostgreSQL (Private)
- `DATABASE_URL=postgresql+asyncpg://<user>:<password>@<pooler-host>:6543/postgres` *(Use Supabase **Transaction Pooler** port `6543`)*
- `DATABASE_SSL_MODE=require`

### AI Provider (Private)
- `LLM_PROVIDER=openai_compat` *(or `anthropic` / `fake`)*
- `LLM_API_KEY=<provider-api-key>`
- `LLM_MODEL_RECEPTIONIST=gpt-4o-mini`
- `LLM_MODEL_OWNER=gpt-4o`
- `LLM_BASE_URL=https://api.openai.com/v1`

### Payments — Razorpay (Private)
- `PAYMENT_PROVIDER=razorpay` *(or `fake` for staging)*
- `RAZORPAY_KEY_ID=<rzp_live_...>`
- `RAZORPAY_KEY_SECRET=<razorpay-secret>`
- `RAZORPAY_WEBHOOK_SECRET=<razorpay-webhook-secret>`

### WhatsApp Cloud API (Private)
- `WHATSAPP_PROVIDER=cloud_api` *(or `fake` until Meta credentials are ready)*
- `WHATSAPP_API_VERSION=v21.0`
- `WHATSAPP_COMPANY_PHONE=8670430881`
- `WHATSAPP_ACCESS_TOKEN=<meta-permanent-token>`
- `WHATSAPP_PHONE_NUMBER_ID=<meta-phone-number-id>`
- `WHATSAPP_BUSINESS_ACCOUNT_ID=<meta-waba-id>`
- `WHATSAPP_APP_SECRET=<meta-app-secret>`
- `WHATSAPP_VERIFY_TOKEN=<custom-webhook-verify-token>`

### Transactional Email — SMTP (Private)
- `EMAIL_PROVIDER=smtp`
- `SMTP_HOST=smtp.gmail.com`
- `SMTP_PORT=587`
- `SMTP_USERNAME=<smtp-user>`
- `SMTP_PASSWORD=<app-password>`
- `SMTP_USE_TLS=true`
- `COMPANY_EMAIL=lucifer404mental@gmail.com`
- `EMAIL_FROM=Salon360 <lucifer404mental@gmail.com>`

---

## 2. Frontend Projects (All 5 Portals)

Set the following on **each** of `salon360-customer`, `salon360-owner`, `salon360-manager`, `salon360-reception`, and `salon360-stylist`:

| Variable | Value | Scope | Purpose |
|---|---|---|---|
| `API_INTERNAL_URL` | `https://salon360-api.vercel.app` | Server / Build | Destination for Next.js `rewrites()` `/api/v1/:path*` |
| `NEXT_PUBLIC_API_BASE_URL` | `/api/v1` | Public (Browser) | Same-origin API prefix routed through Next.js rewrites |

> Optional: `salon360-customer` (`frontend`) may also set `NEXT_PUBLIC_RAZORPAY_KEY_ID` if Razorpay Checkout is initialized client-side (public key ID only; never `RAZORPAY_KEY_SECRET`).
