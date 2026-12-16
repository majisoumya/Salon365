# Salon360 — Custom MCP Server Test Report

**Test Suite:** `backend/tests/test_custom_mcp_server.py`  
**Command Executed:** `python -m pytest backend\tests\test_custom_mcp_server.py -v`  
**Result:** **4 passed** (`0.99s`)

---

## Executed Test Cases

| Test Function | Coverage | Status |
|---|---|---|
| `test_mcp_auth_rejects_unauthenticated_and_lists_all_12_tools` | Verifies `401` on missing/invalid Bearer token, `405` on `GET /mcp/`, `initialize` handshake, and `tools/list` returning all 12 tools. | **PASSED** |
| `test_mcp_security_blocks_extra_fields_cross_branch_and_other_customer` | Verifies `extra="forbid"` rejects injected `customer_id`, cross-branch `get_services` returns `MCP_BRANCH_FORBIDDEN`, and cancelling another customer's appointment returns `MCP_APPOINTMENT_FORBIDDEN`. | **PASSED** |
| `test_mcp_read_only_tools_delegate_to_existing_services` | Independently tests `get_branches`, `get_services`, `get_stylists`, `check_availability`, and `get_customer_bookings` against the service layer. | **PASSED** |
| `test_mcp_mutation_tools_hold_payment_confirm_reschedule_cancel` | Independently tests `hold_slot`, `release_slot`, `create_payment_link`, `verify_payment`, `confirm_booking` (with `idempotency_key`), `reschedule_booking`, and `cancel_booking`. | **PASSED** |

## Scope & Limitations
- Unit/integration tests run against FastAPI `TestClient` with mocked `AsyncSession` and mocked gateway/service boundaries (`CatalogService`, `StaffManagementService`, `AvailabilityService`, `BookingService`, `PublicBookingService`, `PaymentService`, `CancellationService`) inside the offline sandbox.
- Live Supabase end-to-end execution of `/mcp/` should be smoke-tested after deploying `MCP_API_KEY` to Vercel (`salon365`).
