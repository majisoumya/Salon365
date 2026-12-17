# Salon360 AI Business Assistant — Architecture

## Overview
The Owner Portal AI Business Assistant is a tool-grounded, ChatGPT-style business analyst connected directly to Salon360's live Supabase PostgreSQL database via FastAPI and an OpenAI-compatible LLM provider (`Groq` / `OpenAI`).

## End-to-End Request Flow
1. **Owner Portal UI** (`frontend-owner/app/(dashboard)/assistant/page.tsx`):
   - Authenticates with the owner/manager JWT (`Authorization: Bearer ...`) and optional `X-Branch-ID`.
   - Calls `POST /api/v1/ai/assistant/chat/stream` (Server-Sent Events) with `session_id`, `branch_id`, and `message`.
   - Renders streaming Markdown (`frontend-owner/components/ai/markdown-renderer.tsx`) including tables, headings, bold metrics, bullet/numbered insights, copy/regenerate/stop controls, and a persistent Conversation History sidebar.
2. **FastAPI Router** (`backend/app/api/v1/ai.py`):
   - `require_owner_assistant_user` enforces owner or branch-manager (`reports.view`) RBAC.
   - `POST /ai/assistant/chat` and `POST /ai/assistant/chat/stream` delegate to `OwnerAssistantService.handle_chat(...)`.
   - `GET /ai/assistant/sessions`, `GET /ai/assistant/sessions/{session_id}`, and `DELETE /ai/assistant/sessions/{session_id}` manage durable sessions in `owner_assistant_sessions` scoped strictly to `(organization_id, user_id)`.
3. **LLM Orchestration & Grounding** (`backend/app/services/ai/owner_assistant_service.py`):
   - `get_owner_llm_provider()` supports `LLM_PROVIDER=groq` (default model `openai/gpt-oss-120b` with automatic 429 TPM bucket fallback in `OpenAICompatibleLLMProvider`), `openai`, and `openai_compat`.
   - Executes a bounded tool-calling loop (`LLM_MAX_TOOL_ITERATIONS`), passing `OwnerToolScope` derived from the verified JWT (never from client/LLM arguments).
   - Runs `verify_owner_grounding(...)` before returning or streaming the final answer so fabricated `₹` figures are blocked.
4. **Analytics Tool Layer** (`backend/app/services/ai/owner_tools.py`):
   - Strict Pydantic `extra="forbid"` schemas.
   - Delegates directly to `ReportingService`, `InventoryService`, `AvailabilityService`, `CampaignService`, and read-only SQLAlchemy aggregates.
   - Logs every tool execution (PII-redacted) to `ai_action_logs`.
