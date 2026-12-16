# Salon360 — Custom MCP Server Architecture

## 1. Overview
Salon360 embeds a **stateless Streamable HTTP MCP (Model Context Protocol, `2025-03-26`) JSON-RPC 2.0 server** directly inside the existing FastAPI backend at `/mcp` and `/mcp/`.

- **Router:** `backend/app/mcp/server.py` (`mcp_router`) mounted in `backend/app/main.py`.
- **Auth & Context:** `backend/app/mcp/auth.py` (`authenticate_mcp_request`, `MCPContext`).
- **Tool Registry & Service Adapters:** `backend/app/mcp/tools.py` (`MCP_TOOL_REGISTRY`, 12 tools).

## 2. Why Stateless Streamable HTTP Instead of Persistent FastMCP Sessions on Vercel
- `mcp` (`FastMCP`) is not installed in the production bundle, and FastMCP's default `StreamableHTTPSessionManager` relies on a long-lived `lifespan` task group / in-memory session state.
- On Vercel Python Functions, requests are stateless and short-lived across ephemeral Lambda instances.
- Salon360's `mcp_router` implements the **stateless Streamable HTTP** profile:
  - `POST /mcp` / `POST /mcp/`: Handles `initialize`, `notifications/initialized`, `ping`, `tools/list`, and `tools/call` per request using FastAPI's request-scoped `get_db()` (`NullPool` on Vercel).
  - `GET /mcp` / `GET /mcp/`: Returns `405 Method Not Allowed` (no persistent SSE background stream held open).
  - `DELETE /mcp` / `DELETE /mcp/`: Authenticates and returns `200 OK` (stateless).
- **Zero in-memory session state:** All conversation state (`WhatsAppConversation`), slot holds (`AppointmentService` status `held`), appointments, payments, and cancellations persist directly in **Supabase PostgreSQL**.

## 3. Service Layer Reuse (No Duplicate Business Logic)
Every MCP tool delegates directly to existing Salon360 services:
- `Branch` / `CatalogService.get_public_catalog`
- `StaffManagementService.get_public_staff`
- `AvailabilityService.get_day_availability`
- `BookingService.create_slot_hold`, `release_slot_hold`, `reschedule_appointment`
- `PublicBookingService.create_booking`
- `PaymentService.create_advance_payment_link`, `verify_payment_with_gateway`
- `CancellationService.process_cancellation`
