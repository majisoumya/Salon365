"use client";

import React, { useCallback, useEffect, useState } from "react";
import { ConfirmModal } from "@/components/confirm-modal";
import { WalkInBookingWizard } from "@/components/walk-in-booking-wizard";
import {
  PortalBadge,
  PortalButton,
  PortalCard,
  PortalInput,
  PortalPageHeader,
  usePortalAuth,
} from "@salon360/portal-shared";
import {
  Calendar,
  CalendarClock,
  CheckCircle2,
  Lock,
  Plus,
  RefreshCw,
  Search,
  XCircle,
} from "lucide-react";

interface AppointmentRow {
  id: string;
  booking_reference?: string;
  customer_name?: string;
  customer_phone?: string;
  primary_service_name?: string;
  service_name?: string;
  primary_staff_name?: string;
  staff_name?: string;
  start_at?: string;
  end_at?: string;
  scheduled_start_at?: string;
  source?: string;
  status: string;
  grand_total?: string | number;
  balance_due?: string | number;
}

interface StaffItem {
  id: string;
  display_name: string;
}

function fmtInr(v: string | number | null | undefined): string {
  const n = Number(v ?? 0);
  if (Number.isNaN(n)) return "₹0.00";
  return `₹${n.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export default function ReceptionistAppointmentsPage() {
  const { branches, activeBranch, setActiveBranchId, hasPermission, apiFetch } = usePortalAuth();
  const branchId = activeBranch?.id;

  const canRead = hasPermission("appointments.read", branchId);
  const canWrite = hasPermission("appointments.write", branchId);
  const canStatus = hasPermission("appointments.status", branchId);
  const canWriteCustomers = hasPermission("customers.write", branchId);
  const canRecordPayments = hasPermission("payments.record", branchId);

  const [appointments, setAppointments] = useState<AppointmentRow[]>([]);
  const [staffList, setStaffList] = useState<StaffItem[]>([]);
  const [statusFilter, setStatusFilter] = useState("all");
  const [search, setSearch] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [msg, setMsg] = useState<{ type: "success" | "error"; text: string } | null>(null);
  const [cancelTarget, setCancelTarget] = useState<AppointmentRow | null>(null);

  const [showBooking, setShowBooking] = useState(false);
  const [confirmedReceipt, setConfirmedReceipt] = useState<{
    id: string;
    customerName: string;
    serviceName: string;
    staffName: string;
    startAt: string;
    source: string;
    total: string | number;
    paidNow?: number;
  } | null>(null);

  // Reschedule state
  const [reschedTarget, setReschedTarget] = useState<AppointmentRow | null>(null);
  const [reschedStartsAt, setReschedStartsAt] = useState("");
  const [reschedStaffId, setReschedStaffId] = useState("");
  const [reschedReason, setReschedReason] = useState("");

  useEffect(() => {
    if (typeof window !== "undefined") {
      const params = new URLSearchParams(window.location.search);
      if (params.get("new") === "walk_in" && canWrite) {
        setShowBooking(true);
      }
    }
  }, [canWrite]);

  const loadAppointments = useCallback(async () => {
    if (!branchId || !canRead) {
      setIsLoading(false);
      return;
    }
    setIsLoading(true);
    try {
      const params = new URLSearchParams({ branch_id: branchId, limit: "50" });
      if (statusFilter !== "all") params.set("status", statusFilter);
      if (search.trim()) params.set("search", search.trim());
      const res = await apiFetch(`/appointments?${params.toString()}`);
      if (res.ok) {
        const data = await res.json();
        setAppointments(Array.isArray(data) ? data : data?.items || []);
      }
    } finally {
      setIsLoading(false);
    }
  }, [branchId, canRead, statusFilter, search, apiFetch]);

  useEffect(() => {
    loadAppointments();
  }, [loadAppointments]);

  useEffect(() => {
    if (!reschedTarget || !branchId) return;
    apiFetch(`/staff?branch_id=${branchId}&bookable_only=true`).then(async (r) => {
      if (r.ok) setStaffList(await r.json());
    });
  }, [reschedTarget, branchId, apiFetch]);

  if (!canRead) {
    return (
      <PortalCard className="p-8 text-center space-y-2 border-amber-200 bg-amber-50/40">
        <Lock className="w-8 h-8 text-amber-600 mx-auto" />
        <h1 className="text-base font-bold text-foreground">Access Denied</h1>
        <p className="text-xs text-muted-foreground">
          Missing <code>appointments.read</code> permission for {activeBranch?.name || "this branch"}.
        </p>
      </PortalCard>
    );
  }

  const handleReschedule = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!reschedTarget || !reschedStartsAt) return;
    setIsSaving(true);
    setMsg(null);
    try {
      const res = await apiFetch(`/appointments/${reschedTarget.id}/reschedule`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          new_starts_at: new Date(reschedStartsAt).toISOString(),
          new_staff_id: reschedStaffId || undefined,
          reason: reschedReason.trim() || "Rescheduled at Front Desk",
        }),
      });
      if (res.ok) {
        setReschedTarget(null);
        setReschedStartsAt("");
        setReschedReason("");
        await loadAppointments();
        setMsg({ type: "success", text: "Appointment rescheduled and slot lock updated." });
      } else {
        const err = await res.json().catch(() => ({}));
        setMsg({ type: "error", text: err?.error?.message || err?.detail || "Reschedule failed." });
      }
    } finally {
      setIsSaving(false);
    }
  };

  const updateStatus = async (id: string, nextStatus: string) => {
    setIsSaving(true);
    setMsg(null);
    try {
      const res = await apiFetch(`/appointments/${id}/status`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status: nextStatus }),
      });
      if (res.ok) {
        await loadAppointments();
        setMsg({ type: "success", text: `Appointment marked ${nextStatus.replace("_", " ")}.` });
      } else {
        const err = await res.json().catch(() => ({}));
        setMsg({ type: "error", text: err?.error?.message || err?.detail || "Status update failed." });
      }
    } finally {
      setIsSaving(false);
    }
  };

  const handleCancel = async () => {
    if (!cancelTarget) return;
    setIsSaving(true);
    setMsg(null);
    try {
      const res = await apiFetch(
        `/appointments/${cancelTarget.id}?reason=${encodeURIComponent("Cancelled at Front Desk")}`,
        { method: "DELETE" }
      );
      if (res.ok) {
        setCancelTarget(null);
        await loadAppointments();
        setMsg({ type: "success", text: "Appointment cancelled and stylist slot released." });
      } else {
        const err = await res.json().catch(() => ({}));
        setMsg({ type: "error", text: err?.error?.message || err?.detail || "Cancellation failed." });
      }
    } finally {
      setIsSaving(false);
    }
  };

  return (
    <div className="space-y-6">
      <PortalPageHeader
        title="Branch Appointments & Walk-in Booking"
        description="Book walk-in or phone appointments, reschedule slots, and manage check-ins."
        badge={<PortalBadge variant="primary">{activeBranch?.name}</PortalBadge>}
        actions={
          <>
            <PortalButton variant="outline" onClick={loadAppointments} disabled={isLoading}>
              <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
              Refresh
            </PortalButton>
            {canWrite && (
              <PortalButton
                onClick={() => {
                  setShowBooking((p) => !p);
                  setConfirmedReceipt(null);
                }}
              >
                <Plus className="w-3.5 h-3.5" />
                {showBooking ? "Hide Booking Wizard" : "Create Manual / Walk-in Booking"}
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

      {confirmedReceipt && !showBooking && (
        <PortalCard className="p-5 border-emerald-300 bg-emerald-50/40 dark:bg-emerald-950/20 space-y-2">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <CheckCircle2 className="w-5 h-5 text-emerald-600" />
              <h2 className="text-sm font-bold text-foreground">Appointment successfully created</h2>
              <PortalBadge variant="success">
                {confirmedReceipt.source === "walk_in" ? "Walk-in" : "Manual"}
              </PortalBadge>
            </div>
            <PortalButton variant="outline" onClick={() => setConfirmedReceipt(null)}>
              Dismiss
            </PortalButton>
          </div>
          <p className="text-xs text-muted-foreground">
            Ref ID: <span className="font-mono font-bold text-foreground">{confirmedReceipt.id}</span> · Guest:{" "}
            <span className="font-semibold text-foreground">{confirmedReceipt.customerName}</span> · Service:{" "}
            <span className="font-semibold text-foreground">{confirmedReceipt.serviceName}</span> · Stylist:{" "}
            <span className="font-semibold text-foreground">{confirmedReceipt.staffName}</span> · Time:{" "}
            {new Date(confirmedReceipt.startAt).toLocaleString()} · Total: {fmtInr(confirmedReceipt.total)}
            {confirmedReceipt.paidNow ? ` · Paid Now: ${fmtInr(confirmedReceipt.paidNow)}` : ""}
          </p>
        </PortalCard>
      )}

      {showBooking && canWrite && (
        <WalkInBookingWizard
          branches={branches}
          activeBranch={activeBranch}
          onSelectBranch={setActiveBranchId}
          canWriteCustomers={canWriteCustomers}
          canRecordPayments={canRecordPayments}
          apiFetch={apiFetch}
          onClose={() => setShowBooking(false)}
          onBooked={async (summary) => {
            setConfirmedReceipt(summary);
            await loadAppointments();
            setMsg({
              type: "success",
              text: `Appointment ${summary.id.slice(0, 8)} confirmed and assigned to ${summary.staffName}.`,
            });
          }}
        />
      )}

      {reschedTarget && canWrite && (
        <PortalCard className="p-5 border-amber-300 bg-amber-50/30 dark:bg-amber-950/20 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-bold text-foreground flex items-center gap-2">
              <CalendarClock className="w-4 h-4 text-primary" />
              Reschedule: {reschedTarget.customer_name || "Guest"}
            </h2>
            <PortalButton variant="outline" onClick={() => setReschedTarget(null)}>
              Close
            </PortalButton>
          </div>
          <form onSubmit={handleReschedule} className="grid grid-cols-1 sm:grid-cols-4 gap-3 items-end">
            <div className="space-y-1">
              <label className="text-xs font-semibold text-foreground">New Date &amp; Time</label>
              <PortalInput
                type="datetime-local"
                required
                value={reschedStartsAt}
                onChange={(e) => setReschedStartsAt(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-semibold text-foreground">Stylist (optional)</label>
              <select
                value={reschedStaffId}
                onChange={(e) => setReschedStaffId(e.target.value)}
                className="w-full rounded-xl border border-input bg-background px-3 py-2.5 text-xs text-foreground"
              >
                <option value="">Keep current stylist</option>
                {staffList.map((st) => (
                  <option key={st.id} value={st.id}>
                    {st.display_name}
                  </option>
                ))}
              </select>
            </div>
            <div className="space-y-1">
              <label className="text-xs font-semibold text-foreground">Reason</label>
              <PortalInput
                value={reschedReason}
                onChange={(e) => setReschedReason(e.target.value)}
                placeholder="Customer requested new time"
              />
            </div>
            <PortalButton type="submit" disabled={isSaving}>
              {isSaving ? "Saving..." : "Confirm Reschedule"}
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
            placeholder="Search customer name or phone..."
            className="pl-8 py-2 text-xs"
          />
        </div>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="rounded-xl border border-input bg-background px-3 py-2 text-xs text-foreground"
        >
          <option value="all">All Statuses</option>
          <option value="confirmed">Confirmed</option>
          <option value="checked_in">Checked In</option>
          <option value="in_service">In Service</option>
          <option value="completed">Completed</option>
          <option value="cancelled">Cancelled</option>
          <option value="no_show">No Show</option>
        </select>
      </PortalCard>

      <PortalCard className="p-5 space-y-3">
        {isLoading ? (
          <p className="text-xs text-muted-foreground py-8 text-center">Loading branch appointments...</p>
        ) : appointments.length === 0 ? (
          <p className="text-xs text-muted-foreground py-8 text-center">No appointments match your filters.</p>
        ) : (
          <div className="space-y-2.5">
            {appointments.map((a) => (
              <div
                key={a.id}
                className="flex flex-col md:flex-row md:items-center justify-between gap-3 p-3.5 rounded-xl border border-border bg-muted/40 text-xs"
              >
                <div className="space-y-1">
                  <div className="flex items-center gap-2 flex-wrap">
                    <Calendar className="w-3.5 h-3.5 text-primary" />
                    <span className="font-bold text-foreground">{a.customer_name || "Customer"}</span>
                    {a.booking_reference && (
                      <span className="font-mono text-[11px] text-muted-foreground">{a.booking_reference}</span>
                    )}
                    <PortalBadge variant={a.status === "completed" ? "success" : "primary"}>
                      {a.status.replace("_", " ")}
                    </PortalBadge>
                    {a.source && (
                      <PortalBadge variant="neutral">
                        {a.source === "walk_in" ? "Walk-in" : a.source.replace("_", " ")}
                      </PortalBadge>
                    )}
                  </div>
                  <p className="text-[11px] text-muted-foreground">
                    {a.primary_service_name || a.service_name || "Service"}
                    {(a.primary_staff_name || a.staff_name) ? ` · Stylist: ${a.primary_staff_name || a.staff_name}` : ""}
                    {(a.start_at || a.scheduled_start_at)
                      ? ` · ${new Date((a.start_at || a.scheduled_start_at)!).toLocaleString()}`
                      : ""}
                  </p>
                </div>

                <div className="flex items-center gap-2 flex-wrap">
                  {canStatus && a.status === "confirmed" && (
                    <PortalButton
                      variant="outline"
                      disabled={isSaving}
                      onClick={() => updateStatus(a.id, "checked_in")}
                    >
                      Check In
                    </PortalButton>
                  )}
                  {canStatus && a.status === "checked_in" && (
                    <PortalButton
                      variant="outline"
                      disabled={isSaving}
                      onClick={() => updateStatus(a.id, "in_service")}
                    >
                      Start Service
                    </PortalButton>
                  )}
                  {canStatus && a.status === "in_service" && (
                    <PortalButton
                      disabled={isSaving}
                      onClick={() => updateStatus(a.id, "completed")}
                    >
                      <CheckCircle2 className="w-3.5 h-3.5" />
                      Complete
                    </PortalButton>
                  )}
                  {canWrite && !["completed", "cancelled", "no_show"].includes(a.status) && (
                    <>
                      <PortalButton
                        variant="outline"
                        disabled={isSaving}
                        onClick={() => setReschedTarget(a)}
                      >
                        Reschedule
                      </PortalButton>
                      <PortalButton
                        variant="outline"
                        disabled={isSaving}
                        onClick={() => setCancelTarget(a)}
                      >
                        <XCircle className="w-3.5 h-3.5 text-rose-500" />
                        Cancel
                      </PortalButton>
                    </>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </PortalCard>

      <ConfirmModal
        isOpen={Boolean(cancelTarget)}
        title="Cancel Branch Appointment?"
        description={`Cancel appointment for ${cancelTarget?.customer_name || "customer"}? This frees up the stylist's slot immediately.`}
        confirmText="Cancel Appointment"
        variant="destructive"
        isLoading={isSaving}
        onClose={() => setCancelTarget(null)}
        onConfirm={handleCancel}
      />
    </div>
  );
}
