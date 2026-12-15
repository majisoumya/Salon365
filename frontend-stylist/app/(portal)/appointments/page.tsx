"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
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
  ArrowRight,
  Calendar,
  CheckCircle2,
  Lock,
  Play,
  RefreshCw,
  Search,
  UserCheck,
} from "lucide-react";
import {
  APPT_SYNC_CHANNEL,
  appointmentDateISO,
  broadcastAppointmentSync,
  fmtDate,
  fmtInr,
  fmtTime,
  paymentSummaryBadge,
  sourceLabel,
  statusBadgeVariant,
  statusLabel,
  StylistAppointment,
  totalDurationMin,
} from "@/lib/stylist-types";

export default function StylistAppointmentsPage() {
  const { activeBranch, hasPermission, apiFetch } = usePortalAuth();
  const branchId = activeBranch?.id;
  const canRead = hasPermission("appointments.read", branchId);
  const canStatus = hasPermission("appointments.status", branchId);

  const [appointments, setAppointments] = useState<StylistAppointment[]>([]);
  const [statusTab, setStatusTab] = useState<string>("all");
  const [dateFilter, setDateFilter] = useState<string>("");
  const [search, setSearch] = useState<string>("");
  const [isLoading, setIsLoading] = useState(true);
  const [isUpdating, setIsUpdating] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const loadAppointments = useCallback(
    async (opts?: { silent?: boolean }) => {
      if (!branchId || !canRead) {
        setIsLoading(false);
        return;
      }
      if (!opts?.silent) setIsLoading(true);
      setErrorMsg(null);
      try {
        const res = await apiFetch(`/appointments?branch_id=${branchId}&limit=150`);
        if (!res.ok) throw new Error(`Failed to load appointments (${res.status})`);
        const raw = await res.json();
        const list: StylistAppointment[] = (Array.isArray(raw) ? raw : raw?.items || []).filter(
          (a: StylistAppointment) => a.status !== "expired"
        );
        setAppointments(list);
      } catch (err: any) {
        if (!opts?.silent) setErrorMsg(err?.message || "Unable to load appointments.");
      } finally {
        if (!opts?.silent) setIsLoading(false);
      }
    },
    [branchId, canRead, apiFetch]
  );

  useEffect(() => {
    loadAppointments();
  }, [loadAppointments]);

  useEffect(() => {
    if (!branchId || !canRead) return;
    let bc: BroadcastChannel | null = null;
    try {
      bc = new BroadcastChannel(APPT_SYNC_CHANNEL);
      bc.onmessage = () => loadAppointments({ silent: true });
    } catch {
      // Ignore
    }
    const timer = setInterval(() => loadAppointments({ silent: true }), 10_000);
    return () => {
      bc?.close();
      clearInterval(timer);
    };
  }, [branchId, canRead, loadAppointments]);

  const handleQuickStatus = async (appt: StylistAppointment, nextStatus: string) => {
    if (!canStatus) return;
    setIsUpdating(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const res = await apiFetch(`/appointments/${appt.id}/status`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status: nextStatus }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err?.error?.message || err?.detail || "Status update failed.");
      }
      setStatusMsg(`Updated ${appt.customer_name || "Guest"} to ${statusLabel(nextStatus)}.`);
      broadcastAppointmentSync(appt.id);
      await loadAppointments({ silent: true });
    } catch (err: any) {
      setErrorMsg(err?.message || "Status update failed.");
    } finally {
      setIsUpdating(false);
    }
  };

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return appointments.filter((a) => {
      if (statusTab !== "all" && a.status !== statusTab) return false;
      if (dateFilter && appointmentDateISO(a.start_at) !== dateFilter) return false;
      if (q) {
        const hay = `${a.customer_name || ""} ${a.id} ${a.primary_service_name || ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [appointments, statusTab, dateFilter, search]);

  if (!canRead) {
    return (
      <PortalCard className="p-8 text-center space-y-2 border-amber-200 bg-amber-50/40">
        <Lock className="w-8 h-8 text-amber-600 mx-auto" />
        <h1 className="text-base font-bold text-foreground">Access Denied</h1>
        <p className="text-xs text-muted-foreground">
          Missing <code>appointments.read</code> permission.
        </p>
      </PortalCard>
    );
  }

  return (
    <div className="space-y-6">
      <PortalPageHeader
        title="My Appointments"
        description={`Manage your assigned appointments at ${activeBranch?.name || "your branch"}.`}
        actions={
          <PortalButton variant="outline" onClick={() => loadAppointments()} disabled={isLoading}>
            <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
            Refresh
          </PortalButton>
        }
      />

      {statusMsg && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 dark:border-emerald-900/60 dark:bg-emerald-950/30 px-4 py-3 text-xs font-medium text-emerald-800 dark:text-emerald-200">
          {statusMsg}
        </div>
      )}

      {errorMsg && (
        <PortalCard className="p-4 border-rose-200 bg-rose-50 dark:border-rose-900 dark:bg-rose-950/30 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-xs text-rose-700 dark:text-rose-300">
            <AlertTriangle className="w-4 h-4 shrink-0" />
            <span>{errorMsg}</span>
          </div>
          <PortalButton variant="outline" onClick={() => loadAppointments()}>
            Retry
          </PortalButton>
        </PortalCard>
      )}

      <PortalCard className="p-4 space-y-3">
        <div className="flex flex-wrap gap-2">
          {[
            ["all", "All"],
            ["confirmed", "Confirmed"],
            ["pending_payment", "Pending Deposit"],
            ["checked_in", "Checked In"],
            ["in_service", "In Progress"],
            ["completed", "Completed"],
            ["cancelled", "Cancelled"],
          ].map(([key, label]) => (
            <button
              key={key}
              type="button"
              onClick={() => setStatusTab(key)}
              className={`px-3 py-1.5 rounded-xl text-xs font-semibold border cursor-pointer ${
                statusTab === key
                  ? "bg-primary text-primary-foreground border-primary"
                  : "bg-card text-muted-foreground border-border hover:text-foreground"
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        <div className="grid grid-cols-1 md:grid-cols-12 gap-3">
          <div className="md:col-span-8 relative">
            <Search className="w-4 h-4 text-muted-foreground absolute left-3 top-2.5" />
            <PortalInput
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search customer, service, or reference ID..."
              className="pl-9 text-xs"
            />
          </div>
          <div className="md:col-span-4 flex items-center gap-2">
            <PortalInput
              type="date"
              value={dateFilter}
              onChange={(e) => setDateFilter(e.target.value)}
              className="text-xs"
            />
            {dateFilter && (
              <PortalButton variant="outline" onClick={() => setDateFilter("")}>
                Clear
              </PortalButton>
            )}
          </div>
        </div>
      </PortalCard>

      {isLoading ? (
        <div className="space-y-3">
          <PortalSkeletonCard />
          <PortalSkeletonCard />
        </div>
      ) : filtered.length === 0 ? (
        <PortalCard className="p-10 text-center space-y-2">
          <Calendar className="w-8 h-8 text-muted-foreground mx-auto opacity-60" />
          <p className="text-sm font-semibold text-foreground">No appointments found</p>
        </PortalCard>
      ) : (
        <div className="space-y-3">
          {filtered.map((appt) => {
            const payBadge = paymentSummaryBadge(appt);
            return (
              <PortalCard key={appt.id} className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                <div className="space-y-1 min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-xs font-bold text-primary">
                      {fmtDate(appt.start_at)} · {fmtTime(appt.start_at)}
                    </span>
                    <PortalBadge variant={statusBadgeVariant(appt.status)}>
                      {statusLabel(appt.status)}
                    </PortalBadge>
                    <PortalBadge variant={payBadge.variant}>{payBadge.label}</PortalBadge>
                    <PortalBadge variant="neutral">{sourceLabel(appt.source)}</PortalBadge>
                  </div>
                  <div className="text-sm font-bold text-foreground">
                    {appt.customer_name || "Guest"} — {appt.primary_service_name || "Salon Service"}
                  </div>
                  <div className="text-xs text-muted-foreground">
                    {totalDurationMin(appt)} mins · Total {fmtInr(appt.grand_total)} · #{appt.id.slice(0, 8)}
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-2 shrink-0">
                  {canStatus && appt.status === "confirmed" && (
                    <PortalButton
                      variant="outline"
                      disabled={isUpdating}
                      onClick={() => handleQuickStatus(appt, "checked_in")}
                    >
                      <UserCheck className="w-3.5 h-3.5" />
                      Check In
                    </PortalButton>
                  )}
                  {canStatus && appt.status === "checked_in" && (
                    <PortalButton
                      variant="primary"
                      disabled={isUpdating}
                      onClick={() => handleQuickStatus(appt, "in_service")}
                    >
                      <Play className="w-3.5 h-3.5" />
                      Start Service
                    </PortalButton>
                  )}
                  {canStatus && appt.status === "in_service" && (
                    <PortalButton
                      variant="primary"
                      disabled={isUpdating}
                      onClick={() => handleQuickStatus(appt, "completed")}
                    >
                      <CheckCircle2 className="w-3.5 h-3.5" />
                      Complete
                    </PortalButton>
                  )}
                  <Link href={`/appointments/${appt.id}`}>
                    <PortalButton variant="outline">
                      Open
                      <ArrowRight className="w-3.5 h-3.5" />
                    </PortalButton>
                  </Link>
                </div>
              </PortalCard>
            );
          })}
        </div>
      )}
    </div>
  );
}
