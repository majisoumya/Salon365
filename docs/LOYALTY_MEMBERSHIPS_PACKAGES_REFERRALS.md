# Step 24 — Loyalty, Memberships, Prepaid Packages & Referrals

## Implemented Scope (Approved P1 & Foundation)

### 1. Loyalty Points (`loyalty_accounts`, `loyalty_transactions`)
- **Configurable Rules (`GET / PUT /api/v1/loyalty/settings`):** `loyalty.enabled`, `loyalty.spend_unit_amount` (₹ step), `loyalty.points_per_unit`, `loyalty.point_value_inr`, `loyalty.min_redeem_points`, `loyalty.max_redeem_percent_of_bill`, `loyalty.points_expiry_days`.
- **Automatic Earning:** Completing an appointment (`BookingService.update_status(..., "completed")`) awards points idempotently (`idempotency_key = "appt_earn:<appointment_id>"`) and updates customer tier (`standard` -> `silver` -> `gold` -> `platinum`).
- **Checkout Redemption & Reversals:** `POST /api/v1/customers/{id}/loyalty/redeem` validates program status, minimum redemption threshold, available balance, and bill percentage cap, writing append-only `LoyaltyTransaction` records with row locking (`SELECT ... FOR UPDATE`). Full payment refunds automatically reverse earned points idempotently (`appt_reverse:<appointment_id>`).

### 2. Memberships (Foundation — `membership_plans`, `memberships`)
- Plan CRUD (`GET / POST / PUT /api/v1/membership-plans`), customer enrolment (`POST /api/v1/customers/{id}/memberships`), overlap guard against duplicate active memberships on the same plan, automatic expiry status sync, and cancellation (`POST /api/v1/customers/{id}/memberships/{m_id}/cancel`).
- **Pricing Integration:** Active, non-expired customer memberships automatically apply their percentage discount inside `PricingService.calculate_quote` when matching branch & optional service restrictions.

### 3. Prepaid Packages (Foundation — `package_plans`, `customer_packages`, `package_transactions`)
- Plan CRUD (`GET / POST / PUT /api/v1/package-plans`), selling a prepaid bundle (`POST /api/v1/customers/{id}/packages`), locked session consumption (`POST /api/v1/customers/{id}/packages/{pkg_id}/consume`) validating expiry, service eligibility, remaining balance (`sessions_remaining >= sessions`), and idempotency, plus session reversal (`POST .../transactions/{tx_id}/reverse`).

### 4. Referrals (Foundation — `referrals`)
- Deterministic per-customer referral codes (`GET /api/v1/customers/{id}/referrals`), authenticated (`POST /api/v1/referrals/validate`) and public branch-scoped (`POST /api/v1/public/referrals/validate`) code validation with anti-fraud checks (self-referral block on ID/phone, unique one-referral-per-referee enforcement).
- When a pending referred customer completes their first appointment (`BookingService.update_status(..., "completed")`), both referrer and referee wallets receive `credit_referral` lots via `WalletService.credit_wallet` using idempotency keys (`ref_referrer:<referral_id>`, `ref_referee:<referral_id>`).

---

## Explicitly Deferred Post-Launch Capabilities
Per `IMPLEMENTATION_PLAN (1).md` Section 5 & Day 12:
1. Automated recurring membership billing cycles, payment-gateway mandate auto-renewal, and mid-cycle prorated upgrades/downgrades.
2. Scheduled background job for batch loyalty point expiration (beyond ledger/config expiry window tracking).
3. Self-serve customer storefront checkout for standalone memberships/packages and automated partial cash-out refunds on unused package sessions.
4. Multi-tier referral affiliate ladders and browser/device fingerprinting fraud heuristics.
