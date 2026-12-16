# Salon360 — AI WhatsApp Receptionist Architecture

## 1. End-to-End Request Flow
1. **Incoming Webhook (`POST /api/v1/webhooks/whatsapp`):**
   - Validates `X-Hub-Signature-256` against `WHATSAPP_APP_SECRET` (`MetaCloudWhatsAppProvider`).
   - Deduplicates by `wa_message_id` and `WebhookEvent`.
   - Resolves branch via `Branch.whatsapp_phone_number_id` (or `WHATSAPP_PHONE_NUMBER_ID`), resolves/creates customer by verified E.164 sender phone, and persists `WhatsAppConversation` + `WhatsAppMessage` in Supabase before running AI.
2. **AI Receptionist Orchestrator (`ReceptionistService.handle_turn`):**
   - Enforces rate limits, `paused_human` handoff, and `idempotency_key` deduplication.
   - Grounds all branch/service/price/stylist/slot/booking/policy responses in real backend tools and `mcp_bridge.execute_mcp_tool_for_conversation` (strictly scoped to `conv.organization_id`, `conv.branch_id`, and `conv.customer_id`).
   - Enforces two-step confirmation (`prepare_booking` -> `create_booking`, `prepare_reschedule` -> `reschedule_booking`, `prepare_cancel` -> `cancel_booking`) and output grounding guardrails.
3. **Durable Conversation State (`WhatsAppConversation.state` JSONB):**
   - `sync_durable_conversation_state()` (`backend/app/services/ai/mcp_bridge.py`) durably persists:
     `whatsapp_number`, `customer_id`, `conversation_state`, `branch_id`, `service_id`, `stylist_id`, `date`, `time`, `hold_id`, `hold_expires_at`, `payment_reference`, `appointment_id`, `last_processed_message_id`, `escalation_status`, and `working_memory`.
4. **WhatsApp Interactive & Template Dispatch (`WhatsAppService.send_message`):**
   - Uses `build_interactive_buttons()` to send WhatsApp interactive Reply Buttons (`Confirm`, `Change`, `Talk to Staff`) when a booking/reschedule/cancel action is awaiting confirmation.
   - Respects Meta's 24-hour customer-service window and uses approved templates outside the window.
   - Escalates to human staff (`conv.status = "human"`, `AuditLog`, `NotificationService.on_staff_escalation`) on explicit human request, disputes, medical/allergy questions, or repeated LLM errors.
