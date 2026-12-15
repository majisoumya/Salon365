"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import {
  PortalBadge,
  PortalButton,
  PortalCard,
  PortalInput,
  PortalPageHeader,
  PortalSkeletonCard,
  usePortalAuth,
} from "@salon360/portal-shared";
import {
  AlertTriangle,
  ArrowLeft,
  Calendar,
  CheckCircle2,
  Clock,
  CreditCard,
  FileText,
  History,
  Lock,
  Play,
  RefreshCw,
  Scissors,
  User,
  UserCheck,
} from "lucide-react";
import {
  broadcastAppointmentSync,
  fmtDate,
  fmtDateTime,
  fmtInr,
  fmtTime,
  paymentSummaryBadge,
  sourceLabel,
  statusBadgeVariant,
  statusLabel,
  StylistAppointment,
  StylistAppointmentDetail,
  totalDurationMin,
} from "@/lib/stylist-types";

export default function StylistAppointmentDetailPage() {
  const params = useParams();
  const appointmentId = String(params?.id || "");
  const { activeBranch, hasPermission, apiFetch } = usePortalAuth();
  const branchId = activeBranch?.id;

  const canRead = hasPermission("appointments.read", branchId);
  const canUpdateStatus = hasPermission("appointments.status", branchId);
  const canRecordPayment = hasPermission("payments.record", branchId);
  const canReadCustomers = hasPermission("customers.read", branchId);
  const canWriteCustomerNotes = hasPermission("customers.write", branchId);

  const [detail, setDetail] = useState<StylistAppointmentDetail | null>(null);
  const [customerHistory, setCustomerHistory] = useState<StylistAppointment[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isUpdating, setIsUpdating] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [accessDeniedMsg, setAccessDeniedMsg] = useState<string | null>(null);

  const [noteText, setNoteText] = useState("");
  const [confirmNextStatus, setConfirmNextStatus] = useState<"checked_in" | "in_service" | "completed" | null>(null);

  // Payment Collection Modal State (only active when canRecordPayment is true)
  const [showPaymentModal, setShowPaymentModal] = useState(false);
  const [payMethod, setPayMethod] = useState<"cash" | "upi" | "card">("upi");
  const [payAmount, setPayAmount] = useState("");
  const [payNotes, setPayNotes] = useState("");
  const [isCollecting, setIsCollecting] = useState(false);
  const [paymentReceipt, setPaymentReceipt] = useState<{ id: string; amount: string; method: string } | null>(null);

  const loadDetail = useCallback(async () => {
    if (!appointmentId || !canRead) {
      setIsLoading(false);
      return;
    }
    setIsLoading(true);
    setErrorMsg(null);
    setAccessDeniedMsg(null);
    try {
      const res = await apiFetch(`/appointments/${appointmentId}`);
      if (res.status === 403) {
        const err = await res.json().catch(() => ({}));
        setAccessDeniedMsg(
          err?.error?.message || err?.detail || "You can only view appointments assigned to you."
        );
        setDetail(null);
        return;
      }
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err?.error?.message || err?.detail || `Failed to load appointment (${res.status})`);
      }
      const data: StylistAppointmentDetail = await res.json();
      setDetail(data);
      setPayAmount(String(Number(data.balance_due || 0).toFixed(2)));

      if (canReadCustomers && data.customer_id) {
        const histRes = await apiFetch(`/appointments?customer_id=${data.customer_id}&limit=10`);
        if (histRes.ok) {
          const histRaw = await histRes.json();
          const list: StylistAppointment[] = Array.isArray(histRaw) ? histRaw : histRaw?.items || [];
          setCustomerHistory(list.filter((x) => x.id !== data.id));
        }
      }
    } catch (err: any) {
      setErrorMsg(err?.message || "Unable to load appointment details.");
    } finally {
      setIsLoading(false);
    }
  }, [appointmentId, canRead, canReadCustomers, apiFetch]);

  useEffect(() => {
    loadDetail();
  }, [loadDetail]);

  const handleStatusUpdate = async () => {
    if (!detail || !confirmNextStatus || !canUpdateStatus) return;
    setIsUpdating(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const res = await apiFetch(`/appointments/${detail.id}/status`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status: confirmNextStatus }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err?.error?.message || err?.detail || "Status update failed.");
      }
      const updated: StylistAppointmentDetail = await res.json();
      setDetail(updated);
      setStatusMsg(`Appointment status updated to ${statusLabel(updated.status)}.`);
      setConfirmNextStatus(null);
      broadcastAppointmentSync(updated.id);
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to update appointment status.");
    } finally {
      setIsUpdating(false);
    }
  };

  const handleCollectPayment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!detail || !canRecordPayment || isCollecting) return;

    const amt = Number(payAmount);
    const due = Number(detail.balance_due || 0);
    if (!Number.isFinite(amt) || amt <= 0) {
      setErrorMsg("Enter a valid payment amount greater than ₹0.");
      return;
    }
    if (amt > due + 0.01) {
      setErrorMsg(`Collected amount cannot exceed remaining balance (${fmtInr(due)}).`);
      return;
    }

    setIsCollecting(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const res = await apiFetch("/payments/record-offline", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          appointment_id: detail.id,
          amount: Number(amt.toFixed(2)),
          method: payMethod,
          notes: payNotes.trim() || `Collected in stylist portal (${payMethod.toUpperCase()})`,
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err?.error?.message || err?.detail || "Payment recording failed.");
      }
      const payment = await res.json();
      setPaymentReceipt({
        id: payment.id,
        amount: String(payment.amount ?? amt),
        method: payment.method ?? payMethod,
      });
      setShowPaymentModal(false);
      setPayNotes("");
      setStatusMsg(`Payment of ${fmtInr(amt)} recorded via ${payMethod.toUpperCase()}.`);
      broadcastAppointmentSync(detail.id);
      await loadDetail();
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to record payment.");
    } finally {
      setIsCollecting(false);
    }
  };

  const handleAddNote = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!canWriteCustomerNotes || !detail?.customer_id || !detail.branch_id || !noteText.trim()) return;
    setIsUpdating(true);
    setErrorMsg(null);
    try {
      const res = await apiFetch(`/customers/${detail.customer_id}/notes`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          branch_id: detail.branch_id,
          note: noteText.trim(),
          visibility: "branch",
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err?.error?.message || err?.detail || "Failed to save note.");
      }
      setNoteText("");
      setStatusMsg("Consultation note saved to customer record.");
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to save consultation note.");
    } finally {
      setIsUpdating(false);
    }
  };

  if (!canRead) {
    return (
      <PortalCard className="p-8 text-center space-y-2 border-amber-200 bg-amber-50/40">
        <Lock className="w-8 h-8 text-amber-600 mx-auto" />
        <h1 className="text-base font-bold text-foreground">Access Denied</h1>
        <p className="text-xs text-muted-foreground">Missing <code>appointments.read</code> permission.</p>
      </PortalCard>
    );
  }

  if (isLoading) {
    return (
      <div className="space-y-4">
        <PortalSkeletonCard />
        <PortalSkeletonCard />
      </div>
    );
  }

  if (accessDeniedMsg) {
    return (
      <PortalCard className="p-8 text-center space-y-3 border-amber-200 bg-amber-50/40">
        <Lock className="w-8 h-8 text-amber-600 mx-auto" />
        <h1 className="text-base font-bold text-foreground">Unauthorized Appointment Access</h1>
        <p className="text-xs text-muted-foreground">{accessDeniedMsg}</p>
        <Link href="/dashboard">
          <PortalButton variant="outline">
            <ArrowLeft className="w-3.5 h-3.5" />
            Back to Dashboard
          </PortalButton>
        </Link>
      </PortalCard>
    );
  }

  if (!detail) {
    return (
      <PortalCard className="p-8 text-center space-y-3">
        <AlertTriangle className="w-8 h-8 text-rose-500 mx-auto" />
        <p className="text-sm font-semibold text-foreground">{errorMsg || "Appointment not found."}</p>
        <Link href="/dashboard">
          <PortalButton variant="outline">Back to Dashboard</PortalButton>
        </Link>
      </PortalCard>
    );
  }

  const payBadge = paymentSummaryBadge(detail);
  const balanceDue = Number(detail.balance_due || 0);
  const totalDueNum = Number(detail.grand_total || 0);
  const paidNum = Number(detail.advance_paid || 0);

  return (
    <div className="space-y-6">
      <PortalPageHeader
        title={`Appointment #${detail.id.slice(0, 8)}`}
        description={`${detail.branch_name || activeBranch?.name || "Salon Branch"} · Booked ${fmtDateTime(detail.created_at)}`}
        badge={
          <div className="flex items-center gap-1.5">
            <PortalBadge variant={statusBadgeVariant(detail.status)}>
              {statusLabel(detail.status)}
            </PortalBadge>
            <PortalBadge variant={payBadge.variant}>{payBadge.label}</PortalBadge>
            <PortalBadge variant="neutral">{sourceLabel(detail.source)}</PortalBadge>
          </div>
        }
        actions={
          <div className="flex items-center gap-2">
            <Link href="/appointments">
              <PortalButton variant="outline">
                <ArrowLeft className="w-3.5 h-3.5" />
                Back
              </PortalButton>
            </Link>
            <PortalButton variant="outline" onClick={loadDetail}>
              <RefreshCw className="w-3.5 h-3.5" />
              Refresh
            </PortalButton>
          </div>
        }
      />

      {statusMsg && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 dark:border-emerald-900/60 dark:bg-emerald-950/30 px-4 py-3 text-xs font-medium text-emerald-800 dark:text-emerald-200">
          {statusMsg}
        </div>
      )}

      {errorMsg && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 dark:border-rose-900/60 dark:bg-rose-950/30 px-4 py-3 text-xs font-medium text-rose-700 dark:text-rose-300">
          {errorMsg}
        </div>
      )}

      {/* Completion Confirmation Card */}
      {detail.status === "completed" && (
        <PortalCard className="p-4 border-emerald-200 bg-emerald-50/60 dark:border-emerald-900/60 dark:bg-emerald-950/20 space-y-1.5">
          <div className="flex items-center gap-2 text-sm font-bold text-emerald-900 dark:text-emerald-200">
            <CheckCircle2 className="w-4 h-4 text-emerald-600" />
            Appointment Completed
          </div>
          <p className="text-xs text-emerald-800 dark:text-emerald-300">
            Completed at {fmtDateTime(detail.completed_at || detail.updated_at)} · Service Total:{" "}
            {fmtInr(detail.grand_total)} · Paid: {fmtInr(detail.advance_paid)} · Balance:{" "}
            {fmtInr(detail.balance_due)}
            {paymentReceipt ? ` · Tx Ref: ${paymentReceipt.id.slice(0, 8)}` : ""}
          </p>
        </PortalCard>
      )}

      {/* Lifecycle Action Bar */}
      {canUpdateStatus && ["confirmed", "checked_in", "in_service"].includes(detail.status) && (
        <PortalCard className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="text-xs">
            <p className="font-bold text-foreground">Next Service Step</p>
            <p className="text-muted-foreground">
              {detail.status === "confirmed" && "Check in the guest when they arrive at the salon."}
              {detail.status === "checked_in" && "Start the service when the guest is seated at your chair."}
              {detail.status === "in_service" && "Complete the appointment once the service is finished."}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {detail.status === "confirmed" && (
              <PortalButton
                variant="primary"
                disabled={isUpdating}
                onClick={() => setConfirmNextStatus("checked_in")}
              >
                <UserCheck className="w-3.5 h-3.5" />
                Check In
              </PortalButton>
            )}
            {detail.status === "checked_in" && (
              <PortalButton
                variant="primary"
                disabled={isUpdating}
                onClick={() => setConfirmNextStatus("in_service")}
              >
                <Play className="w-3.5 h-3.5" />
                Start Service
              </PortalButton>
            )}
            {detail.status === "in_service" && (
              <PortalButton
                variant="primary"
                disabled={isUpdating}
                onClick={() => setConfirmNextStatus("completed")}
              >
                <CheckCircle2 className="w-3.5 h-3.5" />
                Complete Appointment
              </PortalButton>
            )}
            {canRecordPayment && balanceDue > 0.009 && (
              <PortalButton
                variant="outline"
                onClick={() => {
                  setPayAmount(String(balanceDue.toFixed(2)));
                  setShowPaymentModal(true);
                }}
              >
                <CreditCard className="w-3.5 h-3.5" />
                Collect Payment ({fmtInr(balanceDue)})
              </PortalButton>
            )}
          </div>
        </PortalCard>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Left Column: Customer & Appointment Info */}
        <div className="lg:col-span-2 space-y-6">
          <PortalCard className="p-5 space-y-4">
            <h2 className="text-sm font-bold text-foreground flex items-center gap-2">
              <User className="w-4 h-4 text-primary" />
              Customer Information
            </h2>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
              <div>
                <p className="text-muted-foreground">Customer Name</p>
                <p className="font-semibold text-foreground">{detail.customer_name || "Guest"}</p>
              </div>
              <div>
                <p className="text-muted-foreground">Contact Number</p>
                <p className="font-semibold text-foreground font-mono">
                  {canReadCustomers
                    ? detail.customer_phone || "Not on file"
                    : detail.customer_phone || "Protected (requires customers.read)"}
                </p>
              </div>
              {detail.notes && (
                <div className="sm:col-span-2">
                  <p className="text-muted-foreground">Booking Notes</p>
                  <p className="text-foreground bg-muted/40 rounded-lg p-2.5 mt-1">{detail.notes}</p>
                </div>
              )}
            </div>

            {canWriteCustomerNotes && detail.customer_id && (
              <form onSubmit={handleAddNote} className="pt-3 border-t border-border flex gap-2">
                <PortalInput
                  value={noteText}
                  onChange={(e) => setNoteText(e.target.value)}
                  placeholder="Add consultation or formula note..."
                  className="text-xs flex-1"
                />
                <PortalButton type="submit" variant="outline" disabled={isUpdating || !noteText.trim()}>
                  <FileText className="w-3.5 h-3.5" />
                  Save Note
                </PortalButton>
              </form>
            )}
          </PortalCard>

          <PortalCard className="p-5 space-y-4">
            <h2 className="text-sm font-bold text-foreground flex items-center gap-2">
              <Scissors className="w-4 h-4 text-primary" />
              Appointment & Services
            </h2>
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-xs">
              <div>
                <p className="text-muted-foreground">Date</p>
                <p className="font-semibold text-foreground">{fmtDate(detail.start_at)}</p>
              </div>
              <div>
                <p className="text-muted-foreground">Time Window</p>
                <p className="font-semibold text-foreground">
                  {fmtTime(detail.start_at)} – {fmtTime(detail.end_at)}
                </p>
              </div>
              <div>
                <p className="text-muted-foreground">Total Duration</p>
                <p className="font-semibold text-foreground">{totalDurationMin(detail)} mins</p>
              </div>
              <div>
                <p className="text-muted-foreground">Branch</p>
                <p className="font-semibold text-foreground">{detail.branch_name || activeBranch?.name || "—"}</p>
              </div>
              <div>
                <p className="text-muted-foreground">Booking Source</p>
                <p className="font-semibold text-foreground">{sourceLabel(detail.source)}</p>
              </div>
              <div>
                <p className="text-muted-foreground">Appointment ID</p>
                <p className="font-mono text-[11px] text-foreground">{detail.id}</p>
              </div>
            </div>

            <div className="space-y-2 pt-2 border-t border-border">
              {detail.services.map((svc) => (
                <div
                  key={svc.id}
                  className="rounded-xl border border-border bg-muted/20 p-3 flex items-center justify-between gap-3 text-xs"
                >
                  <div>
                    <p className="font-semibold text-foreground">{svc.service_name || "Salon Service"}</p>
                    <p className="text-[11px] text-muted-foreground">
                      Stylist: {svc.staff_name || "Assigned Stylist"} · {svc.duration_min} mins ·{" "}
                      {fmtTime(svc.starts_at)} – {fmtTime(svc.ends_at)}
                    </p>
                  </div>
                  <span className="font-bold text-foreground">{fmtInr(svc.price)}</span>
                </div>
              ))}
            </div>
          </PortalCard>

          {/* Status Timeline */}
          <PortalCard className="p-5 space-y-3">
            <h2 className="text-sm font-bold text-foreground flex items-center gap-2">
              <History className="w-4 h-4 text-primary" />
              Status History
            </h2>
            {detail.status_history.length === 0 ? (
              <p className="text-xs text-muted-foreground">No status transitions recorded.</p>
            ) : (
              <div className="space-y-2">
                {detail.status_history.map((h) => (
                  <div
                    key={h.id}
                    className="rounded-xl border border-border px-3 py-2 text-xs flex items-center justify-between gap-2"
                  >
                    <div>
                      <span className="font-semibold text-foreground">{statusLabel(h.to_status)}</span>
                      {h.reason && <span className="text-muted-foreground"> · {h.reason}</span>}
                    </div>
                    <span className="text-[11px] text-muted-foreground shrink-0">
                      {fmtDateTime(h.created_at)}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </PortalCard>

          {canReadCustomers && customerHistory.length > 0 && (
            <PortalCard className="p-5 space-y-3">
              <h2 className="text-sm font-bold text-foreground flex items-center gap-2">
                <Calendar className="w-4 h-4 text-primary" />
                Customer Recent Visits
              </h2>
              <div className="space-y-2">
                {customerHistory.map((h) => (
                  <div
                    key={h.id}
                    className="rounded-xl border border-border px-3 py-2 text-xs flex items-center justify-between gap-2"
                  >
                    <div>
                      <span className="font-semibold text-foreground">
                        {h.primary_service_name || "Salon Service"}
                      </span>
                      <span className="text-muted-foreground"> · {fmtDate(h.start_at)}</span>
                    </div>
                    <PortalBadge variant={statusBadgeVariant(h.status)}>
                      {statusLabel(h.status)}
                    </PortalBadge>
                  </div>
                ))}
              </div>
            </PortalCard>
          )}
        </div>

        {/* Right Column: Payment Summary */}
        <div className="space-y-6">
          <PortalCard className="p-5 space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-bold text-foreground flex items-center gap-2">
                <CreditCard className="w-4 h-4 text-primary" />
                Payment Summary
              </h2>
              <PortalBadge variant={payBadge.variant}>{payBadge.label}</PortalBadge>
            </div>

            <div className="space-y-2 text-xs">
              <div className="flex justify-between">
                <span className="text-muted-foreground">Subtotal</span>
                <span className="font-medium text-foreground">{fmtInr(detail.subtotal)}</span>
              </div>
              {Number(detail.discount_total || 0) > 0 && (
                <div className="flex justify-between text-emerald-600">
                  <span>Discount</span>
                  <span>-{fmtInr(detail.discount_total)}</span>
                </div>
              )}
              {Number(detail.tax_total || 0) > 0 && (
                <div className="flex justify-between">
                  <span className="text-muted-foreground">Tax</span>
                  <span className="font-medium text-foreground">{fmtInr(detail.tax_total)}</span>
                </div>
              )}
              {Number(detail.wallet_applied || 0) > 0 && (
                <div className="flex justify-between text-emerald-600">
                  <span>Wallet Applied</span>
                  <span>-{fmtInr(detail.wallet_applied)}</span>
                </div>
              )}
              <div className="flex justify-between pt-2 border-t border-border font-bold text-sm text-foreground">
                <span>Grand Total</span>
                <span>{fmtInr(totalDueNum)}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-muted-foreground">Amount Paid / Deposit</span>
                <span className="font-semibold text-emerald-600">{fmtInr(paidNum)}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-muted-foreground">Remaining Balance</span>
                <span className="font-bold text-foreground">{fmtInr(balanceDue)}</span>
              </div>
            </div>

            {paymentReceipt && (
              <div className="rounded-xl border border-emerald-200 bg-emerald-50 dark:border-emerald-900 dark:bg-emerald-950/30 p-3 text-xs text-emerald-800 dark:text-emerald-200">
                Recorded {fmtInr(paymentReceipt.amount)} ({paymentReceipt.method.toUpperCase()}) · Tx:{" "}
                <span className="font-mono">{paymentReceipt.id.slice(0, 8)}</span>
              </div>
            )}

            {detail.status !== "cancelled" && balanceDue > 0.009 && (
              canRecordPayment ? (
                <PortalButton
                  variant="primary"
                  className="w-full"
                  onClick={() => {
                    setPayAmount(String(balanceDue.toFixed(2)));
                    setShowPaymentModal(true);
                  }}
                >
                  <CreditCard className="w-3.5 h-3.5" />
                  Collect Payment ({fmtInr(balanceDue)})
                </PortalButton>
              ) : (
                <div className="rounded-xl border border-border bg-muted/40 p-3 text-[11px] text-muted-foreground flex items-start gap-2">
                  <Lock className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                  <span>
                    Read-only payment view. Direct the guest to Reception or an authorized manager to settle{" "}
                    <strong className="text-foreground">{fmtInr(balanceDue)}</strong>.
                  </span>
                </div>
              )
            )}
          </PortalCard>
        </div>
      </div>

      {/* Status Confirmation Modal */}
      {confirmNextStatus && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
          onClick={() => !isUpdating && setConfirmNextStatus(null)}
        >
          <div className="w-full max-w-md" onClick={(e) => e.stopPropagation()}>
            <PortalCard className="p-5 space-y-4 shadow-2xl">
            <h3 className="text-base font-bold text-foreground">
              Confirm {statusLabel(confirmNextStatus)}
            </h3>
            <p className="text-xs text-muted-foreground">
              Update <strong className="text-foreground">{detail.customer_name || "Guest"}</strong> (
              {detail.primary_service_name || "Service"}) from{" "}
              <strong className="text-foreground">{statusLabel(detail.status)}</strong> to{" "}
              <strong className="text-foreground">{statusLabel(confirmNextStatus)}</strong>?
            </p>
            {confirmNextStatus === "completed" && balanceDue > 0.009 && (
              <div className="rounded-xl border border-amber-200 bg-amber-50 dark:border-amber-900 dark:bg-amber-950/30 p-3 text-xs text-amber-800 dark:text-amber-200">
                Remaining balance is {fmtInr(balanceDue)}. Completing the appointment will keep the balance pending for settlement.
              </div>
            )}
            <div className="flex items-center justify-end gap-2">
              <PortalButton
                variant="outline"
                disabled={isUpdating}
                onClick={() => setConfirmNextStatus(null)}
              >
                Cancel
              </PortalButton>
              <PortalButton variant="primary" disabled={isUpdating} onClick={handleStatusUpdate}>
                {isUpdating ? "Saving..." : "Confirm"}
              </PortalButton>
            </div>
            </PortalCard>
          </div>
        </div>
      )}

      {/* Collect Payment Modal */}
      {showPaymentModal && canRecordPayment && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
          onClick={() => !isCollecting && setShowPaymentModal(false)}
        >
          <div className="w-full max-w-md" onClick={(e) => e.stopPropagation()}>
            <PortalCard className="p-5 space-y-4 shadow-2xl">
            <h3 className="text-base font-bold text-foreground">Collect Appointment Payment</h3>
            <form onSubmit={handleCollectPayment} className="space-y-3 text-xs">
              <div>
                <label className="block font-semibold text-foreground mb-1">Payment Method</label>
                <div className="grid grid-cols-3 gap-2">
                  {(["upi", "cash", "card"] as const).map((m) => (
                    <button
                      key={m}
                      type="button"
                      onClick={() => setPayMethod(m)}
                      className={`py-2 rounded-xl border font-semibold uppercase cursor-pointer ${
                        payMethod === m
                          ? "bg-primary text-primary-foreground border-primary"
                          : "bg-card text-muted-foreground border-border"
                      }`}
                    >
                      {m}
                    </button>
                  ))}
                </div>
              </div>
              <div>
                <label className="block font-semibold text-foreground mb-1">
                  Amount Due (Max {fmtInr(balanceDue)})
                </label>
                <PortalInput
                  type="number"
                  step="0.01"
                  min="0.01"
                  max={String(balanceDue)}
                  value={payAmount}
                  onChange={(e) => setPayAmount(e.target.value)}
                  required
                />
              </div>
              <div>
                <label className="block font-semibold text-foreground mb-1">Reference / Notes</label>
                <PortalInput
                  value={payNotes}
                  onChange={(e) => setPayNotes(e.target.value)}
                  placeholder="Optional UPI ref or receipt note"
                />
              </div>
              <div className="flex items-center justify-end gap-2 pt-2">
                <PortalButton
                  type="button"
                  variant="outline"
                  disabled={isCollecting}
                  onClick={() => setShowPaymentModal(false)}
                >
                  Cancel
                </PortalButton>
                <PortalButton type="submit" variant="primary" disabled={isCollecting}>
                  {isCollecting ? "Recording..." : "Confirm Payment"}
                </PortalButton>
              </div>
            </form>
            </PortalCard>
          </div>
        </div>
      )}
    </div>
  );
}
