"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  PortalBadge,
  PortalButton,
  PortalCard,
  PortalPageHeader,
  PortalSkeletonCard,
  usePortalAuth,
} from "@salon360/portal-shared";
import {
  AlertTriangle,
  ArrowRight,
  Calendar,
  Clock,
  Lock,
  RefreshCw,
} from "lucide-react";
import {
  APPT_SYNC_CHANNEL,
  appointmentDateISO,
  fmtDate,
  fmtTime,
  localDateISO,
  sourceLabel,
  StaffProfileMe,
  statusBadgeVariant,
  statusLabel,
  StylistAppointment,
  totalDurationMin,
} from "@/lib/stylist-types";

const DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

export default function StylistSchedulePage() {
  const { activeBranch, hasPermission, apiFetch } = usePortalAuth();
  const branchId = activeBranch?.id;
  const canRead = hasPermission("appointments.read", branchId);

  const [staffProfile, setStaffProfile] = useState<StaffProfileMe | null>(null);
  const [appointments, setAppointments] = useState<StylistAppointment[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadSchedule = useCallback(async () => {
    if (!branchId || !canRead) {
      setIsLoading(false);
      return;
    }
    setIsLoading(true);
    setErrorMsg(null);
    try {
      const [meRes, apptRes] = await Promise.all([
        apiFetch("/staff/me"),
        apiFetch(`/appointments?branch_id=${branchId}&limit=100`),
      ]);
      if (meRes.ok) {
        setStaffProfile(await meRes.json());
      }
      if (apptRes.ok) {
        const raw = await apptRes.json();
        const list: StylistAppointment[] = (Array.isArray(raw) ? raw : raw?.items || []).filter(
          (a: StylistAppointment) => a.status !== "expired"
        );
        setAppointments(list);
      }
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to load schedule.");
    } finally {
      setIsLoading(false);
    }
  }, [branchId, canRead, apiFetch]);

  useEffect(() => {
    loadSchedule();
  }, [loadSchedule]);

  useEffect(() => {
    if (!branchId || !canRead) return;
    let bc: BroadcastChannel | null = null;
    try {
      bc = new BroadcastChannel(APPT_SYNC_CHANNEL);
      bc.onmessage = () => loadSchedule();
    } catch {
      // Ignore
    }
    return () => bc?.close();
  }, [branchId, canRead, loadSchedule]);

  if (!canRead) {
    return (
      <PortalCard className="p-8 text-center space-y-2 border-amber-200 bg-amber-50/40">
        <Lock className="w-8 h-8 text-amber-600 mx-auto" />
        <h1 className="text-base font-bold text-foreground">Access Denied</h1>
        <p className="text-xs text-muted-foreground">Missing <code>appointments.read</code> permission.</p>
      </PortalCard>
    );
  }

  const todayISO = localDateISO(0);
  const upcomingAppts = appointments.filter(
    (a) =>
      appointmentDateISO(a.start_at) >= todayISO &&
      ["confirmed", "pending_payment", "checked_in", "in_service"].includes(a.status)
  );

  return (
    <div className="space-y-6">
      <PortalPageHeader
        title="My Schedule"
        description={`Weekly shifts, breaks, approved leaves, and upcoming bookings for ${activeBranch?.name || "your branch"}.`}
        badge={<PortalBadge variant="neutral">Read-Only Shift Rules</PortalBadge>}
        actions={
          <PortalButton variant="outline" onClick={loadSchedule} disabled={isLoading}>
            <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
            Refresh
          </PortalButton>
        }
      />

      {errorMsg && (
        <PortalCard className="p-4 border-rose-200 bg-rose-50 dark:border-rose-900 dark:bg-rose-950/30 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-xs text-rose-700 dark:text-rose-300">
            <AlertTriangle className="w-4 h-4 shrink-0" />
            <span>{errorMsg}</span>
          </div>
          <PortalButton variant="outline" onClick={loadSchedule}>Retry</PortalButton>
        </PortalCard>
      )}

      {isLoading ? (
        <div className="space-y-4">
          <PortalSkeletonCard />
          <PortalSkeletonCard />
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          {/* Weekly Working Hours & Breaks */}
          <PortalCard className="p-5 space-y-4">
            <h2 className="text-sm font-bold text-foreground flex items-center gap-2">
              <Clock className="w-4 h-4 text-primary" />
              Weekly Working Hours
            </h2>
            {!staffProfile?.schedules || staffProfile.schedules.length === 0 ? (
              <p className="text-xs text-muted-foreground">No shift schedule configured.</p>
            ) : (
              <div className="space-y-2 text-xs">
                {DAY_NAMES.map((dayName, weekdayIdx) => {
                  const dayEntries = staffProfile.schedules.filter((s) => s.weekday === weekdayIdx);
                  const workShifts = dayEntries.filter((s) => s.kind === "work");
                  const breakSlots = dayEntries.filter((s) => s.kind === "break");
                  return (
                    <div
                      key={dayName}
                      className="rounded-xl border border-border px-3 py-2 flex items-center justify-between gap-2"
                    >
                      <span className="font-semibold text-foreground">{dayName}</span>
                      {workShifts.length > 0 ? (
                        <div className="text-right">
                          <span className="font-medium text-foreground">
                            {workShifts.map((w) => `${w.start_time} – ${w.end_time}`).join(", ")}
                          </span>
                          {breakSlots.length > 0 && (
                            <p className="text-[10px] text-muted-foreground">
                              Break: {breakSlots.map((b) => `${b.start_time} – ${b.end_time}`).join(", ")}
                            </p>
                          )}
                        </div>
                      ) : (
                        <PortalBadge variant="neutral">Off</PortalBadge>
                      )}
                    </div>
                  );
                })}
              </div>
            )}

            <div className="pt-3 border-t border-border space-y-2">
              <h3 className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
                Approved & Pending Leave
              </h3>
              {!staffProfile?.leave_records || staffProfile.leave_records.length === 0 ? (
                <p className="text-xs text-muted-foreground">No leave records.</p>
              ) : (
                <div className="space-y-2 text-xs">
                  {staffProfile.leave_records.map((lv) => (
                    <div
                      key={lv.id}
                      className="rounded-xl border border-border px-3 py-2 flex items-center justify-between gap-2"
                    >
                      <div>
                        <p className="font-semibold text-foreground">
                          {fmtDate(lv.start_date)} – {fmtDate(lv.end_date)}
                        </p>
                        {lv.reason && <p className="text-[11px] text-muted-foreground">{lv.reason}</p>}
                      </div>
                      <PortalBadge variant={lv.status === "approved" ? "success" : "warning"}>
                        {lv.status}
                      </PortalBadge>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </PortalCard>

          {/* Upcoming Booked Time Slots */}
          <div className="lg:col-span-2 space-y-4">
            <PortalCard className="p-5 space-y-4">
              <h2 className="text-sm font-bold text-foreground flex items-center gap-2">
                <Calendar className="w-4 h-4 text-primary" />
                Upcoming Booked Slots ({upcomingAppts.length})
              </h2>
              {upcomingAppts.length === 0 ? (
                <p className="text-xs text-muted-foreground">No upcoming appointments scheduled.</p>
              ) : (
                <div className="space-y-2.5">
                  {upcomingAppts.map((a) => (
                    <div
                      key={a.id}
                      className="rounded-xl border border-border p-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs"
                    >
                      <div className="space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-bold text-primary">
                            {fmtDate(a.start_at)} · {fmtTime(a.start_at)} – {fmtTime(a.end_at)}
                          </span>
                          <PortalBadge variant={statusBadgeVariant(a.status)}>
                            {statusLabel(a.status)}
                          </PortalBadge>
                          <PortalBadge variant="neutral">{sourceLabel(a.source)}</PortalBadge>
                        </div>
                        <p className="font-semibold text-foreground">
                          {a.customer_name || "Guest"} — {a.primary_service_name || "Salon Service"} (
                          {totalDurationMin(a)} mins)
                        </p>
                      </div>
                      <Link href={`/appointments/${a.id}`}>
                        <PortalButton variant="outline">
                          Open
                          <ArrowRight className="w-3.5 h-3.5" />
                        </PortalButton>
                      </Link>
                    </div>
                  ))}
                </div>
              )}
            </PortalCard>
          </div>
        </div>
      )}
    </div>
  );
}
