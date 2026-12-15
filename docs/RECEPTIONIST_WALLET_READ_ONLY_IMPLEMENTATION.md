# Receptionist Read-Only Customer Wallets Implementation

**Date:** 2026-12-13  
**Scope:** `frontend-receptionist/app/(portal)/wallets/page.tsx`, `backend/app/api/v1/wallets.py`, `backend/app/services/wallet_service.py`, `backend/app/schemas/wallet.py`

---

## 1. Architecture & Permissions
- **Permission Key:** `wallet.read` (Receptionist holds `wallet.read` only; does NOT hold `wallet.adjust` or `wallet.extend`).
- **Owner & Branch Manager Preservation:** Existing `wallet.adjust` and `wallet.extend` endpoints and Owner/Branch Manager portals remain unchanged.

## 2. Backend Changes
- **`GET /api/v1/wallets`** (`backend/app/api/v1/wallets.py`, `WalletService.list_branch_wallets`):
  - Protected by `require_permission("wallet.read")`.
  - Derives `allowed_branch_ids = resolve_allowed_branch_ids(user, "wallet.read")` and validates any `branch_id` query param via `enforce_branch_access`.
  - Computes authoritative `available_balance` from active non-expired credit lots (`remaining_amount > 0` and `expires_at is None or expires_at > now_utc`), separating `carry_forward_credits`, `expiring_credits`, and `expired_credits` (expired credits are never counted in `available_balance`).
  - Supports search (customer name/phone), status filter (`active`, `expiring_soon`, `expired`, `empty`), balance filter (`positive`, `zero`), sorting (`balance_desc`, `balance_asc`, `recent_tx_desc`, `name_asc`), and pagination (`limit`, `offset`).
- **`GET /api/v1/wallets/customer/{customer_id}`**:
  - Enforces branch isolation via `WalletService.verify_customer_branch_access`, returning `HTTP 403` for customers outside the user's authorized branch scope.
  - Exposes `carry_forward_balance`, `expiring_balance`, `expired_balance`, and `expired_lots` in `WalletSummaryResponse`.

## 3. Frontend Read-Only UI (`frontend-receptionist/app/(portal)/wallets/page.tsx`)
- Displays `READ-ONLY ACCESS` badge and policy notice.
- Renders 4 live summary cards, search/filter/sort/pagination controls, responsive customer wallet table, and a read-only Wallet Details drawer showing active lots, expired lots, and immutable transaction history.
- Renders zero wallet modification controls (`Add Credit`, `Deduct`, `Adjust`, `Extend`, `Refund`, `Transfer`, `Edit`, `Delete`).

## 4. Verification
- `npm --prefix frontend-receptionist run build`: Passed (`tsc --noEmit` + `next build`, exit code `0`).
- `python -m pytest backend\tests\test_receptionist_wallet_read_only.py -v`: **4 passed** (expired credits excluded from available balance, `403` on `/adjust`, `/lots/{id}/extend`, `/expire-due`, `403` on cross-branch access, and Owner/Branch Manager regression).
- *(Note: Live browser verification for `/wallets` was canceled by the user when pivoting to the Stylist Portal task.)*
