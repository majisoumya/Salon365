"use client";

import React, { useCallback, useEffect, useState } from "react";
import { ConfirmModal } from "@/components/confirm-modal";
import {
  PortalBadge,
  PortalButton,
  PortalCard,
  PortalInput,
  usePortalAuth,
} from "@salon360/portal-shared";
import { CreditCard, Lock, RefreshCw } from "lucide-react";

interface PaymentRow {
  id: string;
  appointment_id: string;
  amount: string | number;
  method?: string;
  gateway?: string;
  status: string;
  paid_at?: string;
}

interface AppointmentLite {
  id: string;
  customer_name?: string;
  booking_reference?: string;
  balance_due?: string | number;
}

export default function ReceptionistPaymentsPage() {
  const { activeBranch, hasPermission, apiFetch } = usePortalAuth();
  const branchId = activeBranch?.id;
  const canRead = hasPermission("payments.read", branchId);
  const canRecord = hasPermission("payments.record", branchId);

  const [payments, setPayments] = useState<PaymentRow[]>([]);
  const [appointments, setAppointments] = useState<AppointmentLite[]>([]);
  const [apptId, setApptId] = useState("");
  const [amount, setAmount] = useState("");
  const [method, setMethod] = useState<"cash" | "upi" | "card">("cash");
  const [notes, setNotes] = useState("");
  const [confirmPay, setConfirmPay] = useState(false);

  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [msg, setMsg] = useState<{ type: "success" | "error"; text: string } | null>(null);

  const loadData = useCallback(async () => {
    if (!branchId || (!canRead && !canRecord)) {
      setIsLoading(false);
      return;
    }
    setIsLoading(true);
    try {
      const [payRes, apptRes] = await Promise.all([
        canRead ? apiFetch(`/payments?branch_id=${branchId}&limit=30`) : Promise.resolve(null),
        canRecord ? apiFetch(`/appointments?branch_id=${branchId}&limit=30`) : Promise.resolve(null),
      ]);
      if (payRes && payRes.ok) {
        const pData = await payRes.json();
        setPayments(Array.isArray(pData) ? pData : pData?.items || []);
      }
      if (apptRes && apptRes.ok) {
        const aData = await apptRes.json();
        const list = Array.isArray(aData) ? aData : aData?.items || [];
        setAppointments(list);
        if (list.length > 0 && !apptId) setApptId(list[0].id);
      }
    } finally {
      setIsLoading(false);
    }
  }, [branchId, canRead, canRecord, apiFetch, apptId]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  if (!canRead && !canRecord) {
    return (
      <PortalCard className="p-8 text-center space-y-2 border-amber-200 bg-amber-50/40">
        <Lock className="w-8 h-8 text-amber-600 mx-auto" />
        <h1 className="text-base font-bold text-slate-900">Access Denied</h1>
        <p className="text-xs text-slate-600">
          Missing <code>payments.read</code> or <code>payments.record</code> permission.
        </p>
      </PortalCard>
    );
  }

  const executeRecordPayment = async () => {
    if (!apptId || !amount) return;
    setIsSaving(true);
    setMsg(null);
    try {
      const res = await apiFetch("/payments/record-offline", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          appointment_id: apptId,
          amount: Number(amount),
          method,
          notes: notes.trim() || "Front-desk counter settlement",
        }),
      });
      if (res.ok) {
        setAmount("");
        setNotes("");
        await loadData();
        setMsg({ type: "success", text: "Counter payment recorded and appointment balance updated." });
      } else {
        const err = await res.json().catch(() => ({}));
        setMsg({ type: "error", text: err?.error?.message || err?.detail || "Payment recording failed." });
      }
    } finally {
      setIsSaving(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-4 border-b border-slate-200">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-xl font-bold text-slate-900">Counter Payments</h1>
            <PortalBadge variant="primary">{activeBranch?.name}</PortalBadge>
          </div>
          <p className="text-xs text-slate-500 mt-0.5">
            View branch payment status and record authorized in-person settlements.
          </p>
        </div>
        <PortalButton variant="outline" onClick={loadData} disabled={isLoading}>
          <RefreshCw className="w-3.5 h-3.5 mr-1.5" />
          Refresh
        </PortalButton>
      </div>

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

      {canRecord && (
        <PortalCard className="p-5 space-y-3">
          <h2 className="text-sm font-bold text-slate-900 flex items-center gap-2">
            <CreditCard className="w-4 h-4 text-rose-600" />
            Record Offline Counter Payment
          </h2>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              setConfirmPay(true);
            }}
            className="grid grid-cols-1 sm:grid-cols-4 gap-3 items-end"
          >
            <div className="space-y-1">
              <label className="text-xs font-semibold text-slate-700">Appointment</label>
              <select
                value={apptId}
                onChange={(e) => setApptId(e.target.value)}
                className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs"
              >
                {appointments.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.customer_name || "Guest"} ({a.booking_reference || a.id.slice(0, 8)})
                  </option>
                ))}
              </select>
            </div>
            <div className="space-y-1">
              <label className="text-xs font-semibold text-slate-700">Amount (₹)</label>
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
              <label className="text-xs font-semibold text-slate-700">Method</label>
              <select
                value={method}
                onChange={(e) => setMethod(e.target.value as any)}
                className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs"
              >
                <option value="cash">Cash</option>
                <option value="upi">UPI</option>
                <option value="card">Card POS</option>
              </select>
            </div>
            <PortalButton type="submit" disabled={isSaving || !apptId}>
              Record Payment
            </PortalButton>
          </form>
        </PortalCard>
      )}

      {canRead && (
        <PortalCard className="p-5 space-y-2.5">
          <h2 className="text-sm font-bold text-slate-900">Recent Branch Payments</h2>
          {isLoading ? (
            <p className="text-xs text-slate-500 py-6 text-center">Loading payments...</p>
          ) : payments.length === 0 ? (
            <p className="text-xs text-slate-500 py-6 text-center">No payments recorded yet.</p>
          ) : (
            payments.map((p) => (
              <div
                key={p.id}
                className="flex items-center justify-between p-3 rounded-xl border border-slate-200 bg-slate-50/50 text-xs"
              >
                <div>
                  <p className="font-bold text-slate-900">₹{p.amount}</p>
                  <p className="text-[11px] text-slate-500 uppercase">
                    {p.method || p.gateway || "counter"}
                  </p>
                </div>
                <PortalBadge variant={p.status === "paid" || p.status === "captured" ? "success" : "primary"}>
                  {p.status}
                </PortalBadge>
              </div>
            ))
          )}
        </PortalCard>
      )}

      <ConfirmModal
        isOpen={confirmPay}
        title="Confirm Counter Payment?"
        description={`Record ₹${amount} via ${method.toUpperCase()} for the selected appointment?`}
        confirmText="Record Payment"
        isLoading={isSaving}
        onClose={() => setConfirmPay(false)}
        onConfirm={async () => {
          setConfirmPay(false);
          await executeRecordPayment();
        }}
      />
    </div>
  );
}
