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
  PortalStatCard,
  usePortalAuth,
} from "@salon360/portal-shared";
import {
  AlertTriangle,
  ArrowRight,
  Calendar,
  CheckCircle2,
  Clock,
  Lock,
  MapPin,
  RefreshCw,
  Search,
  UserCheck,
  Users,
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
  scheduled_start_at?: string;
  source?: string;
  status: string;
}

interface CustomerRow {
  id: string;
  full_name: string;
  phone: string;
  email?: string;
}

interface BranchSummary {
  active_branch_is_open_today: boolean;
  active_branch_today_hours?: string;
}

export default function ReceptionistDeskPage() {
  const { user, activeBranch, hasPermission, apiFetch } = usePortalAuth();
  const branchId = activeBranch?.id;

  const canReadAppts = hasPermission("appointments.read", branchId);
  const canWriteAppts = hasPermission("appointments.write", branchId);
  const canUpdateStatus = hasPermission("appointments.status", branchId);
  const canReadCustomers = hasPermission("customers.read", branchId);
  const canRecordPayments = hasPermission("payments.record", branchId);

  const [appointments, setAppointments] = useState<AppointmentRow[]>([]);
  const [customers, setCustomers] = useState<CustomerRow[]>([]);
  const [branchSummary, setBranchSummary] = useState<BranchSummary | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [isUpdating, setIsUpdating] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const loadDesk = useCallback(async () => {
    if (!branchId) {
      setIsLoading(false);
      return;
    }
    setIsLoading(true);
    setErrorMsg(null);
    try {
      const q = searchQuery.trim() ? `&search=${encodeURIComponent(searchQuery.trim())}` : "";
      const [sumRes, apptRes, custRes] = await Promise.all([
        apiFetch(`/dashboard/summary?branch_id=${branchId}`),
        canReadAppts ? apiFetch(`/appointments?branch_id=${branchId}&limit=30${q}`) : Promise.resolve(null),
        canReadCustomers ? apiFetch(`/customers?limit=8${q}`) : Promise.resolve(null),
      ]);

      if (sumRes.ok) setBranchSummary(await sumRes.json());
      if (apptRes) {
        if (!apptRes.ok) throw new Error(`Appointments returned status ${apptRes.status}`);
        const data = await apptRes.json();
        setAppointments(Array.isArray(data) ? data : data?.items || []);
      } else {
        setAppointments([]);
      }
      if (custRes && custRes.ok) {
        setCustomers(await custRes.json());
      } else {
        setCustomers([]);
      }
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to load front-desk data.");
    } finally {
      setIsLoading(false);
    }
  }, [branchId, canReadAppts, canReadCustomers, searchQuery, apiFetch]);

  useEffect(() => {
    loadDesk();
  }, [loadDesk]);

  const counts = useMemo(() => {
    return {
      confirmed: appointments.filter((a) => a.status === "confirmed").length,
      checkedIn: appointments.filter((a) => a.status === "checked_in").length,
      inService: appointments.filter((a) => a.status === "in_service").length,
      completed: appointments.filter((a) => a.status === "completed").length,
    };
  }, [appointments]);

  const transitionStatus = async (id: string, nextStatus: string) => {
    if (!canUpdateStatus) return;
    setIsUpdating(true);
    setStatusMsg(null);
    try {
      const res = await apiFetch(`/appointments/${id}/status`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status: nextStatus }),
      });
      if (res.ok) {
        setStatusMsg(`Appointment updated to ${nextStatus.replace("_", " ")}.`);
        await loadDesk();
      } else {
        const err = await res.json().catch(() => ({}));
        setErrorMsg(err?.error?.message || err?.detail || "Failed to update appointment status.");
      }
    } finally {
      setIsUpdating(false);
    }
  };

  if (!user) return null;

  return (
    <div className="space-y-6">
      <PortalPageHeader
        title="Front Desk Workspace"
        description={`Signed in as ${user.full_name} (${user.email})${
          branchSummary
            ? ` · ${branchSummary.active_branch_is_open_today ? "Open Today" : "Closed Today"} (${
                branchSummary.active_branch_today_hours || "Hours configured"
              })`
            : ""
        }`}
        badge={
          <div className="flex items-center gap-1.5">
            <PortalBadge variant="primary" hasDot>
              Receptionist
            </PortalBadge>
            {activeBranch && <PortalBadge variant="neutral">{activeBranch.name}</PortalBadge>}
          </div>
        }
        actions={
          <div className="flex items-center gap-2 flex-wrap w-full sm:w-auto">
            <div className="relative flex-1 sm:w-64 min-w-[200px]">
              <Search className="w-3.5 h-3.5 absolute left-3 top-3 text-muted-foreground" />
              <PortalInput
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search guest, phone, booking..."
                className="pl-8 py-2 text-xs"
              />
            </div>
            <PortalButton variant="outline" onClick={loadDesk} disabled={isLoading}>
              <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
              Refresh
            </PortalButton>
            {canWriteAppts && (
              <Link href="/appointments?new=walk_in">
                <PortalButton>
                  + Walk-in Booking
                </PortalButton>
              </Link>
            )}
          </div>
        }
      />

      {statusMsg && (
        <div className="p-3.5 rounded-xl bg-emerald-50 border border-emerald-200 text-xs font-medium text-emerald-800">
          {statusMsg}
        </div>
      )}

      {errorMsg && (
        <PortalCard className="p-4 border-rose-200 bg-rose-50 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-xs text-rose-800">
            <AlertTriangle className="w-4 h-4 shrink-0" />
            <span>{errorMsg}</span>
          </div>
          <PortalButton variant="outline" onClick={loadDesk}>
            Retry
          </PortalButton>
        </PortalCard>
      )}

      {/* Operational Summary Cards (gated by appointments.read) */}
      {isLoading ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          {[1, 2, 3, 4].map((n) => (
            <PortalSkeletonCard key={n} />
          ))}
        </div>
      ) : canReadAppts ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <PortalStatCard
            title="Confirmed"
            value={counts.confirmed}
            period="Ready for check-in"
            icon={<Calendar className="w-4 h-4" />}
          />
          <PortalStatCard
            title="Checked In"
            value={counts.checkedIn}
            period="Waiting in lounge"
            icon={<UserCheck className="w-4 h-4" />}
          />
          <PortalStatCard
            title="In Service"
            value={counts.inService}
            period="Currently on floor"
            icon={<Clock className="w-4 h-4" />}
          />
          <PortalStatCard
            title="Completed"
            value={counts.completed}
            trend="up"
            change="Done"
            period="Ready for checkout"
            icon={<CheckCircle2 className="w-4 h-4" />}
          />
        </div>
      ) : (
        <PortalCard className="p-5 flex items-center gap-3 border-amber-200 bg-amber-50/40">
          <Lock className="w-5 h-5 text-amber-600 shrink-0" />
          <div className="text-xs">
            <p className="font-bold text-foreground">Appointment Queue Restricted</p>
            <p className="text-muted-foreground">
              Your account does not currently hold <code>appointments.read</code> permission.
            </p>
          </div>
        </PortalCard>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Daily Appointment Queue */}
        <PortalCard className="lg:col-span-2 p-5 space-y-4">
          <div className="flex items-center justify-between border-b border-border pb-3">
            <div className="flex items-center gap-2">
              <MapPin className="w-4 h-4 text-primary" />
              <h2 className="text-sm font-bold text-foreground">
                Front-Desk Appointment Queue ({activeBranch?.name})
              </h2>
            </div>
            {canReadAppts && (
              <Link
                href="/appointments"
                className="text-xs font-semibold text-primary hover:underline flex items-center gap-1"
              >
                All Bookings <ArrowRight className="w-3.5 h-3.5" />
              </Link>
            )}
          </div>

          {!canReadAppts ? (
            <p className="text-xs text-muted-foreground py-6 text-center">
              Requires <code>appointments.read</code> permission.
            </p>
          ) : isLoading ? (
            <p className="text-xs text-muted-foreground py-8 text-center animate-pulse">
              Loading appointment queue...
            </p>
          ) : appointments.length === 0 ? (
            <p className="text-xs text-muted-foreground py-8 text-center">
              No appointments found for {activeBranch?.name}.
            </p>
          ) : (
            <div className="space-y-2.5">
              {appointments.slice(0, 10).map((appt) => (
                <div
                  key={appt.id}
                  className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-3.5 rounded-xl border border-border bg-muted/40 hover:bg-muted/70 hover:border-primary/30 transition-all text-xs"
                >
                  <div className="space-y-0.5">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="font-bold text-foreground">
                        {appt.customer_name || "Guest"}
                      </span>
                      {appt.booking_reference && (
                        <span className="font-mono text-[11px] text-muted-foreground">
                          {appt.booking_reference}
                        </span>
                      )}
                      <PortalBadge variant={appt.status === "completed" ? "success" : "primary"}>
                        {appt.status.replace("_", " ")}
                      </PortalBadge>
                      {appt.source && (
                        <PortalBadge variant="neutral">
                          {appt.source === "walk_in" ? "Walk-in" : appt.source.replace("_", " ")}
                        </PortalBadge>
                      )}
                    </div>
                    <p className="text-[11px] text-muted-foreground">
                      {appt.primary_service_name || appt.service_name || "Service"}
                      {(appt.primary_staff_name || appt.staff_name) ? ` · ${appt.primary_staff_name || appt.staff_name}` : ""}
                      {(appt.start_at || appt.scheduled_start_at)
                        ? ` · ${new Date((appt.start_at || appt.scheduled_start_at)!).toLocaleString()}`
                        : ""}
                    </p>
                  </div>

                  {canUpdateStatus && (
                    <div className="flex items-center gap-1.5 shrink-0">
                      {appt.status === "confirmed" && (
                        <PortalButton
                          variant="outline"
                          disabled={isUpdating}
                          onClick={() => transitionStatus(appt.id, "checked_in")}
                        >
                          Check In
                        </PortalButton>
                      )}
                      {appt.status === "checked_in" && (
                        <PortalButton
                          variant="outline"
                          disabled={isUpdating}
                          onClick={() => transitionStatus(appt.id, "in_service")}
                        >
                          Start
                        </PortalButton>
                      )}
                      {appt.status === "in_service" && (
                        <PortalButton
                          disabled={isUpdating}
                          onClick={() => transitionStatus(appt.id, "completed")}
                        >
                          Complete
                        </PortalButton>
                      )}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </PortalCard>

        {/* Customer Lookup & Counter Links */}
        <div className="space-y-4">
          <PortalCard className="p-5 space-y-3">
            <div className="flex items-center justify-between border-b border-slate-100 pb-2.5">
              <div className="flex items-center gap-2">
                <Users className="w-4 h-4 text-rose-600" />
                <h2 className="text-sm font-bold text-slate-900">Customer Lookup</h2>
              </div>
              {canReadCustomers && (
                <Link href="/customers" className="text-xs font-semibold text-rose-600 hover:underline">
                  View All
                </Link>
              )}
            </div>

            {!canReadCustomers ? (
              <p className="text-xs text-slate-500">
                Requires <code>customers.read</code> permission.
              </p>
            ) : customers.length === 0 ? (
              <p className="text-xs text-slate-500">No matching customers.</p>
            ) : (
              <div className="space-y-2">
                {customers.map((c) => (
                  <div
                    key={c.id}
                    className="p-2.5 rounded-xl border border-slate-200 bg-slate-50/50 text-xs"
                  >
                    <p className="font-bold text-slate-900">{c.full_name}</p>
                    <p className="text-[11px] text-slate-500">{c.phone}</p>
                  </div>
                ))}
              </div>
            )}
          </PortalCard>

          {canRecordPayments && (
            <PortalCard className="p-4 flex items-center justify-between">
              <div className="text-xs">
                <p className="font-bold text-slate-900">Counter Billing</p>
                <p className="text-[11px] text-slate-500">Collect deposits &amp; settle invoices</p>
              </div>
              <Link
                href="/payments"
                className="text-xs font-semibold text-rose-600 hover:underline flex items-center gap-1"
              >
                Open <ArrowRight className="w-3.5 h-3.5" />
              </Link>
            </PortalCard>
          )}
        </div>
      </div>
    </div>
  );
}
