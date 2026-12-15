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
import { Calendar, CheckCircle2, Lock, RefreshCw, Search, XCircle } from "lucide-react";

interface AppointmentRow {
  id: string;
  booking_reference?: string;
  customer_name?: string;
  customer_phone?: string;
  service_name?: string;
  staff_name?: string;
  scheduled_start_at?: string;
  status: string;
}

export default function BranchAppointmentsPage() {
  const { activeBranch, hasPermission, apiFetch } = usePortalAuth();
  const branchId = activeBranch?.id;
  const canRead = hasPermission("appointments.read", branchId);
  const canWrite = hasPermission("appointments.write", branchId);
  const canStatus = hasPermission("appointments.status", branchId);

  const [appointments, setAppointments] = useState<AppointmentRow[]>([]);
  const [statusFilter, setStatusFilter] = useState("all");
  const [search, setSearch] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [msg, setMsg] = useState<{ type: "success" | "error"; text: string } | null>(null);
  const [cancelTarget, setCancelTarget] = useState<AppointmentRow | null>(null);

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

  if (!canRead) {
    return (
      <PortalCard className="p-8 text-center space-y-2 border-amber-200 bg-amber-50/40">
        <Lock className="w-8 h-8 text-amber-600 mx-auto" />
        <h1 className="text-base font-bold text-slate-900">Access Denied</h1>
        <p className="text-xs text-slate-600">
          Missing <code>appointments.read</code> permission for {activeBranch?.name || "this branch"}.
        </p>
      </PortalCard>
    );
  }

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
        `/appointments/${cancelTarget.id}?reason=${encodeURIComponent("Cancelled by Branch Manager")}`,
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
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-4 border-b border-slate-200">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-xl font-bold text-slate-900">Appointments &amp; Daily Operations</h1>
            <PortalBadge variant="primary">{activeBranch?.name}</PortalBadge>
          </div>
          <p className="text-xs text-slate-500 mt-0.5">
            Track check-ins, in-service appointments, completions, and cancellations in your branch.
          </p>
        </div>
        <PortalButton variant="outline" onClick={loadAppointments} disabled={isLoading}>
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

      <PortalCard className="p-4 flex flex-col sm:flex-row gap-3">
        <div className="relative flex-1">
          <Search className="w-3.5 h-3.5 absolute left-3 top-2.5 text-slate-400" />
          <PortalInput
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search customer name or phone..."
            className="pl-8"
          />
        </div>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs text-slate-900"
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
          <p className="text-xs text-slate-500 py-8 text-center">Loading branch appointments...</p>
        ) : appointments.length === 0 ? (
          <p className="text-xs text-slate-500 py-8 text-center">No appointments match your filters.</p>
        ) : (
          <div className="space-y-2.5">
            {appointments.map((a) => (
              <div
                key={a.id}
                className="flex flex-col md:flex-row md:items-center justify-between gap-3 p-3.5 rounded-xl border border-slate-200 bg-slate-50/50 text-xs"
              >
                <div className="space-y-1">
                  <div className="flex items-center gap-2 flex-wrap">
                    <Calendar className="w-3.5 h-3.5 text-rose-600" />
                    <span className="font-bold text-slate-900">{a.customer_name || "Customer"}</span>
                    {a.booking_reference && (
                      <span className="font-mono text-[11px] text-slate-500">{a.booking_reference}</span>
                    )}
                    <PortalBadge variant={a.status === "completed" ? "success" : "primary"}>
                      {a.status.replace("_", " ")}
                    </PortalBadge>
                  </div>
                  <p className="text-[11px] text-slate-500">
                    {a.service_name || "Service"}
                    {a.staff_name ? ` · Stylist: ${a.staff_name}` : ""}
                    {a.scheduled_start_at
                      ? ` · ${new Date(a.scheduled_start_at).toLocaleString()}`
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
                      <CheckCircle2 className="w-3.5 h-3.5 mr-1" />
                      Complete
                    </PortalButton>
                  )}
                  {canWrite &&
                    !["completed", "cancelled", "no_show"].includes(a.status) && (
                      <PortalButton
                        variant="outline"
                        disabled={isSaving}
                        onClick={() => setCancelTarget(a)}
                      >
                        <XCircle className="w-3.5 h-3.5 mr-1 text-rose-600" />
                        Cancel
                      </PortalButton>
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
