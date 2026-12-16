# Salon360 — Custom MCP Tools Reference

Endpoint: `POST /mcp/` (JSON-RPC 2.0, `tools/list` & `tools/call`).  
All 12 tools enforce `ConfigDict(extra="forbid")` on input arguments.

## 1. Read-Only Tools (5)

| Tool | Description | Backing Service | Key Arguments |
|---|---|---|---|
| `get_branches` | Lists active branches in the authenticated organization/branch scope. | `Branch` query | `active_only` |
| `get_services` | Lists active services, durations, prices, and advance rules for a branch. | `CatalogService.get_public_catalog` | `branch_id?`, `category_name?` |
| `get_stylists` | Lists active bookable stylists, optionally filtered by `service_id`. | `StaffManagementService.get_public_staff` | `branch_id?`, `service_id?` |
| `check_availability` | Computes real-time open slots using branch hours, leave, buffers, and GiST holds/bookings. | `AvailabilityService.get_day_availability` | `branch_id?`, `date`, `service_ids`, `staff_id?` |
| `get_customer_bookings` | Returns appointments belonging strictly to the trusted conversation customer. | `Appointment` query | `status?`, `limit` |

## 2. Mutation Tools (7)

| Tool | Description | Backing Service | Concurrency / Idempotency |
|---|---|---|---|
| `hold_slot` | Places a temporary checkout hold (`2–20 min`) on a stylist slot. | `BookingService.create_slot_hold` | PostgreSQL `no_staff_overlap` GiST exclusion constraint + `replace_hold_id`. |
| `release_slot` | Releases an active unbooked hold immediately. | `BookingService.release_slot_hold` | Rejects if already bound to an appointment (`409`). |
| `create_payment_link` | Creates or retrieves an advance deposit link for an owned appointment. | `PaymentService.create_advance_payment_link` | `idempotency_key` + ownership check. |
| `verify_payment` | Queries the authoritative payment gateway directly for settlement status. | `PaymentService.verify_payment_with_gateway` | Never trusts client/customer text; verifies ownership. |
| `confirm_booking` | Confirms or returns an idempotent customer appointment. | `PublicBookingService.create_booking` | `idempotency_key` + `hold_id` + GiST exclusion. |
| `reschedule_booking` | Atomically reschedules an owned appointment. | `BookingService.reschedule_appointment` | `SELECT ... FOR UPDATE` + GiST + branch scope. |
| `cancel_booking` | Cancels an owned appointment per branch cancellation policy. | `CancellationService.process_cancellation` | Idempotent via `CancellationRecord` + policy snapshot. |
