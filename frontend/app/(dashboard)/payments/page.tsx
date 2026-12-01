"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { useAuth } from "@/lib/auth-context";
import { useBranch } from "@/lib/branch-context";
import { useToast } from "@/components/ui/toast";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  CreditCard,
  History,
  IndianRupee,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
  XCircle,
  Plus,
  Link2,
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

interface PaymentTransactionItem {
  id: string;
  event_type: string;
  amount: string;
  currency: string;
  status_before?: string | null;
  status_after?: string | null;
  gateway_event_id?: string | null;
  created_at: string;
}

interface RefundItem {
  id: string;
  payment_id: string;
  amount: string;
  currency: string;
  reason?: string | null;
  status: string;
  gateway_refund_id?: string | null;
  created_at: string;
}

interface PaymentRecord {
  id: string;
  branch_id: string;
  customer_id: string;
  appointment_id?: string | null;
  purpose: string;
  attempt_no: number;
  amount: string;
  refunded_amount: string;
  currency: string;
  status: string;
  gateway: string;
  gateway_link_id?: string | null;
  gateway_payment_id?: string | null;
  method?: string | null;
  failure_reason?: string | null;
  paid_at?: string | null;
  created_at: string;
  transactions: PaymentTransactionItem[];
  refunds: RefundItem[];
}

interface ReconException {
  id: string;
  payment_id?: string | null;
  appointment_id?: string | null;
  gateway: string;
  gateway_payment_id?: string | null;
  exception_type: string;
  expected_amount?: string | null;
  observed_amount?: string | null;
  status: string;
  resolution_note?: string | null;
  created_at: string;
}

interface GatewayStatus {
  configured_provider: string;
  active_gateway: string;
  live_credentials_configured: boolean;
  webhook_secret_configured: boolean;
  sandbox_mode: boolean;
  pci_mode: string;
}

const STATUS_BADGES: Record<
  string,
  { variant: "success" | "warning" | "destructive" | "muted" | "primary"; label: string }
> = {
  paid: { variant: "success", label: "Paid" },
  pending: { variant: "warning", label: "Pending" },
  created: { variant: "muted", label: "Created" },
  failed: { variant: "destructive", label: "Failed" },
  expired: { variant: "muted", label: "Expired" },
  partially_refunded: { variant: "primary", label: "Part Refunded" },
  refunded: { variant: "muted", label: "Refunded" },
  cancelled: { variant: "muted", label: "Cancelled" },
};

export default function PaymentsDashboardPage() {
  const { token, hasPermission, isOwner } = useAuth();
  const { branches, activeBranch } = useBranch();
  const { showToast } = useToast();

  const currentBranch = activeBranch || branches[0];
  const canRead = isOwner || hasPermission("payments.read");
  const canRecord = isOwner || hasPermission("payments.record");

  const [payments, setPayments] = useState<PaymentRecord[]>([]);
  const [exceptions, setExceptions] = useState<ReconException[]>([]);
  const [gatewayStatus, setGatewayStatus] = useState<GatewayStatus | null>(null);
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [isReconciling, setIsReconciling] = useState<boolean>(false);

  // Modals
  const [selectedPayment, setSelectedPayment] = useState<PaymentRecord | null>(null);
  const [refundTarget, setRefundTarget] = useState<PaymentRecord | null>(null);
  const [refundAmount, setRefundAmount] = useState<string>("");
  const [refundReason, setRefundReason] = useState<string>("");
  const [isSubmittingRefund, setIsSubmittingRefund] = useState<boolean>(false);

  const [resolveTarget, setResolveTarget] = useState<ReconException | null>(null);
  const [resolveNote, setResolveNote] = useState<string>("");
  const [isResolving, setIsResolving] = useState<boolean>(false);

  // Counter / Offline Payment Recording Modal
  const [offlineModalOpen, setOfflineModalOpen] = useState<boolean>(false);
  const [unpaidAppointments, setUnpaidAppointments] = useState<
    { id: string; customer_name?: string; primary_service_name?: string; balance_due: string; status: string }[]
  >([]);
  const [offlineForm, setOfflineForm] = useState({
    appointmentId: "",
    amount: "",
    method: "upi" as "cash" | "upi" | "card" | "pos",
    notes: "",
  });
  const [isSubmittingOffline, setIsSubmittingOffline] = useState<boolean>(false);

  const loadData = useCallback(async () => {
    if (!token || !canRead) {
      setIsLoading(false);
      return;
    }
    setIsLoading(true);
    try {
      const params = new URLSearchParams({ limit: "100" });
      if (currentBranch?.id) params.set("branch_id", currentBranch.id);
      if (statusFilter !== "all") params.set("status", statusFilter);

      const headers = { Authorization: `Bearer ${token}` };
      const [payRes, excRes, gwRes] = await Promise.all([
        fetch(`${API_BASE_URL}/payments?${params.toString()}`, { headers }),
        fetch(`${API_BASE_URL}/payments/reconciliation/exceptions?limit=50`, { headers }),
        fetch(`${API_BASE_URL}/payments/gateway-status`, { headers }),
      ]);

      if (payRes.ok) {
        const payData = await payRes.json();
        setPayments(payData.items || []);
      }
      if (excRes.ok) {
        setExceptions(await excRes.json());
      }
      if (gwRes.ok) {
        setGatewayStatus(await gwRes.json());
      }
    } catch {
      showToast("Failed to load payment records.", "error", "Load Error");
    } finally {
      setIsLoading(false);
    }
  }, [token, canRead, currentBranch?.id, statusFilter, showToast]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const metrics = useMemo(() => {
    let collected = 0;
    let pendingCount = 0;
    let failedCount = 0;
    payments.forEach((p) => {
      if (p.status === "paid" || p.status === "partially_refunded") {
        collected += Math.max(0, parseFloat(p.amount) - parseFloat(p.refunded_amount || "0"));
      } else if (p.status === "pending") {
        pendingCount += 1;
      } else if (p.status === "failed" || p.status === "expired") {
        failedCount += 1;
      }
    });
    const openExceptions = exceptions.filter((e) => e.status === "open").length;
    return { collected, pendingCount, failedCount, openExceptions };
  }, [payments, exceptions]);

  const handleVerifyStatus = async (paymentId: string) => {
    if (!token) return;
    try {
      const res = await fetch(`${API_BASE_URL}/payments/${paymentId}/verify`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        showToast("Synced payment status with gateway.", "success", "Verified");
        loadData();
      } else {
        const err = await res.json().catch(() => ({}));
        showToast(err?.message || "Verification failed.", "error", "Gateway Error");
      }
    } catch {
      showToast("Network error verifying payment.", "error", "Error");
    }
  };

  const handleRunReconciliation = async () => {
    if (!token) return;
    setIsReconciling(true);
    try {
      const now = new Date();
      const yesterday = new Date(now.getTime() - 24 * 60 * 60 * 1000);
      const res = await fetch(`${API_BASE_URL}/payments/reconcile`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          from_dt: yesterday.toISOString(),
          to_dt: now.toISOString(),
        }),
      });
      if (res.ok) {
        const summary = await res.json();
        showToast(
          `Checked ${summary.checked_local_payments} local & ${summary.checked_gateway_records} gateway records. New exceptions: ${summary.new_exceptions_count}.`,
          summary.new_exceptions_count > 0 ? "warning" : "success",
          "Reconciliation Complete"
        );
        loadData();
      } else {
        const err = await res.json().catch(() => ({}));
        showToast(err?.message || "Reconciliation failed.", "error", "Reconcile Error");
      }
    } catch {
      showToast("Network error running reconciliation.", "error", "Error");
    } finally {
      setIsReconciling(false);
    }
  };

  const handleExpireStale = async () => {
    if (!token) return;
    try {
      const res = await fetch(`${API_BASE_URL}/payments/expire-stale`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        const d = await res.json();
        showToast(`Expired ${d.expired_count} overdue payment link(s).`, "info", "TTL Cleanup");
        loadData();
      }
    } catch {
      showToast("Failed to run TTL expiry check.", "error", "Error");
    }
  };

  const openOfflineModal = async () => {
    if (!token) return;
    setOfflineModalOpen(true);
    try {
      const params = new URLSearchParams({ limit: "50" });
      if (currentBranch?.id) params.set("branch_id", currentBranch.id);
      const res = await fetch(`${API_BASE_URL}/appointments?${params.toString()}`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        const appts: any[] = await res.json();
        const due = appts.filter(
          (a) => parseFloat(a.balance_due || "0") > 0 && !["cancelled", "no_show", "expired"].includes(a.status)
        );
        setUnpaidAppointments(due);
        if (due.length > 0) {
          setOfflineForm((prev) => ({
            ...prev,
            appointmentId: due[0].id,
            amount: String(due[0].balance_due),
          }));
        }
      }
    } catch {
      showToast("Unable to load appointments with open balances.", "error", "Error");
    }
  };

  const handleSubmitOfflinePayment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !offlineForm.appointmentId) return;
    setIsSubmittingOffline(true);
    try {
      const res = await fetch(`${API_BASE_URL}/payments/record-offline`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          appointment_id: offlineForm.appointmentId,
          amount: parseFloat(offlineForm.amount),
          method: offlineForm.method,
          notes: offlineForm.notes.trim() || undefined,
        }),
      });
      if (res.ok) {
        showToast("Counter payment recorded and booking balance updated.", "success", "Settled");
        setOfflineModalOpen(false);
        loadData();
      } else {
        const err = await res.json().catch(() => ({}));
        showToast(err?.message || "Failed to record payment.", "error", "Settlement Error");
      }
    } catch {
      showToast("Network error recording payment.", "error", "Error");
    } finally {
      setIsSubmittingOffline(false);
    }
  };

  const handleRetryAdvanceLink = async (appointmentId: string) => {
    if (!token) return;
    try {
      const res = await fetch(`${API_BASE_URL}/payments/advance-link`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          appointment_id: appointmentId,
          retry_failed: true,
        }),
      });
      if (res.ok) {
        const newPay = await res.json();
        showToast(
          `New attempt #${newPay.attempt_no} created: ${newPay.payment_url}`,
          "success",
          "Retry Link Created"
        );
        loadData();
      } else {
        const err = await res.json().catch(() => ({}));
        showToast(err?.message || "Could not create retry link.", "error", "Retry Failed");
      }
    } catch {
      showToast("Network error creating retry payment link.", "error", "Error");
    }
  };

  const handleSubmitRefund = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !refundTarget) return;
    setIsSubmittingRefund(true);
    try {
      const res = await fetch(`${API_BASE_URL}/payments/${refundTarget.id}/refund`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
          "Idempotency-Key": `rfnd-${refundTarget.id}-${Date.now()}`,
        },
        body: JSON.stringify({
          amount: parseFloat(refundAmount),
          reason: refundReason.trim() || "Salon staff initiated refund",
        }),
      });
      if (res.ok) {
        showToast("Refund processed and logged to audit ledger.", "success", "Refund Issued");
        setRefundTarget(null);
        loadData();
      } else {
        const err = await res.json().catch(() => ({}));
        showToast(err?.message || "Refund failed.", "error", "Refund Error");
      }
    } catch {
      showToast("Network error processing refund.", "error", "Error");
    } finally {
      setIsSubmittingRefund(false);
    }
  };

  const handleResolveException = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !resolveTarget || resolveNote.trim().length < 3) return;
    setIsResolving(true);
    try {
      const res = await fetch(
        `${API_BASE_URL}/payments/reconciliation/exceptions/${resolveTarget.id}/resolve`,
        {
          method: "POST",
          headers: {
            Authorization: `Bearer ${token}`,
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            resolution_note: resolveNote.trim(),
            status: "resolved",
          }),
        }
      );
      if (res.ok) {
        showToast("Reconciliation exception resolved.", "success", "Resolved");
        setResolveTarget(null);
        setResolveNote("");
        loadData();
      } else {
        const err = await res.json().catch(() => ({}));
        showToast(err?.message || "Resolution failed.", "error", "Error");
      }
    } catch {
      showToast("Network error resolving exception.", "error", "Error");
    } finally {
      setIsResolving(false);
    }
  };

  if (!canRead) {
    return (
      <EmptyState
        icon={<ShieldAlert className="w-8 h-8 text-rose-500" />}
        title="Access Restricted"
        description="You need the 'payments.read' permission to view payment transactions and reconciliation logs."
      />
    );
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-black tracking-tight text-foreground flex items-center gap-2">
            <CreditCard className="w-6 h-6 text-primary" />
            Payments, Refunds & Reconciliation
          </h1>
          <p className="text-xs text-muted-foreground mt-1">
            Verified gateway ledger, advance link tracking, refunds, and settlement audit logs
            {currentBranch ? ` — ${currentBranch.name}` : ""}.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {(canRecord || isOwner || hasPermission("appointments.write")) && (
            <Button size="sm" onClick={openOfflineModal} className="text-xs gap-1.5">
              <Plus className="w-3.5 h-3.5" /> Record Counter Payment
            </Button>
          )}
          {canRecord && (
            <Button variant="outline" size="sm" onClick={handleExpireStale} className="text-xs gap-1.5">
              <Clock className="w-3.5 h-3.5" /> Expire Overdue Links
            </Button>
          )}
          <Button
            variant="outline"
            size="sm"
            onClick={handleRunReconciliation}
            isLoading={isReconciling}
            className="text-xs gap-1.5"
          >
            <RefreshCw className="w-3.5 h-3.5" /> Run Reconciliation
          </Button>
        </div>
      </div>

      {/* Gateway Mode Notice */}
      {gatewayStatus && (
        <div
          className={`p-3.5 rounded-xl border text-xs flex flex-col sm:flex-row sm:items-center justify-between gap-2 ${
            gatewayStatus.live_credentials_configured
              ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-800 dark:text-emerald-300"
              : "bg-amber-500/10 border-amber-500/30 text-amber-800 dark:text-amber-300"
          }`}
        >
          <div className="flex items-center gap-2">
            <ShieldCheck className="w-4 h-4 shrink-0" />
            <span>
              <strong>Active Gateway:</strong>{" "}
              <code className="font-mono">{gatewayStatus.active_gateway}</code> (
              {gatewayStatus.live_credentials_configured
                ? "Razorpay credentials configured"
                : "Test/Sandbox boundary active — set RAZORPAY_KEY_ID & RAZORPAY_KEY_SECRET for live Razorpay"}
              )
            </span>
          </div>
          <Badge variant="muted" className="text-[10px] font-mono w-fit">
            {gatewayStatus.pci_mode}
          </Badge>
        </div>
      )}

      {/* Real DB Metrics */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard
          title="Net Collected (Loaded)"
          value={`₹${metrics.collected.toFixed(2)}`}
          icon={<IndianRupee className="w-4 h-4 text-emerald-600" />}
        />
        <StatCard
          title="Pending Deposit Links"
          value={metrics.pendingCount}
          icon={<Clock className="w-4 h-4 text-amber-600" />}
        />
        <StatCard
          title="Failed / Expired"
          value={metrics.failedCount}
          icon={<XCircle className="w-4 h-4 text-rose-600" />}
        />
        <StatCard
          title="Open Recon Exceptions"
          value={metrics.openExceptions}
          icon={<AlertTriangle className="w-4 h-4 text-amber-600" />}
        />
      </div>

      {/* Payments Table */}
      <Card className="border-border">
        <CardHeader className="py-3.5 px-5 border-b border-border flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <CardTitle className="text-sm font-bold">Payment Records</CardTitle>
          <div className="flex items-center gap-2">
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="text-xs rounded-md border border-border bg-card px-2.5 py-1.5 text-foreground"
            >
              <option value="all">All Statuses</option>
              <option value="pending">Pending</option>
              <option value="paid">Paid</option>
              <option value="failed">Failed</option>
              <option value="expired">Expired</option>
              <option value="partially_refunded">Partially Refunded</option>
              <option value="refunded">Refunded</option>
            </select>
            <Button variant="ghost" size="sm" onClick={loadData} className="text-xs">
              <RefreshCw className="w-3.5 h-3.5" />
            </Button>
          </div>
        </CardHeader>

        <CardContent className="p-0">
          {isLoading ? (
            <div className="p-5 space-y-3">
              <Skeleton className="h-10 w-full" />
              <Skeleton className="h-10 w-full" />
            </div>
          ) : payments.length === 0 ? (
            <EmptyState
              icon={<CreditCard className="w-8 h-8 text-muted-foreground" />}
              title="No payment records found"
              description="Verified advance deposits, offline counter settlements, and gateway attempts will appear here."
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left">
                <thead className="bg-muted/50 text-muted-foreground border-b border-border">
                  <tr>
                    <th className="py-2.5 px-4 font-semibold">Purpose / Attempt</th>
                    <th className="py-2.5 px-4 font-semibold">Amount</th>
                    <th className="py-2.5 px-4 font-semibold">Gateway & Method</th>
                    <th className="py-2.5 px-4 font-semibold">Status</th>
                    <th className="py-2.5 px-4 font-semibold">Recorded At</th>
                    <th className="py-2.5 px-4 font-semibold text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {payments.map((p) => {
                    const badge = STATUS_BADGES[p.status] || { variant: "muted", label: p.status };
                    const refundable = Math.max(
                      0,
                      parseFloat(p.amount) - parseFloat(p.refunded_amount || "0")
                    );
                    return (
                      <tr key={p.id} className="hover:bg-muted/30">
                        <td className="py-3 px-4">
                          <div className="font-semibold capitalize text-foreground">
                            {p.purpose} (Attempt #{p.attempt_no})
                          </div>
                          <div className="text-[11px] text-muted-foreground font-mono">
                            {p.gateway_payment_id || p.gateway_link_id || p.id.slice(0, 8)}
                          </div>
                        </td>
                        <td className="py-3 px-4 font-mono">
                          <div className="font-bold text-foreground">₹{p.amount}</div>
                          {parseFloat(p.refunded_amount || "0") > 0 && (
                            <div className="text-[10px] text-rose-500">
                              Refunded: ₹{p.refunded_amount}
                            </div>
                          )}
                        </td>
                        <td className="py-3 px-4">
                          <span className="font-mono text-[11px] bg-muted px-1.5 py-0.5 rounded">
                            {p.gateway}
                          </span>
                          {p.method && (
                            <span className="ml-1.5 uppercase text-[10px] text-muted-foreground">
                              {p.method}
                            </span>
                          )}
                        </td>
                        <td className="py-3 px-4">
                          <Badge variant={badge.variant}>{badge.label}</Badge>
                        </td>
                        <td className="py-3 px-4 text-muted-foreground">
                          {new Date(p.paid_at || p.created_at).toLocaleString()}
                        </td>
                        <td className="py-3 px-4 text-right space-x-2">
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => setSelectedPayment(p)}
                            className="h-7 text-[11px] gap-1"
                          >
                            <History className="w-3 h-3" /> Ledger
                          </Button>
                          {p.status === "pending" && p.gateway !== "offline" && (
                            <Button
                              variant="outline"
                              size="sm"
                              onClick={() => handleVerifyStatus(p.id)}
                              className="h-7 text-[11px] gap-1"
                            >
                              <RefreshCw className="w-3 h-3" /> Sync
                            </Button>
                          )}
                          {["failed", "expired"].includes(p.status) &&
                            p.purpose === "advance" &&
                            p.appointment_id && (
                              <Button
                                variant="outline"
                                size="sm"
                                onClick={() => handleRetryAdvanceLink(p.appointment_id!)}
                                className="h-7 text-[11px] text-amber-700 border-amber-300 hover:bg-amber-50 gap-1"
                              >
                                <Link2 className="w-3 h-3" /> Retry Link
                              </Button>
                            )}
                          {canRecord &&
                            ["paid", "partially_refunded"].includes(p.status) &&
                            refundable > 0 && (
                              <Button
                                variant="outline"
                                size="sm"
                                onClick={() => {
                                  setRefundTarget(p);
                                  setRefundAmount(refundable.toFixed(2));
                                  setRefundReason("");
                                }}
                                className="h-7 text-[11px] text-rose-600 border-rose-300 hover:bg-rose-50 gap-1"
                              >
                                <RotateCcw className="w-3 h-3" /> Refund
                              </Button>
                            )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Reconciliation Exceptions Panel */}
      <Card className="border-border">
        <CardHeader className="py-3.5 px-5 border-b border-border flex items-center justify-between">
          <CardTitle className="text-sm font-bold flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 text-amber-500" />
            Reconciliation Exceptions
          </CardTitle>
        </CardHeader>
        <CardContent className="p-0">
          {exceptions.length === 0 ? (
            <div className="p-6 text-center text-xs text-muted-foreground flex flex-col items-center gap-1.5">
              <CheckCircle2 className="w-6 h-6 text-emerald-500 opacity-70" />
              <span>No reconciliation discrepancies recorded.</span>
            </div>
          ) : (
            <div className="divide-y divide-border">
              {exceptions.map((ex) => (
                <div
                  key={ex.id}
                  className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs"
                >
                  <div className="space-y-1">
                    <div className="flex items-center gap-2">
                      <Badge variant={ex.status === "open" ? "destructive" : "success"}>
                        {ex.status.toUpperCase()}
                      </Badge>
                      <span className="font-bold text-foreground font-mono">
                        {ex.exception_type}
                      </span>
                      <span className="text-muted-foreground">({ex.gateway})</span>
                    </div>
                    <p className="text-muted-foreground">
                      Expected: ₹{ex.expected_amount || "0.00"} &bull; Observed: ₹
                      {ex.observed_amount || "0.00"} &bull; Gateway ID:{" "}
                      {ex.gateway_payment_id || "N/A"}
                    </p>
                    {ex.resolution_note && (
                      <p className="text-[11px] text-emerald-700 dark:text-emerald-400">
                        Resolution: {ex.resolution_note}
                      </p>
                    )}
                  </div>
                  {canRecord && ex.status === "open" && (
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => {
                        setResolveTarget(ex);
                        setResolveNote("");
                      }}
                      className="text-xs shrink-0"
                    >
                      Resolve Exception
                    </Button>
                  )}
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      {/* Transaction Audit Modal */}
      <Dialog
        isOpen={Boolean(selectedPayment)}
        onClose={() => setSelectedPayment(null)}
        title="Payment Transaction Audit Ledger"
        description={selectedPayment ? `Payment ID: ${selectedPayment.id}` : ""}
        className="max-w-lg"
      >
        {selectedPayment && (
          <div className="space-y-3 text-xs">
            <div className="p-3 rounded-lg bg-muted/50 space-y-1">
              <div>
                <strong>Status:</strong> {selectedPayment.status} &bull; <strong>Amount:</strong> ₹
                {selectedPayment.amount}
              </div>
              {selectedPayment.failure_reason && (
                <div className="text-rose-500">
                  <strong>Failure:</strong> {selectedPayment.failure_reason}
                </div>
              )}
            </div>

            <div className="max-h-60 overflow-y-auto divide-y divide-border border border-border rounded-lg">
              {selectedPayment.transactions.length === 0 ? (
                <div className="p-4 text-center text-muted-foreground">No events recorded.</div>
              ) : (
                selectedPayment.transactions.map((tx) => (
                  <div key={tx.id} className="p-2.5 flex items-center justify-between">
                    <div>
                      <div className="font-mono font-semibold text-foreground">{tx.event_type}</div>
                      <div className="text-[11px] text-muted-foreground">
                        {tx.status_before || "-"} → {tx.status_after || "-"}
                      </div>
                    </div>
                    <div className="text-right">
                      <div className="font-mono font-bold">₹{tx.amount}</div>
                      <div className="text-[10px] text-muted-foreground">
                        {new Date(tx.created_at).toLocaleString()}
                      </div>
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        )}
      </Dialog>

      {/* Refund Modal */}
      <Dialog
        isOpen={Boolean(refundTarget)}
        onClose={() => setRefundTarget(null)}
        title="Initiate Payment Refund"
        description="Refunds cannot exceed the remaining net captured amount and are logged immutably."
        className="max-w-md"
      >
        <form onSubmit={handleSubmitRefund} className="space-y-3 text-xs">
          <div>
            <label className="block font-semibold mb-1">Refund Amount (INR)</label>
            <Input
              type="number"
              step="0.01"
              min="0.01"
              value={refundAmount}
              onChange={(e) => setRefundAmount(e.target.value)}
              required
            />
          </div>
          <div>
            <label className="block font-semibold mb-1">Reason / Audit Note</label>
            <Input
              placeholder="e.g., Customer rescheduled / cancelled within window"
              value={refundReason}
              onChange={(e) => setRefundReason(e.target.value)}
              required
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="outline" size="sm" onClick={() => setRefundTarget(null)}>
              Cancel
            </Button>
            <Button type="submit" size="sm" isLoading={isSubmittingRefund}>
              Confirm Refund
            </Button>
          </div>
        </form>
      </Dialog>

      {/* Resolve Exception Modal */}
      <Dialog
        isOpen={Boolean(resolveTarget)}
        onClose={() => setResolveTarget(null)}
        title="Resolve Reconciliation Exception"
        description={resolveTarget ? `Type: ${resolveTarget.exception_type}` : ""}
        className="max-w-md"
      >
        <form onSubmit={handleResolveException} className="space-y-3 text-xs">
          <div>
            <label className="block font-semibold mb-1">Resolution Note (Required)</label>
            <Input
              placeholder="Describe how discrepancy was verified or refunded"
              value={resolveNote}
              onChange={(e) => setResolveNote(e.target.value)}
              required
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setResolveTarget(null)}
            >
              Cancel
            </Button>
            <Button type="submit" size="sm" isLoading={isResolving}>
              Mark Resolved
            </Button>
          </div>
        </form>
      </Dialog>

      {/* Record Counter / Offline Payment Modal */}
      <Dialog
        isOpen={offlineModalOpen}
        onClose={() => setOfflineModalOpen(false)}
        title="Record Counter / POS Payment"
        description="Record an in-person Cash, UPI, Card, or POS settlement against an appointment with an open balance."
        className="max-w-md"
      >
        <form onSubmit={handleSubmitOfflinePayment} className="space-y-3 text-xs">
          <div>
            <label className="block font-semibold mb-1">Appointment with Open Balance *</label>
            {unpaidAppointments.length === 0 ? (
              <div className="p-3 rounded-lg bg-muted text-muted-foreground">
                No active appointments with pending balances found for this branch.
              </div>
            ) : (
              <select
                value={offlineForm.appointmentId}
                onChange={(e) => {
                  const chosen = unpaidAppointments.find((a) => a.id === e.target.value);
                  setOfflineForm({
                    ...offlineForm,
                    appointmentId: e.target.value,
                    amount: chosen ? String(chosen.balance_due) : offlineForm.amount,
                  });
                }}
                required
                className="w-full rounded-md border border-border bg-card px-2.5 py-2 text-foreground"
              >
                {unpaidAppointments.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.customer_name || "Client"} — {a.primary_service_name || "Visit"} (Due: ₹
                    {a.balance_due})
                  </option>
                ))}
              </select>
            )}
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-semibold mb-1">Amount (INR) *</label>
              <Input
                type="number"
                step="0.01"
                min="0.01"
                value={offlineForm.amount}
                onChange={(e) => setOfflineForm({ ...offlineForm, amount: e.target.value })}
                required
              />
            </div>
            <div>
              <label className="block font-semibold mb-1">Method *</label>
              <select
                value={offlineForm.method}
                onChange={(e: any) => setOfflineForm({ ...offlineForm, method: e.target.value })}
                className="w-full rounded-md border border-border bg-card px-2.5 py-2 text-foreground"
              >
                <option value="upi">UPI</option>
                <option value="cash">Cash</option>
                <option value="card">Card</option>
                <option value="pos">POS</option>
              </select>
            </div>
          </div>
          <div>
            <label className="block font-semibold mb-1">Notes / Receipt Reference</label>
            <Input
              placeholder="e.g., Counter POS batch #44"
              value={offlineForm.notes}
              onChange={(e) => setOfflineForm({ ...offlineForm, notes: e.target.value })}
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setOfflineModalOpen(false)}
            >
              Cancel
            </Button>
            <Button
              type="submit"
              size="sm"
              isLoading={isSubmittingOffline}
              disabled={!offlineForm.appointmentId}
            >
              Confirm Settlement
            </Button>
          </div>
        </form>
      </Dialog>
    </div>
  );
}
