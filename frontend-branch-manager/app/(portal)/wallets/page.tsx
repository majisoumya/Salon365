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
  CalendarClock,
  CheckCircle2,
  Clock,
  History,
  Lock,
  Plus,
  RefreshCw,
  Search,
  ShieldCheck,
  Wallet as WalletIcon,
} from "lucide-react";

interface ExpiringLotItem {
  lot_id: string;
  customer_id: string;
  customer_name: string;
  customer_phone: string;
  remaining_amount: string | number;
  expires_at: string;
  days_remaining: number;
}

interface WalletLiabilityReport {
  total_wallets_with_balance: number;
  total_outstanding_liability: string | number;
  expiring_within_14_days: string | number;
  cache_matches_ledger: boolean;
  expiring_lots: ExpiringLotItem[];
}

interface WalletTransactionItem {
  id: string;
  tx_type: string;
  amount: string | number;
  remaining_amount: string | number;
  expires_at?: string | null;
  reason?: string | null;
  actor_type: string;
  created_at: string;
}

interface WalletSummary {
  id: string;
  customer_id: string;
  customer_name?: string | null;
  customer_phone?: string | null;
  cached_balance: string | number;
  active_lots: WalletTransactionItem[];
  transactions: WalletTransactionItem[];
}

interface CustomerItem {
  id: string;
  full_name: string;
  phone: string;
}

function fmtInr(v: string | number | null | undefined): string {
  const n = Number(v ?? 0);
  if (Number.isNaN(n)) return "₹0.00";
  return `₹${n.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export default function BranchWalletsPage() {
  const { activeBranch, hasPermission, apiFetch } = usePortalAuth();
  const branchId = activeBranch?.id;
  const canRead = hasPermission("wallet.read", branchId);
  const canAdjust = hasPermission("wallet.adjust", branchId);
  const canExtend = hasPermission("wallet.extend", branchId);

  const [liability, setLiability] = useState<WalletLiabilityReport | null>(null);
  const [search, setSearch] = useState("");
  const [customers, setCustomers] = useState<CustomerItem[]>([]);
  const [selectedCustomer, setSelectedCustomer] = useState<CustomerItem | null>(null);
  const [wallet, setWallet] = useState<WalletSummary | null>(null);

  const [adjType, setAdjType] = useState<"credit_goodwill" | "credit_referral" | "debit_manual">("credit_goodwill");
  const [adjAmount, setAdjAmount] = useState("");
  const [adjReason, setAdjReason] = useState("");
  const [adjExpiryDays, setAdjExpiryDays] = useState("90");

  const [extendTarget, setExtendTarget] = useState<ExpiringLotItem | null>(null);
  const [extendDays, setExtendDays] = useState("30");
  const [extendReason, setExtendReason] = useState("");

  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [msg, setMsg] = useState<{ type: "success" | "error"; text: string } | null>(null);

  const loadOverview = useCallback(async () => {
    if (!branchId || !canRead) {
      setIsLoading(false);
      return;
    }
    setIsLoading(true);
    try {
      const q = search.trim() ? `&search=${encodeURIComponent(search.trim())}` : "";
      const [liabRes, custRes] = await Promise.all([
        apiFetch(`/wallets/liability?branch_id=${branchId}`),
        apiFetch(`/customers?limit=20${q}`),
      ]);
      if (liabRes.ok) setLiability(await liabRes.json());
      if (custRes.ok) setCustomers(await custRes.json());
    } finally {
      setIsLoading(false);
    }
  }, [branchId, canRead, search, apiFetch]);

  useEffect(() => {
    loadOverview();
  }, [loadOverview]);

  const loadCustomerWallet = useCallback(
    async (c: CustomerItem) => {
      setSelectedCustomer(c);
      setMsg(null);
      const res = await apiFetch(`/wallets/customer/${c.id}`);
      if (res.ok) {
        setWallet(await res.json());
      } else {
        setWallet(null);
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

  const handleAdjust = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!canAdjust || !selectedCustomer || Number(adjAmount) <= 0 || adjReason.trim().length < 3) return;
    if (adjType === "debit_manual" && Number(adjAmount) > Number(wallet?.cached_balance || 0)) {
      setMsg({ type: "error", text: "Debit amount exceeds customer's current wallet balance." });
      return;
    }
    setIsSaving(true);
    setMsg(null);
    try {
      const res = await apiFetch(`/wallets/customer/${selectedCustomer.id}/adjust`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Idempotency-Key": `bm-wal-${selectedCustomer.id}-${Date.now()}`,
        },
        body: JSON.stringify({
          adjustment_type: adjType,
          amount: Number(adjAmount),
          reason: adjReason.trim(),
          expires_in_days: adjType !== "debit_manual" ? Number(adjExpiryDays || 90) : undefined,
          branch_id: branchId,
        }),
      });
      if (res.ok) {
        setAdjAmount("");
        setAdjReason("");
        await loadCustomerWallet(selectedCustomer);
        await loadOverview();
        setMsg({ type: "success", text: "Wallet ledger updated successfully." });
      } else {
        const err = await res.json().catch(() => ({}));
        setMsg({ type: "error", text: err?.error?.message || err?.detail || "Wallet adjustment failed." });
      }
    } finally {
      setIsSaving(false);
    }
  };

  const handleExtendLot = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!canExtend || !extendTarget || extendReason.trim().length < 3) return;
    setIsSaving(true);
    setMsg(null);
    const nextDate = new Date(extendTarget.expires_at);
    nextDate.setDate(nextDate.getDate() + Number(extendDays || 30));
    try {
      const res = await apiFetch(`/wallets/lots/${extendTarget.lot_id}/extend`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          new_expires_at: nextDate.toISOString(),
          reason: extendReason.trim(),
        }),
      });
      if (res.ok) {
        setExtendTarget(null);
        setExtendReason("");
        await loadOverview();
        if (selectedCustomer) await loadCustomerWallet(selectedCustomer);
        setMsg({ type: "success", text: "Credit lot validity extended." });
      } else {
        const err = await res.json().catch(() => ({}));
        setMsg({ type: "error", text: err?.error?.message || err?.detail || "Failed to extend lot." });
      }
    } finally {
      setIsSaving(false);
    }
  };

  return (
    <div className="space-y-6">
      <PortalPageHeader
        title="Customer Wallets & Credits"
        description="Inspect branch wallet liability, immutable credit/debit ledgers, expiring lots, and authorized adjustments."
        badge={<PortalBadge variant="primary">{activeBranch?.name}</PortalBadge>}
        actions={
          <PortalButton variant="outline" onClick={loadOverview} disabled={isLoading}>
            <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
            Refresh
          </PortalButton>
        }
      />

      {msg && (
        <div
          className={`p-3.5 rounded-xl text-xs font-medium border ${
            msg.type === "success"
              ? "bg-emerald-50 text-emerald-800 border-emerald-200"
              : "bg-rose-50 text-rose-800 border-rose-200"
          }`}
        >
          {msg.text}
        </div>
      )}

      {isLoading ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          {[1, 2, 3, 4].map((n) => (
            <PortalSkeletonCard key={n} />
          ))}
        </div>
      ) : liability ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <PortalStatCard
            title="Outstanding Liability"
            value={fmtInr(liability.total_outstanding_liability)}
            period="Total customer credit balance"
            icon={<WalletIcon className="w-4 h-4" />}
          />
          <PortalStatCard
            title="Funded Wallets"
            value={liability.total_wallets_with_balance}
            period="Active customer accounts"
            icon={<CheckCircle2 className="w-4 h-4" />}
          />
          <PortalStatCard
            title="Expiring in 14 Days"
            value={fmtInr(liability.expiring_within_14_days)}
            period={`${liability.expiring_lots?.length || 0} lots`}
            icon={<Clock className="w-4 h-4" />}
          />
          <PortalStatCard
            title="Ledger Integrity"
            value={liability.cache_matches_ledger ? "Verified" : "Check"}
            trend={liability.cache_matches_ledger ? "up" : "down"}
            change={liability.cache_matches_ledger ? "Balanced" : "Mismatch"}
            period="Immutable ledger check"
            icon={<ShieldCheck className="w-4 h-4" />}
          />
        </div>
      ) : null}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <PortalCard className="p-4 space-y-3">
          <div className="relative">
            <Search className="w-3.5 h-3.5 absolute left-3 top-3 text-muted-foreground" />
            <PortalInput
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search customer wallet..."
              className="pl-8 py-2 text-xs"
            />
          </div>
          <div className="space-y-1.5 max-h-[460px] overflow-y-auto">
            {customers.map((c) => (
              <button
                key={c.id}
                type="button"
                onClick={() => loadCustomerWallet(c)}
                className={`w-full text-left p-3 rounded-xl border text-xs transition-all space-y-0.5 cursor-pointer ${
                  selectedCustomer?.id === c.id
                    ? "bg-primary/10 border-primary/40"
                    : "bg-card hover:bg-muted/60 border-border"
                }`}
              >
                <p className="font-bold text-foreground">{c.full_name}</p>
                <p className="text-[11px] text-muted-foreground">{c.phone}</p>
              </button>
            ))}
          </div>
        </PortalCard>

        <PortalCard className="lg:col-span-2 p-5 space-y-5">
          {!selectedCustomer || !wallet ? (
            <div className="py-12 text-center text-xs text-muted-foreground">
              Select a customer to view their wallet balance, active lots, and transaction ledger.
            </div>
          ) : (
            <>
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-border pb-3">
                <div>
                  <h2 className="text-sm font-bold text-foreground">{selectedCustomer.full_name}</h2>
                  <p className="text-[11px] text-muted-foreground">{selectedCustomer.phone}</p>
                </div>
                <div className="text-right">
                  <p className="text-[11px] text-muted-foreground uppercase font-semibold">Current Balance</p>
                  <p className="text-xl font-black text-foreground">{fmtInr(wallet.cached_balance)}</p>
                </div>
              </div>

              {canAdjust && (
                <form onSubmit={handleAdjust} className="p-4 rounded-xl border border-border bg-muted/30 space-y-3">
                  <h3 className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
                    Authorized Manual Wallet Adjustment
                  </h3>
                  <div className="grid grid-cols-1 sm:grid-cols-4 gap-2.5">
                    <select
                      value={adjType}
                      onChange={(e) => setAdjType(e.target.value as any)}
                      className="rounded-xl border border-input bg-background px-3 py-2 text-xs text-foreground"
                    >
                      <option value="credit_goodwill">Goodwill Credit (+)</option>
                      <option value="credit_referral">Referral Credit (+)</option>
                      <option value="debit_manual">Manual Debit (-)</option>
                    </select>
                    <PortalInput
                      type="number"
                      step="0.01"
                      min="1"
                      required
                      value={adjAmount}
                      onChange={(e) => setAdjAmount(e.target.value)}
                      placeholder="Amount (₹)"
                    />
                    {adjType !== "debit_manual" && (
                      <PortalInput
                        type="number"
                        min="1"
                        max="730"
                        value={adjExpiryDays}
                        onChange={(e) => setAdjExpiryDays(e.target.value)}
                        placeholder="Validity (days)"
                      />
                    )}
                    <PortalInput
                      required
                      value={adjReason}
                      onChange={(e) => setAdjReason(e.target.value)}
                      placeholder="Audit reason (min 3 chars)"
                    />
                  </div>
                  <PortalButton type="submit" disabled={isSaving}>
                    <Plus className="w-3.5 h-3.5" />
                    {isSaving ? "Saving..." : "Apply Ledger Entry"}
                  </PortalButton>
                </form>
              )}

              <div className="space-y-2">
                <h3 className="text-xs font-bold uppercase tracking-wider text-muted-foreground flex items-center gap-1.5">
                  <History className="w-3.5 h-3.5 text-primary" /> Transaction Ledger ({wallet.transactions.length})
                </h3>
                <div className="space-y-2 max-h-[280px] overflow-y-auto">
                  {wallet.transactions.length === 0 ? (
                    <p className="text-xs text-muted-foreground py-4 text-center">No wallet transactions yet.</p>
                  ) : (
                    wallet.transactions.map((tx) => (
                      <div
                        key={tx.id}
                        className="flex items-center justify-between p-3 rounded-xl border border-border bg-muted/40 text-xs"
                      >
                        <div>
                          <p className="font-semibold text-foreground capitalize">
                            {tx.tx_type.replace(/_/g, " ")} · {fmtInr(tx.amount)}
                          </p>
                          <p className="text-[11px] text-muted-foreground">
                            {tx.reason || tx.actor_type}
                            {tx.expires_at ? ` · Expires: ${new Date(tx.expires_at).toLocaleDateString()}` : ""}
                          </p>
                        </div>
                        <span className="text-[11px] text-muted-foreground">
                          {new Date(tx.created_at).toLocaleDateString()}
                        </span>
                      </div>
                    ))
                  )}
                </div>
              </div>
            </>
          )}
        </PortalCard>
      </div>

      {liability && liability.expiring_lots?.length > 0 && (
        <PortalCard className="p-5 space-y-3">
          <h2 className="text-sm font-bold text-foreground flex items-center gap-2">
            <CalendarClock className="w-4 h-4 text-primary" /> Expiring Credit Lots (Next 14 Days)
          </h2>
          <div className="space-y-2">
            {liability.expiring_lots.map((lot) => (
              <div
                key={lot.lot_id}
                className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 p-3 rounded-xl border border-border bg-muted/40 text-xs"
              >
                <div>
                  <p className="font-bold text-foreground">
                    {lot.customer_name} ({lot.customer_phone}) · {fmtInr(lot.remaining_amount)}
                  </p>
                  <p className="text-[11px] text-muted-foreground">
                    Expires in {lot.days_remaining} day(s) ({new Date(lot.expires_at).toLocaleDateString()})
                  </p>
                </div>
                {canExtend && (
                  <PortalButton variant="outline" onClick={() => setExtendTarget(lot)}>
                    Extend Expiry
                  </PortalButton>
                )}
              </div>
            ))}
          </div>
        </PortalCard>
      )}

      {extendTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-sm p-4">
          <PortalCard className="w-full max-w-md p-6 space-y-4 shadow-elevation">
            <h3 className="text-base font-bold text-foreground">Extend Wallet Credit Lot</h3>
            <form onSubmit={handleExtendLot} className="space-y-3">
              <div className="space-y-1">
                <label className="text-xs font-semibold text-foreground">Add Days</label>
                <PortalInput
                  type="number"
                  min="1"
                  max="365"
                  required
                  value={extendDays}
                  onChange={(e) => setExtendDays(e.target.value)}
                />
              </div>
              <div className="space-y-1">
                <label className="text-xs font-semibold text-foreground">Reason</label>
                <PortalInput
                  required
                  value={extendReason}
                  onChange={(e) => setExtendReason(e.target.value)}
                  placeholder="Manager courtesy extension"
                />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <PortalButton variant="outline" onClick={() => setExtendTarget(null)}>
                  Cancel
                </PortalButton>
                <PortalButton type="submit" disabled={isSaving}>
                  {isSaving ? "Saving..." : "Extend Validity"}
                </PortalButton>
              </div>
            </form>
          </PortalCard>
        </div>
      )}
    </div>
  );
}
