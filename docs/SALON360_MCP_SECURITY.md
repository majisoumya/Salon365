# Salon360 — Custom MCP Security Model

## 1. Transport & Endpoint Authentication
- **HTTPS:** Enforced in production (`https://salon365.vercel.app/mcp/`).
- **Authentication Required:** `authenticate_mcp_request()` rejects unauthenticated requests with `401 MCP_UNAUTHORIZED`.
  - Accepts `Authorization: Bearer <token>` or `X-MCP-Key: <key>` matching `MCP_API_KEY` (via constant-time `hmac.compare_digest`), or a valid staff/orchestrator JWT (`decode_access_token`).
  - In `APP_ENV=production`, `SECRET_KEY` fallback is disabled; `MCP_API_KEY` or a valid signed JWT is strictly required.

## 2. Trusted Identity & Anti-Impersonation
- **No `customer_id` or `organization_id` in tool inputs:** Every tool input schema sets `extra="forbid"` and omits `customer_id` / `organization_id`. Passing extra identity fields fails validation (`VALIDATION_ERROR`).
- **Authoritative Context Resolution:** `MCPContext` resolves `organization_id`, `branch_id`, `customer_id`, and `customer_phone` from `X-MCP-Conversation-ID` (`WhatsAppConversation` in Supabase) or signed JWT claims.

## 3. Authorization, Ownership & Branch Isolation
- **Branch Isolation:** `_resolve_scoped_branch_id()` rejects any cross-branch request (`403 MCP_BRANCH_FORBIDDEN`) when the conversation or token is bound to a branch.
- **Appointment & Payment Ownership:** `_get_owned_appointment()` and `tool_verify_payment()` verify `record.customer_id == trusted_customer.id` and `record.organization_id == ctx.organization_id` before any read/mutation (`403 MCP_APPOINTMENT_FORBIDDEN` / `MCP_PAYMENT_FORBIDDEN`).

## 4. Payment & Concurrency Integrity
- `verify_payment` queries `PaymentService.verify_payment_with_gateway()` directly against the payment provider — customer messages are never trusted as payment proof.
- Slot holds and bookings rely on PostgreSQL transactions and the `no_staff_overlap` GiST exclusion constraint.
- Secrets (`SECRET_KEY`, `JWT_SECRET`, `DATABASE_URL`, `WHATSAPP_ACCESS_TOKEN`, `RAZORPAY_KEY_SECRET`) are never exposed in MCP responses.
