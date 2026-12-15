"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  PortalBadge,
  PortalButton,
  PortalCard,
  PortalInput,
  PortalPageHeader,
  PortalSkeletonCard,
  PortalStatCard,
  usePortalAuth,
} from "@salon360/portal-shared";
import {
  AlertTriangle,
  ArrowDownLeft,
  ArrowUpRight,
  CalendarClock,
  ChevronLeft,
  ChevronRight,
  Clock,
  Eye,
  History,
  Lock,
  Phone,
  RefreshCw,
  Search,
  ShieldCheck,
  Wallet as WalletIcon,
  X,
} from "lucide-react";

interface BranchWalletCustomerItem {
  wallet_id: string;
  customer_id: string;
  customer_name: string;
  customer_phone: string;
  preferred_branch_id?: string | null;
  preferred_branch_name?: string | null;
  available_balance: string | number;
  cached_balance: string | number;
  carry_forward_credits: string | number;
  expiring_credits: string | number;
  expired_credits: string | number;
  next_expiry_at?: string | null;
  last_transaction_at?: string | null;
  last_transaction_type?: string | null;
  wallet_status: "active" | "expiring_soon" | "expired" | "empty";
  currency: string;
}

interface BranchWalletsSummary {
  total_wallet_customers: number;
  wallets_with_balance: number;
  total_wallet_balance: string | number;
  total_available_credits: string | number;
  total_carry_forward_credits: string | number;
  total_expiring_credits: string | number;
  wallets_with_expiring_or_expired: number;
}

interface BranchWalletsListResponse {
  summary: BranchWalletsSummary;
  items: BranchWalletCustomerItem[];
  total: number;
  limit: number;
  offset: number;
}

interface WalletTransactionItem {
  id: string;
  tx_type: string;
  amount: string | number;
  remaining_amount: string | number;
  expires_at?: string | null;
  source_appointment_id?: string | null;
  source_tx_id?: string | null;
  reason?: string | null;
  actor_type: string;
  created_at: string;
}

interface WalletSummaryDetail {
  id: string;
  customer_id: string;
  customer_name?: string | null;
  customer_phone?: string | null;
  cached_balance: string | number;
  carry_forward_balance?: string | number;
  expiring_balance?: string | number;
  expired_balance?: string | number;
  currency: string;
  active_lots: WalletTransactionItem[];
  expired_lots?: WalletTransactionItem[];
  transactions: WalletTransactionItem[];
}

function fmtInr(v: string | number | null | undefined): string {
  const n = Number(v ?? 0);
  if (Number.isNaN(n)) return "₹0.00";
  return `₹${n.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function fmtDate(iso?: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleDateString("en-IN", {
    day: "2-digit",
    month: "short",
    year: "numeric",
  });
}

function fmtDateTime(iso?: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleString("en-IN", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function txTypeLabel(txType: string): string {
  switch (txType) {
    case "credit_advance_carry":
      return "Carry-Forward Credit";
    case "credit_refund":
      return "Refund Credit";
    case "credit_goodwill":
      return "Goodwill Credit";
    case "credit_referral":
      return "Referral Credit";
    case "debit_booking":
      return "Booking Debit";
    case "debit_expiry":
      return "Expired Credit";
    case "debit_manual":
      return "Manual Debit";
    case "extension":
      return "Validity Extension";
    case "reversal":
      return "Reversal";
    default:
      return txType.replace(/_/g, " ");
  }
}

function statusBadge(status: BranchWalletCustomerItem["wallet_status"]) {
  switch (status) {
    case "active":
      return <PortalBadge variant="success">Active</PortalBadge>;
    case "expiring_soon":
      return <PortalBadge variant="warning">Expiring Soon</PortalBadge>;
    case "expired":
      return <PortalBadge variant="warning">Expired</PortalBadge>;
    default:
      return <PortalBadge variant="neutral">Empty</PortalBadge>;
  }
}

const PAGE_SIZE = 20;

export default function ReceptionistWalletsPage() {
  const { activeBranch, hasPermission, apiFetch } = usePortalAuth();
  const branchId = activeBranch?.id;
  const canRead = hasPermission("wallet.read", branchId);

  const [data, setData] = useState<BranchWalletsListResponse | null>(null);
  const [searchInput, setSearchInput] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [balanceFilter, setBalanceFilter] = useState<string>("all");
  const [sortBy, setSortBy] = useState<string>("balance_desc");
  const [page, setPage] = useState(0);

  const [isLoading, setIsLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [selectedRow, setSelectedRow] = useState<BranchWalletCustomerItem | null>(null);
  const [detail, setDetail] = useState<WalletSummaryDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);

  useEffect(() => {
    const t = setTimeout(() => {
      setDebouncedSearch(searchInput.trim());
      setPage(0);
    }, 250);
    return () => clearTimeout(t);
  }, [searchInput]);

  const loadWallets = useCallback(async () => {
    if (!canRead) {
      setIsLoading(false);
      return;
    }
    setIsLoading(true);
    setErrorMsg(null);
    try {
      const params = new URLSearchParams();
      if (branchId) params.set("branch_id", branchId);
      if (debouncedSearch) params.set("search", debouncedSearch);
      if (statusFilter !== "all") params.set("wallet_status", statusFilter);
      if (balanceFilter !== "all") params.set("has_balance", balanceFilter);
      params.set("sort_by", sortBy);
      params.set("limit", String(PAGE_SIZE));
      params.set("offset", String(page * PAGE_SIZE));

      const res = await apiFetch(`/wallets?${params.toString()}`);
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        setErrorMsg(err?.error?.message || err?.detail || "Failed to load branch customer wallets.");
        return;
      }
      const payload: BranchWalletsListResponse = await res.json();
      setData(payload);
    } catch {
      setErrorMsg("Unable to connect to the wallet service. Please try again.");
    } finally {
      setIsLoading(false);
    }
  }, [canRead, branchId, debouncedSearch, statusFilter, balanceFilter, sortBy, page, apiFetch]);

  useEffect(() => {
    loadWallets();
  }, [loadWallets]);

  const openWalletDetail = useCallback(
    async (item: BranchWalletCustomerItem) => {
      setSelectedRow(item);
      setDetail(null);
      setDetailError(null);
      setDetailLoading(true);
      try {
        const res = await apiFetch(`/wallets/customer/${item.customer_id}`);
        if (!res.ok) {
          const err = await res.json().catch(() => ({}));
          setDetailError(err?.error?.message || err?.detail || "Unable to load wallet details.");
          return;
        }
        const payload: WalletSummaryDetail = await res.json();
        setDetail(payload);
      } catch {
        setDetailError("Unable to load customer wallet details.");
      } finally {
        setDetailLoading(false);
      }
    },
    [apiFetch]
  );

  if (!canRead) {
    return (
      <PortalCard className="p-8 text-center space-y-2 border-amber-200 bg-amber-50/40">
        <Lock className="w-8 h-8 text-amber-600 mx-auto" />
        <h1 className="text-base font-bold text-foreground">Access Denied</h1>
        <p className="text-xs text-muted-foreground">
          Missing <code>wallet.read</code> permission for {activeBranch?.name || "this branch"}.
        </p>
      </PortalCard>
    );
  }

  const summary = data?.summary;
  const items = data?.items ?? [];
  const total = data?.total ?? 0;
  const startIdx = total === 0 ? 0 : page * PAGE_SIZE + 1;
  const endIdx = Math.min((page + 1) * PAGE_SIZE, total);
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <div className="space-y-6">
      <PortalPageHeader
        title="Customer Wallets"
        description={`Inspect customer wallet balances, carry-forward credits, and ledger history for ${activeBranch?.name || "your branch"}.`}
        actions={
          <div className="flex items-center gap-2">
            <PortalBadge variant="primary">
              <Eye className="w-3 h-3 mr-1" />
              READ-ONLY ACCESS
            </PortalBadge>
            <PortalButton
              variant="outline"
              onClick={loadWallets}
              disabled={isLoading}
            >
              <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
              Refresh
            </PortalButton>
          </div>
        }
      />

      {/* Read-Only Policy Notice */}
      <div className="rounded-xl border border-sky-200 bg-sky-50/70 dark:border-sky-800/60 dark:bg-sky-950/30 px-4 py-3 flex items-start sm:items-center gap-3 text-xs text-sky-900 dark:text-sky-200">
        <ShieldCheck className="w-4 h-4 text-sky-600 dark:text-sky-400 shrink-0 mt-0.5 sm:mt-0" />
        <div className="flex-1">
          <span className="font-semibold">READ-ONLY ACCESS:</span> You can view customer wallet balances and transaction history. Wallet modifications are restricted to authorized roles.
        </div>
      </div>

      {/* Summary KPI Cards */}
      {isLoading && !summary ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <PortalSkeletonCard />
          <PortalSkeletonCard />
          <PortalSkeletonCard />
          <PortalSkeletonCard />
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <PortalStatCard
            title="Wallet Customers"
            value={summary?.total_wallet_customers ?? 0}
            period={`${summary?.wallets_with_balance ?? 0} with available balance`}
            icon={<WalletIcon className="w-4 h-4" />}
          />
          <PortalStatCard
            title="Total Available Balance"
            value={fmtInr(summary?.total_available_credits)}
            period={`Branch balance: ${fmtInr(summary?.total_wallet_balance)}`}
            icon={<ShieldCheck className="w-4 h-4" />}
          />
          <PortalStatCard
            title="Carry-Forward Credits"
            value={fmtInr(summary?.total_carry_forward_credits)}
            period="Eligible non-expired carry-forward"
            icon={<CalendarClock className="w-4 h-4" />}
          />
          <PortalStatCard
            title="Expiring / Expired Wallets"
            value={summary?.wallets_with_expiring_or_expired ?? 0}
            period={`${fmtInr(summary?.total_expiring_credits)} expiring within 14d`}
            icon={<AlertTriangle className="w-4 h-4" />}
          />
        </div>
      )}

      {/* Search & Filters */}
      <PortalCard className="p-4 space-y-4">
        <div className="grid grid-cols-1 md:grid-cols-12 gap-3 items-center">
          <div className="md:col-span-5 relative">
            <Search className="w-4 h-4 text-muted-foreground absolute left-3 top-2.5" />
            <PortalInput
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Search by customer name or phone number..."
              className="pl-9 text-xs"
              aria-label="Search customer wallets"
            />
          </div>

          <div className="md:col-span-2">
            <select
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setPage(0);
              }}
              aria-label="Filter by wallet status"
              className="w-full rounded-xl border border-border bg-background px-3 py-2 text-xs text-foreground focus:outline-none focus:ring-2 focus:ring-primary/30"
            >
              <option value="all">All Statuses</option>
              <option value="active">Active</option>
              <option value="expiring_soon">Expiring Soon</option>
              <option value="expired">Expired</option>
              <option value="empty">Empty</option>
            </select>
          </div>

          <div className="md:col-span-2">
            <select
              value={balanceFilter}
              onChange={(e) => {
                setBalanceFilter(e.target.value);
                setPage(0);
              }}
              aria-label="Filter by available balance"
              className="w-full rounded-xl border border-border bg-background px-3 py-2 text-xs text-foreground focus:outline-none focus:ring-2 focus:ring-primary/30"
            >
              <option value="all">All Balances</option>
              <option value="positive">Has Balance (&gt; ₹0)</option>
              <option value="zero">Zero Balance (₹0)</option>
            </select>
          </div>

          <div className="md:col-span-3">
            <select
              value={sortBy}
              onChange={(e) => {
                setSortBy(e.target.value);
                setPage(0);
              }}
              aria-label="Sort customer wallets"
              className="w-full rounded-xl border border-border bg-background px-3 py-2 text-xs text-foreground focus:outline-none focus:ring-2 focus:ring-primary/30"
            >
              <option value="balance_desc">Sort: Highest Balance</option>
              <option value="balance_asc">Sort: Lowest Balance</option>
              <option value="recent_tx_desc">Sort: Recent Transaction</option>
              <option value="name_asc">Sort: Customer Name (A–Z)</option>
            </select>
          </div>
        </div>

        {/* Error Banner */}
        {errorMsg && (
          <div className="rounded-xl border border-rose-200 bg-rose-50 dark:border-rose-900 dark:bg-rose-950/40 px-4 py-3 text-xs text-rose-700 dark:text-rose-300 flex items-center justify-between gap-2">
            <span>{errorMsg}</span>
            <PortalButton variant="outline" onClick={loadWallets}>
              Retry
            </PortalButton>
          </div>
        )}

        {/* Customer Wallet Table */}
        {isLoading ? (
          <div className="space-y-2 py-2">
            <PortalSkeletonCard />
            <PortalSkeletonCard />
          </div>
        ) : items.length === 0 ? (
          <div className="py-12 text-center space-y-2">
            <WalletIcon className="w-8 h-8 text-muted-foreground mx-auto opacity-60" />
            <p className="text-sm font-semibold text-foreground">No customer wallets found</p>
            <p className="text-xs text-muted-foreground">
              {debouncedSearch || statusFilter !== "all" || balanceFilter !== "all"
                ? "Try clearing or adjusting your search and filters."
                : `No customers in ${activeBranch?.name || "this branch"} currently have wallet records.`}
            </p>
          </div>
        ) : (
          <>
            {/* Desktop Table */}
            <div className="hidden md:block overflow-x-auto rounded-xl border border-border">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-border bg-muted/40 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                    <th className="py-3 px-4">Customer Name</th>
                    <th className="py-3 px-4">Phone Number</th>
                    <th className="py-3 px-4 text-right">Wallet Balance</th>
                    <th className="py-3 px-4 text-right">Carry-forward Credits</th>
                    <th className="py-3 px-4 text-right">Expiring Credits</th>
                    <th className="py-3 px-4">Last Transaction</th>
                    <th className="py-3 px-4">Wallet Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border text-xs">
                  {items.map((item) => {
                    const isSelected = selectedRow?.customer_id === item.customer_id;
                    return (
                      <tr
                        key={item.wallet_id}
                        onClick={() => openWalletDetail(item)}
                        className={`cursor-pointer transition-colors hover:bg-muted/40 ${
                          isSelected ? "bg-primary/5" : ""
                        }`}
                      >
                        <td className="py-3 px-4 font-semibold text-foreground">
                          {item.customer_name}
                        </td>
                        <td className="py-3 px-4 text-muted-foreground font-mono text-[11px]">
                          {item.customer_phone}
                        </td>
                        <td className="py-3 px-4 text-right font-bold text-foreground">
                          {fmtInr(item.available_balance)}
                          {Number(item.expired_credits) > 0 && (
                            <div className="text-[10px] font-normal text-rose-600 dark:text-rose-400">
                              {fmtInr(item.expired_credits)} expired
                            </div>
                          )}
                        </td>
                        <td className="py-3 px-4 text-right text-foreground">
                          {fmtInr(item.carry_forward_credits)}
                        </td>
                        <td className="py-3 px-4 text-right">
                          {Number(item.expiring_credits) > 0 ? (
                            <span className="font-semibold text-amber-600 dark:text-amber-400">
                              {fmtInr(item.expiring_credits)}
                            </span>
                          ) : (
                            <span className="text-muted-foreground">₹0.00</span>
                          )}
                        </td>
                        <td className="py-3 px-4 text-muted-foreground">
                          <div>{fmtDate(item.last_transaction_at)}</div>
                          {item.last_transaction_type && (
                            <div className="text-[10px] text-muted-foreground/80">
                              {txTypeLabel(item.last_transaction_type)}
                            </div>
                          )}
                        </td>
                        <td className="py-3 px-4">{statusBadge(item.wallet_status)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            {/* Mobile Card View */}
            <div className="md:hidden space-y-2.5">
              {items.map((item) => (
                <button
                  key={item.wallet_id}
                  type="button"
                  onClick={() => openWalletDetail(item)}
                  className="w-full text-left rounded-xl border border-border bg-card p-3.5 space-y-2 hover:border-primary/40 transition-colors cursor-pointer"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <div className="text-sm font-semibold text-foreground">{item.customer_name}</div>
                      <div className="text-xs text-muted-foreground flex items-center gap-1 mt-0.5">
                        <Phone className="w-3 h-3" />
                        {item.customer_phone}
                      </div>
                    </div>
                    {statusBadge(item.wallet_status)}
                  </div>
                  <div className="grid grid-cols-3 gap-2 pt-2 border-t border-border text-xs">
                    <div>
                      <div className="text-[10px] text-muted-foreground">Available</div>
                      <div className="font-bold text-foreground">{fmtInr(item.available_balance)}</div>
                    </div>
                    <div>
                      <div className="text-[10px] text-muted-foreground">Carry-Forward</div>
                      <div className="font-medium text-foreground">{fmtInr(item.carry_forward_credits)}</div>
                    </div>
                    <div>
                      <div className="text-[10px] text-muted-foreground">Last Tx</div>
                      <div className="text-muted-foreground">{fmtDate(item.last_transaction_at)}</div>
                    </div>
                  </div>
                </button>
              ))}
            </div>

            {/* Pagination */}
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-2 text-xs text-muted-foreground">
              <span>
                Showing {startIdx}–{endIdx} of {total} wallet{total === 1 ? "" : "s"}
              </span>
              <div className="flex items-center gap-2">
                <PortalButton
                  variant="outline"
                  onClick={() => setPage((p) => Math.max(0, p - 1))}
                  disabled={page === 0}
                >
                  <ChevronLeft className="w-3.5 h-3.5" />
                  Previous
                </PortalButton>
                <span className="px-2 font-medium text-foreground">
                  Page {page + 1} of {totalPages}
                </span>
                <PortalButton
                  variant="outline"
                  onClick={() => setPage((p) => (p + 1 < totalPages ? p + 1 : p))}
                  disabled={page + 1 >= totalPages}
                >
                  Next
                  <ChevronRight className="w-3.5 h-3.5" />
                </PortalButton>
              </div>
            </div>
          </>
        )}
      </PortalCard>

      {/* Read-Only Customer Wallet Details Drawer */}
      {selectedRow && (
        <div
          className="fixed inset-0 z-50 flex justify-end bg-black/40 backdrop-blur-[1px]"
          onClick={() => setSelectedRow(null)}
        >
          <div
            className="w-full max-w-xl bg-background border-l border-border h-full overflow-y-auto p-5 sm:p-6 space-y-5 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
            role="dialog"
            aria-label="Customer Wallet Details"
          >
            {/* Drawer Header */}
            <div className="flex items-start justify-between gap-3 border-b border-border pb-4">
              <div className="space-y-1">
                <div className="flex items-center gap-2 flex-wrap">
                  <h2 className="text-lg font-bold text-foreground">
                    {detail?.customer_name || selectedRow.customer_name}
                  </h2>
                  <PortalBadge variant="primary">
                    <Eye className="w-3 h-3 mr-1" />
                    READ-ONLY ACCESS
                  </PortalBadge>
                </div>
                <p className="text-xs text-muted-foreground font-mono">
                  {detail?.customer_phone || selectedRow.customer_phone}
                  {selectedRow.preferred_branch_name ? ` · ${selectedRow.preferred_branch_name}` : ""}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setSelectedRow(null)}
                aria-label="Close wallet details"
                className="rounded-lg p-1.5 text-muted-foreground hover:text-foreground hover:bg-muted cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {detailLoading ? (
              <div className="space-y-3">
                <PortalSkeletonCard />
                <PortalSkeletonCard />
              </div>
            ) : detailError ? (
              <div className="rounded-xl border border-rose-200 bg-rose-50 dark:border-rose-900 dark:bg-rose-950/40 p-4 text-xs text-rose-700 dark:text-rose-300">
                {detailError}
              </div>
            ) : detail ? (
              <>
                {/* Authoritative Balance Breakdown */}
                <div className="grid grid-cols-2 gap-3">
                  <div className="rounded-xl border border-emerald-200 bg-emerald-50/60 dark:border-emerald-900/60 dark:bg-emerald-950/30 p-3.5">
                    <div className="text-[11px] font-medium text-emerald-800 dark:text-emerald-300">
                      Available Balance
                    </div>
                    <div className="text-xl font-bold text-emerald-900 dark:text-emerald-100 mt-1">
                      {fmtInr(detail.cached_balance)}
                    </div>
                    <div className="text-[10px] text-emerald-700/80 dark:text-emerald-400/80 mt-0.5">
                      Spendable non-expired credits
                    </div>
                  </div>

                  <div className="rounded-xl border border-border bg-card p-3.5">
                    <div className="text-[11px] font-medium text-muted-foreground">
                      Carry-Forward Credits
                    </div>
                    <div className="text-xl font-bold text-foreground mt-1">
                      {fmtInr(detail.carry_forward_balance ?? selectedRow.carry_forward_credits)}
                    </div>
                    <div className="text-[10px] text-muted-foreground mt-0.5">
                      Advance / cancellation carry
                    </div>
                  </div>

                  <div className="rounded-xl border border-amber-200 bg-amber-50/50 dark:border-amber-900/50 dark:bg-amber-950/20 p-3.5">
                    <div className="text-[11px] font-medium text-amber-800 dark:text-amber-300">
                      Expiring Within 14 Days
                    </div>
                    <div className="text-base font-bold text-amber-900 dark:text-amber-100 mt-1">
                      {fmtInr(detail.expiring_balance ?? selectedRow.expiring_credits)}
                    </div>
                  </div>

                  <div className="rounded-xl border border-rose-200 bg-rose-50/50 dark:border-rose-900/50 dark:bg-rose-950/20 p-3.5">
                    <div className="text-[11px] font-medium text-rose-800 dark:text-rose-300">
                      Expired (Not Spendable)
                    </div>
                    <div className="text-base font-bold text-rose-900 dark:text-rose-100 mt-1">
                      {fmtInr(detail.expired_balance ?? selectedRow.expired_credits)}
                    </div>
                  </div>
                </div>

                {/* Active Credit Lots */}
                <div className="space-y-2.5">
                  <h3 className="text-xs font-bold uppercase tracking-wider text-muted-foreground flex items-center gap-1.5">
                    <Clock className="w-3.5 h-3.5 text-primary" />
                    Active Credit Lots ({detail.active_lots.length})
                  </h3>
                  {detail.active_lots.length === 0 ? (
                    <p className="text-xs text-muted-foreground rounded-xl border border-dashed border-border p-3">
                      No active credit lots with remaining balance.
                    </p>
                  ) : (
                    <div className="space-y-2">
                      {detail.active_lots.map((lot) => (
                        <div
                          key={lot.id}
                          className="rounded-xl border border-border bg-card p-3 flex items-center justify-between gap-3 text-xs"
                        >
                          <div className="space-y-0.5 min-w-0">
                            <div className="font-semibold text-foreground">
                              {txTypeLabel(lot.tx_type)}
                            </div>
                            {lot.reason && (
                              <div className="text-[11px] text-muted-foreground truncate">
                                {lot.reason}
                              </div>
                            )}
                            <div className="text-[11px] text-muted-foreground">
                              Expires: {lot.expires_at ? fmtDate(lot.expires_at) : "No expiry"}
                            </div>
                          </div>
                          <div className="text-right shrink-0">
                            <div className="font-bold text-emerald-600 dark:text-emerald-400">
                              {fmtInr(lot.remaining_amount)}
                            </div>
                            <div className="text-[10px] text-muted-foreground">
                              of {fmtInr(lot.amount)}
                            </div>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                {/* Expired Credit Lots (Separated from available balance) */}
                {(detail.expired_lots?.length ?? 0) > 0 && (
                  <div className="space-y-2.5">
                    <h3 className="text-xs font-bold uppercase tracking-wider text-rose-600 dark:text-rose-400 flex items-center gap-1.5">
                      <AlertTriangle className="w-3.5 h-3.5" />
                      Expired Credit Lots ({detail.expired_lots!.length})
                    </h3>
                    <div className="space-y-2">
                      {detail.expired_lots!.map((lot) => (
                        <div
                          key={lot.id}
                          className="rounded-xl border border-rose-200/70 bg-rose-50/40 dark:border-rose-900/50 dark:bg-rose-950/20 p-3 flex items-center justify-between gap-3 text-xs"
                        >
                          <div className="space-y-0.5">
                            <div className="font-semibold text-foreground">
                              {txTypeLabel(lot.tx_type)}
                            </div>
                            <div className="text-[11px] text-rose-700 dark:text-rose-300">
                              Expired on {fmtDate(lot.expires_at)}
                            </div>
                          </div>
                          <div className="text-right shrink-0">
                            <div className="font-semibold text-rose-700 dark:text-rose-300 line-through">
                              {fmtInr(lot.remaining_amount)}
                            </div>
                            <div className="text-[10px] text-muted-foreground">Not spendable</div>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* Immutable Transaction History */}
                <div className="space-y-2.5">
                  <h3 className="text-xs font-bold uppercase tracking-wider text-muted-foreground flex items-center gap-1.5">
                    <History className="w-3.5 h-3.5 text-primary" />
                    Transaction History ({detail.transactions.length})
                  </h3>
                  {detail.transactions.length === 0 ? (
                    <p className="text-xs text-muted-foreground rounded-xl border border-dashed border-border p-3">
                      No wallet transactions recorded yet.
                    </p>
                  ) : (
                    <div className="space-y-2">
                      {detail.transactions.map((tx) => {
                        const amt = Number(tx.amount);
                        const isCredit = amt > 0;
                        return (
                          <div
                            key={tx.id}
                            className="rounded-xl border border-border bg-card p-3 flex items-start justify-between gap-3 text-xs"
                          >
                            <div className="flex items-start gap-2.5 min-w-0">
                              <div
                                className={`mt-0.5 rounded-lg p-1.5 shrink-0 ${
                                  isCredit
                                    ? "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400"
                                    : "bg-rose-500/10 text-rose-600 dark:text-rose-400"
                                }`}
                              >
                                {isCredit ? (
                                  <ArrowDownLeft className="w-3.5 h-3.5" />
                                ) : (
                                  <ArrowUpRight className="w-3.5 h-3.5" />
                                )}
                              </div>
                              <div className="space-y-0.5 min-w-0">
                                <div className="font-semibold text-foreground">
                                  {txTypeLabel(tx.tx_type)}
                                </div>
                                {tx.reason && (
                                  <p className="text-[11px] text-muted-foreground break-words">
                                    {tx.reason}
                                  </p>
                                )}
                                <div className="text-[10px] text-muted-foreground flex flex-wrap gap-x-2">
                                  <span>{fmtDateTime(tx.created_at)}</span>
                                  {tx.source_appointment_id && (
                                    <span className="font-mono">
                                      Appt: {tx.source_appointment_id.slice(0, 8)}
                                    </span>
                                  )}
                                  {tx.expires_at && (
                                    <span>Exp: {fmtDate(tx.expires_at)}</span>
                                  )}
                                </div>
                              </div>
                            </div>
                            <div
                              className={`font-bold shrink-0 ${
                                isCredit
                                  ? "text-emerald-600 dark:text-emerald-400"
                                  : "text-rose-600 dark:text-rose-400"
                              }`}
                            >
                              {isCredit ? `+${fmtInr(amt)}` : fmtInr(amt)}
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>
              </>
            ) : null}
          </div>
        </div>
      )}
    </div>
  );
}
