"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useAuth } from "@/lib/auth-context";
import { useBranch } from "@/lib/branch-context";
import { useToast } from "@/components/ui/toast";
import {
  AlertTriangle,
  CalendarClock,
  CheckCircle2,
  Clock,
  History,
  IndianRupee,
  Plus,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Wallet as WalletIcon,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { StatCard } from "@/components/ui/stat-card";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000/api/v1";

interface ExpiringLotItem {
  lot_id: string;
  wallet_id: string;
  customer_id: string;
  customer_name: string;
  customer_phone: string;
  tx_type: string;
  original_amount: string;
  remaining_amount: string;
  expires_at: string;
  days_remaining: number;
}

interface LiabilityBucket {
  bucket: string;
  lots_count: number;
  total_amount: string;
}

interface WalletLiabilityReport {
  total_wallets_with_balance: number;
  total_outstanding_liability: string;
  expiring_within_14_days: string;
  ledger_sum: string;
  cache_matches_ledger: boolean;
  buckets: LiabilityBucket[];
  expiring_lots: ExpiringLotItem[];
}

interface WalletTransactionItem {
  id: string;
  tx_type: string;
  amount: string;
  remaining_amount: string;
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
  cached_balance: string;
  currency: string;
  active_lots: WalletTransactionItem[];
  transactions: WalletTransactionItem[];
}

interface CancellationRecord {
  id: string;
  appointment_id: string;
  customer_id: string;
  customer_name?: string | null;
  initiated_by: string;
  hours_before_start: string;
  outcome: string;
  advance_paid_amount: string;
  credited_amount: string;
  refunded_amount: string;
  forfeited_amount: string;
  force_majeure_override: boolean;
  reason?: string | null;
  created_at: string;
}

interface CustomerOption {
  id: string;
  full_name: string;
  phone_e164: string;
}

export default function WalletsAndCancellationsPage() {
  const { token, hasPermission, isOwner } = useAuth();
  const { activeBranch, branches } = useBranch();
  const { showToast } = useToast();

  const currentBranch = activeBranch || branches[0];
  const canRead = isOwner || hasPermission("wallet.read");
  const canAdjust = isOwner || hasPermission("wallet.adjust");
  const canExtend = isOwner || hasPermission("wallet.extend");

  const [report, setReport] = useState<WalletLiabilityReport | null>(null);
  const [cancellations, setCancellations] = useState<CancellationRecord[]>([]);
  const [customers, setCustomers] = useState<CustomerOption[]>([]);
  const [selectedCustomerId, setSelectedCustomerId] = useState<string>("");
  const [customerWallet, setCustomerWallet] = useState<WalletSummary | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [isExpiringSweep, setIsExpiringSweep] = useState<boolean>(false);

  // Extend Expiry Modal
  const [extendTargetLot, setExtendTargetLot] = useState<{
    lot_id: string;
    customer_name?: string;
    remaining_amount: string;
    expires_at?: string | null;
  } | null>(null);
  const [extendDate, setExtendDate] = useState<string>("");
  const [extendReason, setExtendReason] = useState<string>("");
  const [isSubmittingExtend, setIsSubmittingExtend] = useState<boolean>(false);

  // Manual Adjustment Modal
  const [adjustModalOpen, setAdjustModalOpen] = useState<boolean>(false);
  const [adjustForm, setAdjustForm] = useState({
    adjustment_type: "credit_goodwill" as "credit_goodwill" | "credit_referral" | "debit_manual",
    amount: "250.00",
    reason: "",
    expires_in_days: "90",
  });
  const [isSubmittingAdjust, setIsSubmittingAdjust] = useState<boolean>(false);

  const loadDashboardData = useCallback(async () => {
    if (!token || !canRead) {
      setIsLoading(false);
      return;
    }
    setIsLoading(true);
    try {
      const headers = { Authorization: `Bearer ${token}` };
      const branchQ = currentBranch?.id ? `?branch_id=${currentBranch.id}&limit=50` : "?limit=50";

      const [repRes, cancelRes, custRes] = await Promise.all([
        fetch(`${API_BASE_URL}/wallets/liability?expiring_within_days=14`, { headers }),
        fetch(`${API_BASE_URL}/cancellations/history${branchQ}`, { headers }),
        fetch(`${API_BASE_URL}/customers?limit=100`, { headers }),
      ]);

      if (repRes.ok) {
        setReport(await repRes.json());
      }
      if (cancelRes.ok) {
        setCancellations(await cancelRes.json());
      }
      if (custRes.ok) {
        const custList: CustomerOption[] = await custRes.json();
        setCustomers(custList);
        if (!selectedCustomerId && custList.length > 0) {
          setSelectedCustomerId(custList[0].id);
        }
      }
    } catch {
      showToast("Failed to load wallet liability and cancellation logs.", "error", "Load Error");
    } finally {
      setIsLoading(false);
    }
  }, [token, canRead, currentBranch?.id, selectedCustomerId, showToast]);

  const loadCustomerWallet = useCallback(async () => {
    if (!token || !canRead || !selectedCustomerId) return;
    try {
      const res = await fetch(`${API_BASE_URL}/wallets/customer/${selectedCustomerId}`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        setCustomerWallet(await res.json());
      }
    } catch {
      // Ignore quietly
    }
  }, [token, canRead, selectedCustomerId]);

  useEffect(() => {
    loadDashboardData();
  }, [loadDashboardData]);

  useEffect(() => {
    loadCustomerWallet();
  }, [loadCustomerWallet]);

  const handleRunExpirySweep = async () => {
    if (!token) return;
    setIsExpiringSweep(true);
    try {
      const res = await fetch(`${API_BASE_URL}/wallets/expire-due`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        const d = await res.json();
        showToast(
          `Expired ${d.expired_lots_count} overdue credit lot(s) totaling ₹${d.expired_total_amount}.`,
          "info",
          "Expiry Sweep Complete"
        );
        loadDashboardData();
        loadCustomerWallet();
      } else {
        const err = await res.json().catch(() => ({}));
        showToast(err?.message || "Expiry sweep failed.", "error", "Error");
      }
    } catch {
      showToast("Network error running expiry sweep.", "error", "Error");
    } finally {
      setIsExpiringSweep(false);
    }
  };

  const handleExtendSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !extendTargetLot || !extendDate || extendReason.trim().length < 3) return;
    setIsSubmittingExtend(true);
    try {
      const isoDate = new Date(`${extendDate}T23:59:59Z`).toISOString();
      const res = await fetch(`${API_BASE_URL}/wallets/lots/${extendTargetLot.lot_id}/extend`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          new_expires_at: isoDate,
          reason: extendReason.trim(),
        }),
      });
      if (res.ok) {
        showToast("Credit lot extended using append-only reversal & reissue.", "success", "Extended");
        setExtendTargetLot(null);
        setExtendReason("");
        loadDashboardData();
        loadCustomerWallet();
      } else {
        const err = await res.json().catch(() => ({}));
        showToast(err?.message || "Failed to extend lot expiry.", "error", "Extension Denied");
      }
    } catch {
      showToast("Network error extending credit lot.", "error", "Error");
    } finally {
      setIsSubmittingExtend(false);
    }
  };

  const handleAdjustSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !selectedCustomerId || adjustReasonTooShort(adjustForm.reason)) return;
    setIsSubmittingAdjust(true);
    try {
      const res = await fetch(`${API_BASE_URL}/wallets/customer/${selectedCustomerId}/adjust`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
          "Idempotency-Key": `adj-${selectedCustomerId}-${Date.now()}`,
        },
        body: JSON.stringify({
          adjustment_type: adjustForm.adjustment_type,
          amount: parseFloat(adjustForm.amount),
          reason: adjustForm.reason.trim(),
          expires_in_days:
            adjustForm.adjustment_type !== "debit_manual" && adjustForm.expires_in_days
              ? parseInt(adjustForm.expires_in_days, 10)
              : null,
          branch_id: currentBranch?.id || null,
        }),
      });
      if (res.ok) {
        showToast("Wallet ledger entry recorded.", "success", "Wallet Adjusted");
        setAdjustModalOpen(false);
        setAdjustForm({ ...adjustForm, reason: "" });
        loadDashboardData();
        loadCustomerWallet();
      } else {
        const err = await res.json().catch(() => ({}));
        showToast(err?.message || "Wallet adjustment failed.", "error", "Adjustment Error");
      }
    } catch {
      showToast("Network error adjusting wallet.", "error", "Error");
    } finally {
      setIsSubmittingAdjust(false);
    }
  };

  function adjustReasonTooShort(r: string) {
    if (r.trim().length < 3) {
      showToast("Please provide a clear audit reason (min 3 chars).", "warning", "Reason Required");
      return true;
    }
    return false;
  }

  if (!canRead) {
    return (
      <EmptyState
        icon={<ShieldAlert className="w-8 h-8 text-rose-500" />}
        title="Access Restricted"
        description="You need the 'wallet.read' permission to view customer wallets, credit lots, and cancellation outcomes."
      />
    );
  }

  return (
    <div className="space-y-6 pb-10">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-black tracking-tight text-foreground flex items-center gap-2">
            <WalletIcon className="w-6 h-6 text-primary" />
            Customer Wallets & Cancellation Ledger
          </h1>
          <p className="text-xs text-muted-foreground mt-1">
            Append-only FEFO credit lots, expiry management, liability buckets, and cancellation forfeiture audit trail.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {canAdjust && (
            <Button
              variant="outline"
              size="sm"
              onClick={handleRunExpirySweep}
              isLoading={isExpiringSweep}
              className="text-xs gap-1.5"
            >
              <Clock className="w-3.5 h-3.5" /> Run Expiry Sweep
            </Button>
          )}
          <Button variant="outline" size="sm" onClick={loadDashboardData} className="text-xs gap-1.5">
            <RefreshCw className="w-3.5 h-3.5" /> Refresh
          </Button>
        </div>
      </div>

      {/* Liability Metrics */}
      {isLoading ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-24 w-full" />
        </div>
      ) : (
        report && (
          <>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              <StatCard
                title="Outstanding Wallet Liability"
                value={`₹${report.total_outstanding_liability}`}
                icon={<IndianRupee className="w-4 h-4 text-primary" />}
              />
              <StatCard
                title="Expiring Within 14 Days"
                value={`₹${report.expiring_within_14_days}`}
                icon={<AlertTriangle className="w-4 h-4 text-amber-600" />}
              />
              <StatCard
                title="Active Credit Wallets"
                value={report.total_wallets_with_balance}
                icon={<WalletIcon className="w-4 h-4 text-emerald-600" />}
              />
              <StatCard
                title="Ledger Integrity Check"
                value={report.cache_matches_ledger ? "Exact Match" : "Mismatch"}
                change={`Sum: ₹${report.ledger_sum}`}
                trend={report.cache_matches_ledger ? "up" : "down"}
                icon={<ShieldCheck className="w-4 h-4 text-emerald-600" />}
              />
            </div>

            {/* Expiry Buckets */}
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
              {report.buckets.map((b) => (
                <Card key={b.bucket} className="border-border">
                  <CardContent className="p-3.5 text-xs space-y-1">
                    <div className="text-muted-foreground font-semibold">{b.bucket}</div>
                    <div className="text-base font-black font-mono text-foreground">₹{b.total_amount}</div>
                    <div className="text-[11px] text-muted-foreground">{b.lots_count} open credit lot(s)</div>
                  </CardContent>
                </Card>
              ))}
            </div>
          </>
        )
      )}

      {/* Expiring Soon Credit Lots */}
      <Card className="border-border">
        <CardHeader className="py-3.5 px-5 border-b border-border flex items-center justify-between">
          <CardTitle className="text-sm font-bold flex items-center gap-2">
            <CalendarClock className="w-4 h-4 text-amber-600" />
            Credit Lots Expiring Within 14 Days
          </CardTitle>
        </CardHeader>
        <CardContent className="p-0">
          {!report || report.expiring_lots.length === 0 ? (
            <div className="p-6 text-center text-xs text-muted-foreground flex flex-col items-center gap-1.5">
              <CheckCircle2 className="w-6 h-6 text-emerald-500 opacity-70" />
              <span>No wallet credits expiring within the next 14 days.</span>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left">
                <thead className="bg-muted/50 text-muted-foreground border-b border-border">
                  <tr>
                    <th className="py-2.5 px-4 font-semibold">Customer</th>
                    <th className="py-2.5 px-4 font-semibold">Credit Type</th>
                    <th className="py-2.5 px-4 font-semibold">Remaining / Orig</th>
                    <th className="py-2.5 px-4 font-semibold">Expires</th>
                    <th className="py-2.5 px-4 font-semibold text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {report.expiring_lots.map((lot) => (
                    <tr key={lot.lot_id} className="hover:bg-muted/30">
                      <td className="py-3 px-4">
                        <div className="font-semibold text-foreground">{lot.customer_name}</div>
                        <div className="text-[11px] font-mono text-muted-foreground">{lot.customer_phone}</div>
                      </td>
                      <td className="py-3 px-4 font-mono">{lot.tx_type}</td>
                      <td className="py-3 px-4 font-mono">
                        <span className="font-bold text-foreground">₹{lot.remaining_amount}</span>
                        <span className="text-muted-foreground"> / ₹{lot.original_amount}</span>
                      </td>
                      <td className="py-3 px-4">
                        <Badge variant="warning">{lot.days_remaining}d left</Badge>
                        <div className="text-[10px] text-muted-foreground mt-0.5">
                          {new Date(lot.expires_at).toLocaleDateString()}
                        </div>
                      </td>
                      <td className="py-3 px-4 text-right">
                        {canExtend && (
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => {
                              const nextMonth = new Date(Date.now() + 30 * 86400 * 1000)
                                .toISOString()
                                .split("T")[0];
                              setExtendTargetLot(lot);
                              setExtendDate(nextMonth);
                              setExtendReason("");
                            }}
                            className="h-7 text-[11px]"
                          >
                            Extend Expiry
                          </Button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Customer Wallet Inspector & Ledger */}
      <Card className="border-border">
        <CardHeader className="py-3.5 px-5 border-b border-border flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <CardTitle className="text-sm font-bold flex items-center gap-2">
            <History className="w-4 h-4 text-primary" />
            Customer Wallet Inspector & Ledger
          </CardTitle>
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={selectedCustomerId}
              onChange={(e) => setSelectedCustomerId(e.target.value)}
              className="text-xs rounded-md border border-border bg-card px-2.5 py-1.5 text-foreground"
            >
              {customers.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.full_name} ({c.phone_e164})
                </option>
              ))}
            </select>
            {canAdjust && selectedCustomerId && (
              <Button size="sm" onClick={() => setAdjustModalOpen(true)} className="text-xs gap-1">
                <Plus className="w-3.5 h-3.5" /> Adjust / Goodwill
              </Button>
            )}
          </div>
        </CardHeader>
        <CardContent className="p-5 space-y-4 text-xs">
          {customerWallet ? (
            <>
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-3.5 rounded-xl bg-muted/40 border border-border">
                <div>
                  <span className="text-muted-foreground">Spendable Balance (FEFO Non-Expired):</span>
                  <div className="text-2xl font-black font-mono text-primary">
                    ₹{customerWallet.cached_balance}
                  </div>
                </div>
                <div className="text-right">
                  <div className="font-semibold text-foreground">{customerWallet.customer_name}</div>
                  <div className="font-mono text-[11px] text-muted-foreground">
                    {customerWallet.active_lots.length} active credit lot(s)
                  </div>
                </div>
              </div>

              {customerWallet.active_lots.length > 0 && (
                <div>
                  <h4 className="font-semibold text-muted-foreground uppercase text-[11px] mb-2">
                    Active Credit Lots (FEFO Order)
                  </h4>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                    {customerWallet.active_lots.map((lot) => (
                      <div
                        key={lot.id}
                        className="p-3 rounded-lg border border-border flex items-center justify-between bg-card"
                      >
                        <div>
                          <div className="font-mono font-semibold text-foreground">{lot.tx_type}</div>
                          <div className="text-[11px] text-muted-foreground">
                            {lot.expires_at
                              ? `Expires: ${new Date(lot.expires_at).toLocaleDateString()}`
                              : "No expiry"}
                          </div>
                        </div>
                        <div className="flex items-center gap-2">
                          <span className="font-mono font-bold text-emerald-600">
                            ₹{lot.remaining_amount}
                          </span>
                          {canExtend && (
                            <Button
                              variant="outline"
                              size="sm"
                              onClick={() => {
                                const nextMonth = new Date(Date.now() + 30 * 86400 * 1000)
                                  .toISOString()
                                  .split("T")[0];
                                setExtendTargetLot({
                                  lot_id: lot.id,
                                  customer_name: customerWallet.customer_name || "",
                                  remaining_amount: lot.remaining_amount,
                                  expires_at: lot.expires_at,
                                });
                                setExtendDate(nextMonth);
                                setExtendReason("");
                              }}
                              className="h-7 text-[11px]"
                            >
                              Extend
                            </Button>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              <div>
                <h4 className="font-semibold text-muted-foreground uppercase text-[11px] mb-2">
                  Immutable Transaction History
                </h4>
                <div className="border border-border rounded-lg divide-y divide-border max-h-64 overflow-y-auto">
                  {customerWallet.transactions.length === 0 ? (
                    <div className="p-4 text-center text-muted-foreground">
                      No wallet transactions recorded yet for this client.
                    </div>
                  ) : (
                    customerWallet.transactions.map((tx) => {
                      const isPositive = parseFloat(tx.amount) > 0;
                      return (
                        <div key={tx.id} className="p-2.5 flex items-center justify-between">
                          <div>
                            <div className="font-mono font-semibold text-foreground">{tx.tx_type}</div>
                            <div className="text-[11px] text-muted-foreground">{tx.reason}</div>
                          </div>
                          <div className="text-right font-mono">
                            <div className={isPositive ? "text-emerald-600 font-bold" : "text-rose-600 font-bold"}>
                              {isPositive ? `+₹${tx.amount}` : `-₹${tx.amount.replace("-", "")}`}
                            </div>
                            <div className="text-[10px] text-muted-foreground">
                              {new Date(tx.created_at).toLocaleString()}
                            </div>
                          </div>
                        </div>
                      );
                    })
                  )}
                </div>
              </div>
            </>
          ) : (
            <div className="p-4 text-center text-muted-foreground">Select a customer to view wallet ledger.</div>
          )}
        </CardContent>
      </Card>

      {/* Cancellation Financial Outcomes Ledger */}
      <Card className="border-border">
        <CardHeader className="py-3.5 px-5 border-b border-border">
          <CardTitle className="text-sm font-bold">Cancellation Outcomes & Forfeiture Ledger</CardTitle>
        </CardHeader>
        <CardContent className="p-0">
          {cancellations.length === 0 ? (
            <div className="p-6 text-center text-xs text-muted-foreground">
              No policy-evaluated cancellations recorded yet.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left">
                <thead className="bg-muted/50 text-muted-foreground border-b border-border">
                  <tr>
                    <th className="py-2.5 px-4 font-semibold">Client & Initiator</th>
                    <th className="py-2.5 px-4 font-semibold">Notice</th>
                    <th className="py-2.5 px-4 font-semibold">Outcome</th>
                    <th className="py-2.5 px-4 font-semibold">Credited / Refunded / Forfeited</th>
                    <th className="py-2.5 px-4 font-semibold">Reason</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {cancellations.map((c) => (
                    <tr key={c.id} className="hover:bg-muted/30">
                      <td className="py-3 px-4">
                        <div className="font-semibold text-foreground">{c.customer_name || c.customer_id.slice(0, 8)}</div>
                        <div className="text-[10px] uppercase text-muted-foreground">
                          By: {c.initiated_by} {c.force_majeure_override && "• Force Majeure"}
                        </div>
                      </td>
                      <td className="py-3 px-4 font-mono">{c.hours_before_start}h</td>
                      <td className="py-3 px-4">
                        <Badge
                          variant={
                            c.outcome === "forfeit"
                              ? "destructive"
                              : c.outcome === "wallet_credit" || c.outcome === "refund_to_source"
                              ? "success"
                              : "warning"
                          }
                        >
                          {c.outcome}
                        </Badge>
                      </td>
                      <td className="py-3 px-4 font-mono text-[11px]">
                        <span className="text-emerald-600">Cr: ₹{c.credited_amount}</span> &bull;{" "}
                        <span className="text-blue-600">Ref: ₹{c.refunded_amount}</span> &bull;{" "}
                        <span className="text-rose-600">Forf: ₹{c.forfeited_amount}</span>
                      </td>
                      <td className="py-3 px-4 text-muted-foreground max-w-xs truncate">{c.reason}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Extend Expiry Modal */}
      <Dialog
        isOpen={Boolean(extendTargetLot)}
        onClose={() => setExtendTargetLot(null)}
        title="Extend Credit Lot Validity"
        description="Reversal-and-reissue preserves full immutable history without editing past rows."
        className="max-w-md"
      >
        <form onSubmit={handleExtendSubmit} className="space-y-3 text-xs">
          <div>
            <label className="block font-semibold mb-1">New Expiration Date *</label>
            <Input type="date" value={extendDate} onChange={(e) => setExtendDate(e.target.value)} required />
          </div>
          <div>
            <label className="block font-semibold mb-1">Audit Reason (Mandatory) *</label>
            <Input
              placeholder="e.g., VIP retention courtesy extension"
              value={extendReason}
              onChange={(e) => setExtendReason(e.target.value)}
              required
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="outline" size="sm" onClick={() => setExtendTargetLot(null)}>
              Cancel
            </Button>
            <Button type="submit" size="sm" isLoading={isSubmittingExtend}>
              Confirm Extension
            </Button>
          </div>
        </form>
      </Dialog>

      {/* Manual Wallet Adjustment Modal */}
      <Dialog
        isOpen={adjustModalOpen}
        onClose={() => setAdjustModalOpen(false)}
        title="Manual Wallet Adjustment"
        description="Append a goodwill credit, referral reward, or manual debit adjustment to the ledger."
        className="max-w-md"
      >
        <form onSubmit={handleAdjustSubmit} className="space-y-3 text-xs">
          <div>
            <label className="block font-semibold mb-1">Adjustment Type *</label>
            <select
              value={adjustForm.adjustment_type}
              onChange={(e: any) => setAdjustForm({ ...adjustForm, adjustment_type: e.target.value })}
              className="w-full rounded-md border border-border bg-card px-2.5 py-2 text-foreground"
            >
              <option value="credit_goodwill">Goodwill Credit (+)</option>
              <option value="credit_referral">Referral Reward Credit (+)</option>
              <option value="debit_manual">Manual Debit Adjustment (-)</option>
            </select>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-semibold mb-1">Amount (INR) *</label>
              <Input
                type="number"
                step="0.01"
                min="0.01"
                value={adjustForm.amount}
                onChange={(e) => setAdjustForm({ ...adjustForm, amount: e.target.value })}
                required
              />
            </div>
            {adjustForm.adjustment_type !== "debit_manual" && (
              <div>
                <label className="block font-semibold mb-1">Validity (Days, optional)</label>
                <Input
                  type="number"
                  min="1"
                  value={adjustForm.expires_in_days}
                  onChange={(e) => setAdjustForm({ ...adjustForm, expires_in_days: e.target.value })}
                />
              </div>
            )}
          </div>
          <div>
            <label className="block font-semibold mb-1">Mandatory Audit Reason *</label>
            <Input
              placeholder="e.g., Service recovery goodwill credit"
              value={adjustForm.reason}
              onChange={(e) => setAdjustForm({ ...adjustForm, reason: e.target.value })}
              required
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="outline" size="sm" onClick={() => setAdjustModalOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" size="sm" isLoading={isSubmittingAdjust}>
              Record Adjustment
            </Button>
          </div>
        </form>
      </Dialog>
    </div>
  );
}
