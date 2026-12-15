"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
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
  ArrowRight,
  Bell,
  Calendar,
  CheckCircle2,
  Clock,
  CreditCard,
  Lock,
  Play,
  RefreshCw,
  Scissors,
  Search,
  Sparkles,
  UserCheck,
} from "lucide-react";
import {
  APPT_SYNC_CHANNEL,
  appointmentDateISO,
  broadcastAppointmentSync,
  fmtDate,
  fmtInr,
  fmtTime,
  localDateISO,
  paymentSummaryBadge,
  sourceLabel,
  statusBadgeVariant,
  statusLabel,
  StylistAppointment,
  totalDurationMin,
} from "@/lib/stylist-types";

type DatePreset = "today" | "tomorrow" | "week" | "all" | "custom";

export default function StylistDashboardPage() {
  const { user, activeBranch, hasPermission, apiFetch } = usePortalAuth();
  const branchId = activeBranch?.id;

  const canReadAppts = hasPermission("appointments.read", branchId);
  const canUpdateStatus = hasPermission("appointments.status", branchId);
  const canReadPayments = hasPermission("payments.read", branchId);

  const [appointments, setAppointments] = useState<StylistAppointment[]>([]);
  const [branchHoursText, setBranchHoursText] = useState<string>("");
  const [datePreset, setDatePreset] = useState<DatePreset>("week");
  const [customFrom, setCustomFrom] = useState<string>(localDateISO(0));
  const [customTo, setCustomTo] = useState<string>(localDateISO(7));
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [searchQuery, setSearchQuery] = useState<string>("");

  const [isLoading, setIsLoading] = useState(true);
  const [isUpdating, setIsUpdating] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [newAssignmentAlert, setNewAssignmentAlert] = useState<StylistAppointment | null>(null);
  const [confirmAction, setConfirmAction] = useState<{
    appt: StylistAppointment;
    nextStatus: "checked_in" | "in_service" | "completed";
    label: string;
  } | null>(null);

  const knownIdsRef = useRef<Set<string>>(new Set());
  const initializedRef = useRef(false);

  const loadDashboard = useCallback(
    async (opts?: { silent?: boolean }) => {
      if (!branchId || !canReadAppts) {
        setIsLoading(false);
        return;
      }
      if (!opts?.silent) setIsLoading(true);
      if (!opts?.silent) setErrorMsg(null);

      try {
        const [sumRes, apptRes] = await Promise.all([
          apiFetch(`/dashboard/summary?branch_id=${branchId}`),
          apiFetch(`/appointments?branch_id=${branchId}&limit=100`),
        ]);

        if (sumRes.ok) {
          const sumData = await sumRes.json();
          if (sumData?.active_branch_today_hours) {
            setBranchHoursText(
              `${sumData.active_branch_is_open_today ? "Open Today" : "Closed Today"} (${sumData.active_branch_today_hours})`
            );
          }
        }

        if (!apptRes.ok) {
          throw new Error(`Unable to load appointments (${apptRes.status})`);
        }
        const raw = await apptRes.json();
        const list: StylistAppointment[] = (Array.isArray(raw) ? raw : raw?.items || []).filter(
          (a: StylistAppointment) => a.status !== "expired"
        );

        if (initializedRef.current) {
          const newlyConfirmed = list.find(
            (a) => !knownIdsRef.current.has(a.id) && (a.status === "confirmed" || a.status === "pending_payment")
          );
          if (newlyConfirmed) {
            setNewAssignmentAlert(newlyConfirmed);
          }
        }
        knownIdsRef.current = new Set(list.map((a) => a.id));
        initializedRef.current = true;
        setAppointments(list);
      } catch (err: any) {
        if (!opts?.silent) {
          setErrorMsg(err?.message || "Failed to load your stylist dashboard.");
        }
      } finally {
        if (!opts?.silent) setIsLoading(false);
      }
    },
    [branchId, canReadAppts, apiFetch]
  );

  useEffect(() => {
    loadDashboard();
  }, [loadDashboard]);

  // Real-time synchronization: 10s polling + focus/visibility + BroadcastChannel
  useEffect(() => {
    if (!branchId || !canReadAppts) return;
    const onVisible = () => {
      if (document.visibilityState === "visible") {
        loadDashboard({ silent: true });
      }
    };
    window.addEventListener("focus", onVisible);
    document.addEventListener("visibilitychange", onVisible);

    let bc: BroadcastChannel | null = null;
    try {
      bc = new BroadcastChannel(APPT_SYNC_CHANNEL);
      bc.onmessage = () => loadDashboard({ silent: true });
    } catch {
      // Ignore if unsupported
    }

    const timer = setInterval(() => {
      loadDashboard({ silent: true });
    }, 10_000);

    return () => {
      window.removeEventListener("focus", onVisible);
      document.removeEventListener("visibilitychange", onVisible);
      bc?.close();
      clearInterval(timer);
    };
  }, [branchId, canReadAppts, loadDashboard]);

  const executeStatusTransition = async () => {
    if (!confirmAction || !canUpdateStatus) return;
    const { appt, nextStatus } = confirmAction;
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
      setStatusMsg(
        `${appt.customer_name || "Guest"} marked ${statusLabel(nextStatus)}. Synchronized across portals.`
      );
      setConfirmAction(null);
      broadcastAppointmentSync(appt.id);
      await loadDashboard({ silent: true });
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to update appointment status.");
    } finally {
      setIsUpdating(false);
    }
  };

  const todayISO = localDateISO(0);
  const tomorrowISO = localDateISO(1);
  const weekEndISO = localDateISO(7);

  const metrics = useMemo(() => {
    const todayAppts = appointments.filter((a) => appointmentDateISO(a.start_at) === todayISO);
    const upcoming = appointments.filter(
      (a) =>
        ["confirmed", "pending_payment", "checked_in", "in_service"].includes(a.status) &&
        appointmentDateISO(a.start_at) >= todayISO
    );
    const pending = appointments.filter((a) => a.status === "confirmed" || a.status === "pending_payment");
    const checkedIn = appointments.filter((a) => a.status === "checked_in");
    const inProgress = appointments.filter((a) => a.status === "in_service");
    const completed = appointments.filter((a) => a.status === "completed");
    const paymentPending = appointments.filter(
      (a) => a.status !== "cancelled" && Number(a.balance_due || 0) > 0.009
    );

    return {
      todayCount: todayAppts.length,
      upcomingCount: upcoming.length,
      pendingCount: pending.length,
      checkedInCount: checkedIn.length,
      inProgressCount: inProgress.length,
      completedCount: completed.length,
      paymentPendingCount: paymentPending.length,
    };
  }, [appointments, todayISO]);

  const filteredAppointments = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return appointments.filter((a) => {
      const d = appointmentDateISO(a.start_at);
      if (datePreset === "today" && d !== todayISO) return false;
      if (datePreset === "tomorrow" && d !== tomorrowISO) return false;
      if (datePreset === "week" && (d < todayISO || d > weekEndISO)) return false;
      if (datePreset === "custom") {
        if (customFrom && d < customFrom) return false;
        if (customTo && d > customTo) return false;
      }

      if (statusFilter !== "all" && a.status !== statusFilter) return false;

      if (q) {
        const hay = `${a.customer_name || ""} ${a.id} ${a.primary_service_name || ""} ${a.notes || ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [appointments, datePreset, todayISO, tomorrowISO, weekEndISO, customFrom, customTo, statusFilter, searchQuery]);

  if (!user) return null;

  if (!canReadAppts) {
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

  return (
    <div className="space-y-6">
      <PortalPageHeader
        title="Stylist Dashboard"
        description={`Welcome back, ${user.full_name}${branchHoursText ? ` · ${branchHoursText}` : ""}`}
        badge={
          <div className="flex items-center gap-1.5">
            <PortalBadge variant="primary" hasDot>
              Live Sync
            </PortalBadge>
            {activeBranch && <PortalBadge variant="neutral">{activeBranch.name}</PortalBadge>}
          </div>
        }
        actions={
          <div className="flex items-center gap-2">
            <Link href="/notifications">
              <PortalButton variant="outline">
                <Bell className="w-3.5 h-3.5" />
                Notifications
              </PortalButton>
            </Link>
            <PortalButton variant="outline" onClick={() => loadDashboard()} disabled={isLoading}>
              <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
              Refresh
            </PortalButton>
          </div>
        }
      />

      {newAssignmentAlert && (
        <PortalCard className="p-4 border-primary/40 bg-primary/10 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex items-start gap-2.5 text-xs">
            <Bell className="w-4 h-4 text-primary shrink-0 mt-0.5 animate-bounce" />
            <div>
              <p className="font-bold text-foreground">New Confirmed Appointment Assigned</p>
              <p className="text-muted-foreground">
                <span className="font-semibold text-foreground">{newAssignmentAlert.customer_name || "Guest"}</span> ·{" "}
                {newAssignmentAlert.primary_service_name || "Service"} · {fmtDate(newAssignmentAlert.start_at)} at{" "}
                {fmtTime(newAssignmentAlert.start_at)} ({sourceLabel(newAssignmentAlert.source)})
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <Link href={`/appointments/${newAssignmentAlert.id}`}>
              <PortalButton variant="primary">Open</PortalButton>
            </Link>
            <PortalButton variant="outline" onClick={() => setNewAssignmentAlert(null)}>
              Dismiss
            </PortalButton>
          </div>
        </PortalCard>
      )}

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
          <PortalButton variant="outline" onClick={() => loadDashboard()}>
            Retry
          </PortalButton>
        </PortalCard>
      )}

      {/* KPI Summary Cards */}
      {isLoading ? (
        <div className="grid grid-cols-2 lg:grid-cols-6 gap-3">
          {[1, 2, 3, 4, 5, 6].map((n) => (
            <PortalSkeletonCard key={n} />
          ))}
        </div>
      ) : (
        <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3">
          <PortalStatCard
            title="Today"
            value={metrics.todayCount}
            period="Today's visits"
            icon={<Calendar className="w-4 h-4" />}
          />
          <PortalStatCard
            title="Upcoming"
            value={metrics.upcomingCount}
            period={`${metrics.pendingCount} confirmed`}
            icon={<Clock className="w-4 h-4" />}
          />
          <PortalStatCard
            title="Checked In"
            value={metrics.checkedInCount}
            period="Waiting for chair"
            icon={<UserCheck className="w-4 h-4" />}
          />
          <PortalStatCard
            title="In Progress"
            value={metrics.inProgressCount}
            period="Active service"
            icon={<Scissors className="w-4 h-4" />}
          />
          <PortalStatCard
            title="Completed"
            value={metrics.completedCount}
            period="Finished services"
            icon={<CheckCircle2 className="w-4 h-4" />}
          />
          <PortalStatCard
            title="Payment Due"
            value={metrics.paymentPendingCount}
            period={canReadPayments ? "Balance pending" : "Front-desk status"}
            icon={<CreditCard className="w-4 h-4" />}
          />
        </div>
      )}

      {/* Filters */}
      <PortalCard className="p-4 space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          {(
            [
              ["today", "Today"],
              ["tomorrow", "Tomorrow"],
              ["week", "This Week"],
              ["all", "All"],
              ["custom", "Custom Range"],
            ] as Array<[DatePreset, string]>
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              onClick={() => setDatePreset(key)}
              className={`px-3 py-1.5 rounded-xl text-xs font-semibold border transition-colors cursor-pointer ${
                datePreset === key
                  ? "bg-primary text-primary-foreground border-primary"
                  : "bg-card text-muted-foreground border-border hover:text-foreground"
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        <div className="grid grid-cols-1 md:grid-cols-12 gap-3 items-center">
          <div className="md:col-span-5 relative">
            <Search className="w-4 h-4 text-muted-foreground absolute left-3 top-2.5" />
            <PortalInput
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search customer name, service, or appointment ID..."
              className="pl-9 text-xs"
            />
          </div>
          <div className="md:col-span-3">
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              aria-label="Filter by appointment status"
              className="w-full rounded-xl border border-border bg-background px-3 py-2 text-xs text-foreground"
            >
              <option value="all">All Statuses</option>
              <option value="confirmed">Confirmed</option>
              <option value="pending_payment">Pending Deposit</option>
              <option value="checked_in">Checked In</option>
              <option value="in_service">In Progress</option>
              <option value="completed">Completed</option>
              <option value="cancelled">Cancelled</option>
              <option value="no_show">No Show</option>
            </select>
          </div>
          {datePreset === "custom" && (
            <div className="md:col-span-4 flex items-center gap-2">
              <PortalInput
                type="date"
                value={customFrom}
                onChange={(e) => setCustomFrom(e.target.value)}
                className="text-xs"
                aria-label="From date"
              />
              <span className="text-xs text-muted-foreground">to</span>
              <PortalInput
                type="date"
                value={customTo}
                onChange={(e) => setCustomTo(e.target.value)}
                className="text-xs"
                aria-label="To date"
              />
            </div>
          )}
        </div>
      </PortalCard>

      {/* Appointment Schedule List */}
      {isLoading ? (
        <div className="space-y-3">
          <PortalSkeletonCard />
          <PortalSkeletonCard />
        </div>
      ) : filteredAppointments.length === 0 ? (
        <PortalCard className="p-10 text-center space-y-2">
          <Sparkles className="w-8 h-8 text-muted-foreground mx-auto opacity-60" />
          <p className="text-sm font-semibold text-foreground">No appointments match this filter</p>
          <p className="text-xs text-muted-foreground">
            New online and walk-in bookings assigned to you will appear here automatically.
          </p>
        </PortalCard>
      ) : (
        <div className="space-y-3">
          {filteredAppointments.map((appt) => {
            const payBadge = paymentSummaryBadge(appt);
            const durMin = totalDurationMin(appt);
            return (
              <PortalCard key={appt.id} className="p-4 sm:p-5">
                <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
                  <div className="space-y-1.5 min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-xs font-bold text-primary">
                        {fmtDate(appt.start_at)} · {fmtTime(appt.start_at)} – {fmtTime(appt.end_at)}
                      </span>
                      <PortalBadge variant={statusBadgeVariant(appt.status)}>
                        {statusLabel(appt.status)}
                      </PortalBadge>
                      <PortalBadge variant={payBadge.variant}>{payBadge.label}</PortalBadge>
                      <PortalBadge variant="neutral">{sourceLabel(appt.source)}</PortalBadge>
                    </div>

                    <div className="text-sm font-bold text-foreground">
                      {appt.customer_name || "Guest"}{" "}
                      {appt.customer_phone && (
                        <span className="text-xs font-normal text-muted-foreground font-mono">
                          · {appt.customer_phone}
                        </span>
                      )}
                    </div>

                    <div className="text-xs text-muted-foreground flex flex-wrap items-center gap-x-3 gap-y-1">
                      <span className="font-medium text-foreground">
                        {appt.primary_service_name ||
                          appt.services?.map((s) => s.service_name).filter(Boolean).join(", ") ||
                          "Salon Service"}
                      </span>
                      <span>{durMin} mins</span>
                      <span>Total: {fmtInr(appt.grand_total)}</span>
                      <span className="font-mono text-[11px]">#{appt.id.slice(0, 8)}</span>
                    </div>

                    {appt.notes && (
                      <p className="text-xs text-muted-foreground bg-muted/40 rounded-lg px-2.5 py-1.5">
                        Note: {appt.notes}
                      </p>
                    )}
                  </div>

                  <div className="flex flex-wrap items-center gap-2 shrink-0">
                    {canUpdateStatus && appt.status === "confirmed" && (
                      <PortalButton
                        variant="outline"
                        disabled={isUpdating}
                        onClick={() =>
                          setConfirmAction({
                            appt,
                            nextStatus: "checked_in",
                            label: "Check In Customer",
                          })
                        }
                      >
                        <UserCheck className="w-3.5 h-3.5" />
                        Check In
                      </PortalButton>
                    )}
                    {canUpdateStatus && appt.status === "checked_in" && (
                      <PortalButton
                        variant="primary"
                        disabled={isUpdating}
                        onClick={() =>
                          setConfirmAction({
                            appt,
                            nextStatus: "in_service",
                            label: "Start Service",
                          })
                        }
                      >
                        <Play className="w-3.5 h-3.5" />
                        Start Service
                      </PortalButton>
                    )}
                    {canUpdateStatus && appt.status === "in_service" && (
                      <PortalButton
                        variant="primary"
                        disabled={isUpdating}
                        onClick={() =>
                          setConfirmAction({
                            appt,
                            nextStatus: "completed",
                            label: "Complete Appointment",
                          })
                        }
                      >
                        <CheckCircle2 className="w-3.5 h-3.5" />
                        Complete
                      </PortalButton>
                    )}

                    <Link href={`/appointments/${appt.id}`}>
                      <PortalButton variant="outline">
                        Details
                        <ArrowRight className="w-3.5 h-3.5" />
                      </PortalButton>
                    </Link>
                  </div>
                </div>
              </PortalCard>
            );
          })}
        </div>
      )}

      {/* Confirmation Modal */}
      {confirmAction && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
          onClick={() => !isUpdating && setConfirmAction(null)}
        >
          <div className="w-full max-w-md" onClick={(e) => e.stopPropagation()}>
            <PortalCard className="p-5 space-y-4 shadow-2xl">
            <h2 className="text-base font-bold text-foreground">{confirmAction.label}</h2>
            <div className="text-xs text-muted-foreground space-y-1.5">
              <p>
                Customer: <span className="font-semibold text-foreground">{confirmAction.appt.customer_name || "Guest"}</span>
              </p>
              <p>
                Service:{" "}
                <span className="font-semibold text-foreground">
                  {confirmAction.appt.primary_service_name || "Salon Service"}
                </span>
              </p>
              <p>
                Time:{" "}
                <span className="font-semibold text-foreground">
                  {fmtDate(confirmAction.appt.start_at)} at {fmtTime(confirmAction.appt.start_at)}
                </span>
              </p>
              {confirmAction.nextStatus === "completed" &&
                Number(confirmAction.appt.balance_due || 0) > 0.009 && (
                  <p className="rounded-lg bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-800 p-2.5 text-amber-800 dark:text-amber-200">
                    Outstanding balance: {fmtInr(confirmAction.appt.balance_due)}. Completing will preserve the unpaid balance status.
                  </p>
                )}
            </div>
            <div className="flex items-center justify-end gap-2 pt-2">
              <PortalButton
                variant="outline"
                disabled={isUpdating}
                onClick={() => setConfirmAction(null)}
              >
                Cancel
              </PortalButton>
              <PortalButton
                variant="primary"
                disabled={isUpdating}
                onClick={executeStatusTransition}
              >
                {isUpdating ? "Updating..." : "Confirm"}
              </PortalButton>
            </div>
            </PortalCard>
          </div>
        </div>
      )}
    </div>
  );
}
