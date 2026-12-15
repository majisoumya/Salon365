"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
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
  CheckCircle2,
  CreditCard,
  IndianRupee,
  Lock,
  Plus,
  Printer,
  RefreshCw,
  RotateCcw,
  Search,
  ShieldCheck,
} from "lucide-react";

interface PaymentRecord {
  id: string;
  branch_id: string;
  customer_id: string;
  appointment_id?: string | null;
  purpose: string;
  amount: string | number;
  refunded_amount: string | number;
  status: string;
  gateway: string;
  method?: string | null;
  paid_at?: string | null;
  created_at: string;
}

interface AppointmentOption {
  id: string;
  booking_reference?: string;
  customer_name?: string;
  service_name?: string;
  balance_due?: string | number;
  total_amount?: string | number;
  status: string;
}

function fmtInr(v: string | number | null | undefined): string {
  const n = Number(v ?? 0);
  if (Number.isNaN(n)) return "₹0.00";
  return `₹${n.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export default function BranchPaymentsPage() {
  const { activeBranch, hasPermission, apiFetch } = usePortalAuth();
  const branchId = activeBranch?.id;
  const canRead = hasPermission("payments.read", branchId);
  const canRecord = hasPermission("payments.record", branchId);
  const canRefund = hasPermission("payments.refund", branchId);

  const [payments, setPayments] = useState<PaymentRecord[]>([]);
  const [appointments, setAppointments] = useState<AppointmentOption[]>([]);
  const [statusFilter, setStatusFilter] = useState("all");
  const [search, setSearch] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [msg, setMsg] = useState<{ type: "success" | "error"; text: string } | null>(null);

  // Record counter payment modal/panel
  const [showRecord, setShowRecord] = useState(false);
  const [selectedApptId, setSelectedApptId] = useState("");
  const [amount, setAmount] = useState("");
  const [method, setMethod] = useState<"cash" | "card" | "pos" | "upi">("cash");
  const [notes, setNotes] = useState("");

  // Refund modal
  const [refundTarget, setRefundTarget] = useState<PaymentRecord | null>(null);
  const [refundAmount, setRefundAmount] = useState("");
  const [refundReason, setRefundReason] = useState("");

  // Receipt modal
  const [receiptTarget, setReceiptTarget] = useState<PaymentRecord | null>(null);

  const loadData = useCallback(async () => {
    if (!branchId || !canRead) {
      setIsLoading(false);
      return;
    }
    setIsLoading(true);
    try {
      const qs = new URLSearchParams({ branch_id: branchId, limit: "100" });
      if (statusFilter !== "all") qs.set("status", statusFilter);
      const [payRes, apptRes] = await Promise.all([
        apiFetch(`/payments?${qs.toString()}`),
        canRecord ? apiFetch(`/appointments?branch_id=${branchId}&limit=50`) : Promise.resolve(null),
      ]);
      if (payRes.ok) {
        const data = await payRes.json();
        setPayments(Array.isArray(data) ? data : data?.items || []);
      }
      if (apptRes && apptRes.ok) {
        const appts = await apptRes.json();
        setAppointments(Array.isArray(appts) ? appts : appts?.items || []);
      }
    } catch {
      setMsg({ type: "error", text: "Failed to load branch payments." });
    } finally {
      setIsLoading(false);
    }
  }, [branchId, canRead, canRecord, statusFilter, apiFetch]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const filtered = useMemo(() => {
    if (!search.trim()) return payments;
    const q = search.toLowerCase();
    return payments.filter(
      (p) =>
        p.id.toLowerCase().includes(q) ||
        p.purpose.toLowerCase().includes(q) ||
        (p.method || "").toLowerCase().includes(q) ||
        (p.appointment_id || "").toLowerCase().includes(q)
    );
  }, [payments, search]);

  const stats = useMemo(() => {
    const paid = payments
      .filter((p) => p.status === "paid" || p.status === "partially_refunded")
      .reduce((s, p) => s + Number(p.amount || 0), 0);
    const pending = payments
      .filter((p) => p.status === "pending")
      .reduce((s, p) => s + Number(p.amount || 0), 0);
    const refunded = payments.reduce((s, p) => s + Number(p.refunded_amount || 0), 0);
    return { paid, pending, refunded, count: payments.length };
  }, [payments]);

  if (!canRead) {
    return (
      <PortalCard className="p-8 text-center space-y-2 border-amber-200 bg-amber-50/40">
        <Lock className="w-8 h-8 text-amber-600 mx-auto" />
        <h1 className="text-base font-bold text-foreground">Access Denied</h1>
        <p className="text-xs text-muted-foreground">
          Missing <code>payments.read</code> permission for {activeBranch?.name || "this branch"}.
        </p>
      </PortalCard>
    );
  }

  const handleRecordOffline = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!canRecord || !selectedApptId || Number(amount) <= 0) return;
    setIsSaving(true);
    setMsg(null);
    try {
      const res = await apiFetch("/payments/record-offline", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Idempotency-Key": `bm-pos-${selectedApptId}-${Date.now()}`,
        },
        body: JSON.stringify({
          appointment_id: selectedApptId,
          amount: Number(amount),
          method,
          notes: notes.trim() || "Recorded at Branch Register",
        }),
      });
      if (res.ok) {
        setShowRecord(false);
        setSelectedApptId("");
        setAmount("");
        setNotes("");
        await loadData();
        setMsg({ type: "success", text: "Counter payment recorded and verified in register." });
      } else {
        const err = await res.json().catch(() => ({}));
        setMsg({ type: "error", text: err?.error?.message || err?.detail || "Payment recording failed." });
      }
    } finally {
      setIsSaving(false);
    }
  };

  const handleVerify = async (paymentId: string) => {
    setIsSaving(true);
    setMsg(null);
    try {
      const res = await apiFetch(`/payments/${paymentId}/verify`, { method: "POST" });
      if (res.ok) {
        await loadData();
        setMsg({ type: "success", text: "Payment status synchronized from gateway." });
      } else {
        const err = await res.json().catch(() => ({}));
        setMsg({ type: "error", text: err?.error?.message || err?.detail || "Verification failed." });
      }
    } finally {
      setIsSaving(false);
    }
  };

  const handleRefund = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!canRefund || !refundTarget || Number(refundAmount) <= 0) return;
    setIsSaving(true);
    setMsg(null);
    try {
      const res = await apiFetch(`/payments/${refundTarget.id}/refund`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Idempotency-Key": `bm-ref-${refundTarget.id}-${Date.now()}`,
        },
        body: JSON.stringify({
          amount: Number(refundAmount),
          reason: refundReason.trim() || "Branch Manager refund",
        }),
      });
      if (res.ok) {
        setRefundTarget(null);
        setRefundAmount("");
        setRefundReason("");
        await loadData();
        setMsg({ type: "success", text: "Refund processed and recorded in ledger." });
      } else {
        const err = await res.json().catch(() => ({}));
        setMsg({ type: "error", text: err?.error?.message || err?.detail || "Refund failed." });
      }
    } finally {
      setIsSaving(false);
    }
  };

  return (
    <div className="space-y-6">
      <PortalPageHeader
        title="Billing & Register"
        description="Daily counter collections, appointment deposits, receipts, and verified refunds."
        badge={<PortalBadge variant="primary">{activeBranch?.name}</PortalBadge>}
        actions={
          <>
            <PortalButton variant="outline" onClick={loadData} disabled={isLoading}>
              <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
              Refresh
            </PortalButton>
            {canRecord && (
              <PortalButton onClick={() => setShowRecord((p) => !p)}>
                <Plus className="w-3.5 h-3.5" />
                Record Counter Payment
              </PortalButton>
            )}
          </>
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
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <PortalStatCard
            title="Collected"
            value={fmtInr(stats.paid)}
            trend="up"
            change="Verified"
            period={activeBranch?.name}
            icon={<CheckCircle2 className="w-4 h-4" />}
          />
          <PortalStatCard
            title="Pending"
            value={fmtInr(stats.pending)}
            period="Awaiting payment"
            icon={<AlertTriangle className="w-4 h-4" />}
          />
          <PortalStatCard
            title="Refunded"
            value={fmtInr(stats.refunded)}
            period="Processed refunds"
            icon={<RotateCcw className="w-4 h-4" />}
          />
          <PortalStatCard
            title="Transactions"
            value={stats.count}
            period="Branch register entries"
            icon={<CreditCard className="w-4 h-4" />}
          />
        </div>
      )}

      {showRecord && canRecord && (
        <PortalCard className="p-5">
          <form onSubmit={handleRecordOffline} className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3 items-end">
            <div className="space-y-1 sm:col-span-2">
              <label className="text-xs font-semibold text-foreground">Appointment</label>
              <select
                required
                value={selectedApptId}
                onChange={(e) => {
                  const id = e.target.value;
                  setSelectedApptId(id);
                  const found = appointments.find((a) => a.id === id);
                  if (found && !amount) {
                    setAmount(String(found.balance_due || found.total_amount || ""));
                  }
                }}
                className="w-full rounded-xl border border-input bg-background px-3 py-2.5 text-xs text-foreground"
              >
                <option value="">Select branch appointment...</option>
                {appointments.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.customer_name || "Guest"} · {a.booking_reference || a.id.slice(0, 8)} ({a.status})
                  </option>
                ))}
              </select>
            </div>
            <div className="space-y-1">
              <label className="text-xs font-semibold text-foreground">Amount (₹)</label>
              <PortalInput
                type="number"
                step="0.01"
                min="1"
                required
                value={amount}
                onChange={(e) => setAmount(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-semibold text-foreground">Method</label>
              <select
                value={method}
                onChange={(e) => setMethod(e.target.value as any)}
                className="w-full rounded-xl border border-input bg-background px-3 py-2.5 text-xs text-foreground"
              >
                <option value="cash">Cash</option>
                <option value="upi">UPI</option>
                <option value="card">Card</option>
                <option value="pos">POS Terminal</option>
              </select>
            </div>
            <PortalButton type="submit" disabled={isSaving}>
              <IndianRupee className="w-3.5 h-3.5" />
              {isSaving ? "Saving..." : "Record Payment"}
            </PortalButton>
          </form>
        </PortalCard>
      )}

      <PortalCard className="p-4 flex flex-col sm:flex-row gap-3">
        <div className="relative flex-1">
          <Search className="w-3.5 h-3.5 absolute left-3 top-3 text-muted-foreground" />
          <PortalInput
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search payment ID, purpose, or method..."
            className="pl-8 py-2 text-xs"
          />
        </div>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="rounded-xl border border-input bg-background px-3 py-2 text-xs text-foreground"
        >
          <option value="all">All Statuses</option>
          <option value="paid">Paid</option>
          <option value="pending">Pending</option>
          <option value="partially_refunded">Partially Refunded</option>
          <option value="refunded">Refunded</option>
          <option value="failed">Failed</option>
        </select>
      </PortalCard>

      <PortalCard className="p-5 space-y-3">
        {isLoading ? (
          <p className="text-xs text-muted-foreground py-8 text-center">Loading register transactions...</p>
        ) : filtered.length === 0 ? (
          <p className="text-xs text-muted-foreground py-8 text-center">
            No payment transactions recorded for this branch.
          </p>
        ) : (
          <div className="space-y-2.5">
            {filtered.map((p) => (
              <div
                key={p.id}
                className="flex flex-col md:flex-row md:items-center justify-between gap-3 p-3.5 rounded-xl border border-border bg-muted/40 text-xs"
              >
                <div className="space-y-1">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="font-bold text-foreground">{fmtInr(p.amount)}</span>
                    <PortalBadge
                      variant={
                        p.status === "paid"
                          ? "success"
                          : p.status === "pending"
                          ? "warning"
                          : "neutral"
                      }
                    >
                      {p.status.replace("_", " ")}
                    </PortalBadge>
                    <span className="text-[11px] uppercase font-mono text-muted-foreground">
                      {p.method || p.gateway}
                    </span>
                  </div>
                  <p className="text-[11px] text-muted-foreground">
                    Purpose: {p.purpose} · {new Date(p.created_at).toLocaleString()}
                    {Number(p.refunded_amount) > 0 ? ` · Refunded: ${fmtInr(p.refunded_amount)}` : ""}
                  </p>
                </div>

                <div className="flex items-center gap-2 flex-wrap">
                  <PortalButton variant="outline" onClick={() => setReceiptTarget(p)}>
                    <Printer className="w-3.5 h-3.5" />
                    Receipt
                  </PortalButton>
                  {p.status === "pending" && (
                    <PortalButton variant="outline" disabled={isSaving} onClick={() => handleVerify(p.id)}>
                      <ShieldCheck className="w-3.5 h-3.5" />
                      Verify
                    </PortalButton>
                  )}
                  {canRefund &&
                    ["paid", "partially_refunded"].includes(p.status) &&
                    Number(p.amount) > Number(p.refunded_amount) && (
                      <PortalButton
                        variant="outline"
                        disabled={isSaving}
                        onClick={() => {
                          setRefundTarget(p);
                          setRefundAmount(String(Number(p.amount) - Number(p.refunded_amount)));
                        }}
                      >
                        <RotateCcw className="w-3.5 h-3.5 text-rose-500" />
                        Refund
                      </PortalButton>
                    )}
                </div>
              </div>
            ))}
          </div>
        )}
      </PortalCard>

      {refundTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-sm p-4">
          <PortalCard className="w-full max-w-md p-6 space-y-4 shadow-elevation">
            <h3 className="text-base font-bold text-foreground">Process Verified Refund</h3>
            <form onSubmit={handleRefund} className="space-y-3">
              <div className="space-y-1">
                <label className="text-xs font-semibold text-foreground">Refund Amount (₹)</label>
                <PortalInput
                  type="number"
                  step="0.01"
                  min="1"
                  max={Number(refundTarget.amount) - Number(refundTarget.refunded_amount)}
                  required
                  value={refundAmount}
                  onChange={(e) => setRefundAmount(e.target.value)}
                />
              </div>
              <div className="space-y-1">
                <label className="text-xs font-semibold text-foreground">Reason</label>
                <PortalInput
                  required
                  value={refundReason}
                  onChange={(e) => setRefundReason(e.target.value)}
                  placeholder="Customer cancellation / service adjustment"
                />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <PortalButton variant="outline" onClick={() => setRefundTarget(null)}>
                  Cancel
                </PortalButton>
                <PortalButton type="submit" disabled={isSaving}>
                  {isSaving ? "Processing..." : "Confirm Refund"}
                </PortalButton>
              </div>
            </form>
          </PortalCard>
        </div>
      )}

      {receiptTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-sm p-4">
          <PortalCard className="w-full max-w-md p-6 space-y-4 shadow-elevation">
            <div className="flex items-center justify-between border-b border-border pb-3">
              <div>
                <h3 className="text-base font-bold text-foreground">Salon360 Payment Receipt</h3>
                <p className="text-[11px] text-muted-foreground">{activeBranch?.name}</p>
              </div>
              <PortalBadge variant="success">{receiptTarget.status}</PortalBadge>
            </div>
            <div className="space-y-2 text-xs">
              <div className="flex justify-between">
                <span className="text-muted-foreground">Payment ID</span>
                <span className="font-mono text-foreground">{receiptTarget.id.slice(0, 12)}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-muted-foreground">Purpose</span>
                <span className="font-semibold text-foreground">{receiptTarget.purpose}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-muted-foreground">Method</span>
                <span className="uppercase font-semibold text-foreground">
                  {receiptTarget.method || receiptTarget.gateway}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-muted-foreground">Amount</span>
                <span className="font-bold text-foreground">{fmtInr(receiptTarget.amount)}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-muted-foreground">Date</span>
                <span className="text-foreground">{new Date(receiptTarget.created_at).toLocaleString()}</span>
              </div>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <PortalButton variant="outline" onClick={() => window.print()}>
                Print
              </PortalButton>
              <PortalButton onClick={() => setReceiptTarget(null)}>Close</PortalButton>
            </div>
          </PortalCard>
        </div>
      )}
    </div>
  );
}
