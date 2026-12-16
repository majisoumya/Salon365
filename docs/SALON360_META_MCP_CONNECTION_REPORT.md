# Salon360 — Official Meta WhatsApp MCP Connection Audit Report

**Audit Timestamp:** 2026-12-16  
**Config Inspected:** `C:\Users\soumy\.gemini\config\mcp_config.json`  
**Mounted Antigravity MCP Directory:** `C:\Users\soumy\.gemini\antigravity\mcp\`

---

## 1. MCP Connection Status

| Server Name | Official Endpoint | Configured in `mcp_config.json` | Mounted in Antigravity | Connection Status |
|---|---|---|---|---|
| `gmail` | *(local stdio `@gongrzhe/server-gmail-autoauth-mcp`)* | Yes | Yes | **Connected** |
| `facebook-devtools` | `https://mcp.facebook.com/devtools` | Yes *(currently `mcp-remote` bridge)* | **No** | **Blocked / Not Connected** |
| `whatsapp-business` | `https://mcp.facebook.com/whatsapp_business_tools` | Yes *(currently `mcp-remote` bridge)* | **No** | **Blocked / Not Connected** |

---

## 2. OAuth & Authentication Findings (Observed)

1. **Unauthenticated Streamable HTTP Probe:**
   - `https://mcp.facebook.com/devtools` → `HTTP 401` (`WWW-Authenticate: Bearer`, `resource_metadata="https://mcp.facebook.com/.well-known/oauth-protected-resource/devtools"`, scopes: `developer_tools_mcp_app_read`, `developer_tools_mcp_app_management`, `business_management`).
   - `https://mcp.facebook.com/whatsapp_business_tools` → `HTTP 401` (`WWW-Authenticate: Bearer`, `resource_metadata="https://mcp.facebook.com/.well-known/oauth-protected-resource/whatsapp_business_tools"`, scopes: `business_management`, `whatsapp_business_management`, `whatsapp_business_messaging`).
2. **`mcp-remote` OAuth Dynamic Client Registration Test:**
   - Running `npx -y mcp-remote https://mcp.facebook.com/devtools` failed with:
     `HTTP 400 invalid_client_metadata: Dynamic registration is not available for this client.`
   - Meta's MCP authorization server does not allow generic/unregistered `mcp-remote` clients to perform Dynamic Client Registration.
3. **Bearer Token Probe:**
   - Testing a Meta Graph API user/app token directly against both `https://mcp.facebook.com/devtools` and `https://mcp.facebook.com/whatsapp_business_tools` returned:
     `HTTP 401: "This resource is restricted to certain users. Please verify your identity and try again" (Authorization Error)`.
   - **Root Cause:** Meta restricts `mcp.facebook.com` remote MCP endpoints to allowlisted/identity-verified Meta accounts and approved OAuth clients.

---

## 3. Available Tools Discovered

- **Meta Developer Tools (`facebook-devtools`):** `0` tools discovered (connection blocked at `401` before `initialize` / `tools/list`).
- **WhatsApp Business Tools (`whatsapp-business`):** `0` tools discovered (connection blocked at `401` before `initialize` / `tools/list`).

---

## 4. Existing Meta App, Business Access & WhatsApp Use-Case Status

| Item | Status | Notes |
|---|---|---|
| Existing Meta App ID | `1475424168124490` *(provided by user)* | Existing app preserved; no duplicate app created. |
| Business Portfolio ID | **Not verifiable via MCP** | Blocked until `facebook-devtools` / `whatsapp-business` MCP auth succeeds. |
| Business Access & Admin Permissions | **Not verifiable via MCP** | Blocked by Meta MCP `401` identity/allowlist gate. |
| WhatsApp Business Messaging Use Case & Terms | **Not verifiable via MCP** | Cannot be queried via MCP while `mcp.facebook.com` returns `401`. |

---

## 5. Missing Requirements & Blockers

1. **Meta Identity / MCP Access Gate:** Your Meta account returned `"This resource is restricted to certain users. Please verify your identity and try again"` on `mcp.facebook.com`.
2. **Dynamic Client Registration Disabled:** `mcp-remote` cannot auto-register an OAuth client against `https://www.facebook.com/devtools`.
3. **Direct Official URL Config (when Meta grants access):** In `mcp_config.json`, remote Streamable HTTP servers use `"url": "https://mcp.facebook.com/devtools"` and `"url": "https://mcp.facebook.com/whatsapp_business_tools"` (with Antigravity's native remote MCP auth or an authorized `Bearer` header), rather than `mcp-remote`.

---

## 6. Exact Next Steps

1. **Complete Meta Identity Verification / Beta Access:** In Meta for Developers / Meta Business Settings, verify your account identity and confirm whether your Meta account/app has access enabled for `mcp.facebook.com`.
2. **Alternative (Already Working for Salon360 Backend):** Salon360's live WhatsApp AI booking system does **not** require `mcp.facebook.com` — it connects directly to Meta's WhatsApp Cloud API (`graph.facebook.com/v21.0`) using your existing App (`1475424168124490`) credentials in Vercel (`WHATSAPP_PROVIDER=meta_cloud`, `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_APP_SECRET`, `WHATSAPP_VERIFY_TOKEN`).
3. **Re-run MCP Audit Once Meta Unblocks `mcp.facebook.com`:** Switch `mcp_config.json` back to direct `"url"` entries, restart Antigravity, complete OAuth, and re-run tool discovery.
