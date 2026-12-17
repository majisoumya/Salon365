# Salon360 AI Business Assistant — Setup & Environment Variables

## Backend Environment Variables (`salon365` on Vercel / `backend/.env`)
- `LLM_PROVIDER`: `groq` (also supports `openai` or `openai_compat`)
- `LLM_API_KEY`: Server-side Groq/OpenAI API key (never exposed to browser)
- `LLM_BASE_URL`: `https://api.groq.com/openai/v1` (auto-selected when `LLM_PROVIDER=groq`)
- `LLM_MODEL_OWNER`: `openai/gpt-oss-120b` (auto-selected on Groq if unset or set to a `gpt-*` default)
- `LLM_TIMEOUT_SECONDS`: `20`
- `LLM_MAX_TOOL_ITERATIONS`: `6`
- `DATABASE_URL`: Existing Supabase PostgreSQL pooler URL (`postgresql+asyncpg://...`)

## Frontend Environment Variables (`frontend-owner` on Vercel)
- `NEXT_PUBLIC_API_BASE_URL`: `/api/v1` (proxied via `next.config.mjs` rewrites to `API_INTERNAL_URL`)
- `API_INTERNAL_URL`: `https://salon365.vercel.app/api/v1`

## API Endpoints
- `POST /api/v1/ai/assistant/chat` — Synchronous JSON chat turn
- `POST /api/v1/ai/assistant/chat/stream` — Server-Sent Events streaming turn (`status`, `chunk`, `done`, `error`)
- `GET /api/v1/ai/assistant/sessions` — List caller's saved conversations
- `GET /api/v1/ai/assistant/sessions/{session_id}` — Load a saved conversation
- `DELETE /api/v1/ai/assistant/sessions/{session_id}` — Delete a saved conversation
