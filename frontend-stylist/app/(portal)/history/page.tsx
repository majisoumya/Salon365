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
  ChevronLeft,
  ChevronRight,
  History,
  Lock,
  RefreshCw,
  Search,
} from "lucide-react";
import {
  appointmentDateISO,
  fmtDate,
  fmtDateTime,
  fmtInr,
  fmtTime,
  paymentSummaryBadge,
  statusBadgeVariant,
  statusLabel,
  StylistAppointment,
  totalDurationMin,
} from "@/lib/stylist-types";

const PAGE_SIZE = 15;

export default function StylistHistoryPage() {
  const { activeBranch, hasPermission, apiFetch } = usePortalAuth();
  const branchId = activeBranch?.id;
  const canRead = hasPermission("appointments.read", branchId);
  const canViewPayments = hasPermission("payments.read", branchId);

  const [appointments, setAppointments] = useState<StylistAppointment[]>([]);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [fromDate, setFromDate] = useState("");
  const [toDate, setToDate] = useState("");
  const [page, setPage] = useState(0);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadHistory = useCallback(async () => {
    if (!branchId || !canRead) {
      setIsLoading(false);
      return;
    }
    setIsLoading(true);
    setErrorMsg(null);
    try {
      const res = await apiFetch(`/appointments?branch_id=${branchId}&limit=200`);
      if (!res.ok) throw new Error(`Failed to load history (${res.status})`);
      const raw = await res.json();
      const list: StylistAppointment[] = (Array.isArray(raw) ? raw : raw?.items || []).filter(
        (a: StylistAppointment) => a.status !== "expired"
      );
      list.sort((a, b) => new Date(b.start_at).getTime() - new Date(a.start_at).getTime());
      setAppointments(list);
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to load appointment history.");
    } finally {
      setIsLoading(false);
    }
  }, [branchId, canRead, apiFetch]);

  useEffect(() => {
    loadHistory();
  }, [loadHistory]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return appointments.filter((a) => {
      if (statusFilter !== "all" && a.status !== statusFilter) return false;
      const d = appointmentDateISO(a.start_at);
      if (fromDate && d < fromDate) return false;
      if (toDate && d > toDate) return false;
      if (q) {
        const hay = `${a.customer_name || ""} ${a.primary_service_name || ""} ${a.id}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [appointments, statusFilter, fromDate, toDate, search]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const paginated = filtered.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE);

  if (!canRead) {
    return (
      <PortalCard className="p-8 text-center space-y-2 border-amber-200 bg-amber-50/40">
        <Lock className="w-8 h-8 text-amber-600 mx-auto" />
        <h1 className="text-base font-bold text-foreground">Access Denied</h1>
        <p className="text-xs text-muted-foreground">Missing <code>appointments.read</code> permission.</p>
      </PortalCard>
    );
  }

  return (
    <div className="space-y-6">
      <PortalPageHeader
        title="Appointment History"
        description="Your personal service history (scoped strictly to appointments assigned to you)."
        actions={
          <PortalButton variant="outline" onClick={loadHistory} disabled={isLoading}>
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
          <PortalButton variant="outline" onClick={loadHistory}>Retry</PortalButton>
        </PortalCard>
      )}

      <PortalCard className="p-4 space-y-4">
        <div className="grid grid-cols-1 md:grid-cols-12 gap-3 items-center">
          <div className="md:col-span-4 relative">
            <Search className="w-4 h-4 text-muted-foreground absolute left-3 top-2.5" />
            <PortalInput
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(0);
              }}
              placeholder="Search customer, service, or ID..."
              className="pl-9 text-xs"
            />
          </div>
          <div className="md:col-span-3">
            <select
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setPage(0);
              }}
              aria-label="Filter history status"
              className="w-full rounded-xl border border-border bg-background px-3 py-2 text-xs text-foreground"
            >
              <option value="all">All Statuses</option>
              <option value="completed">Completed</option>
              <option value="confirmed">Confirmed</option>
              <option value="checked_in">Checked In</option>
              <option value="in_service">In Progress</option>
              <option value="cancelled">Cancelled</option>
              <option value="no_show">No Show</option>
            </select>
          </div>
          <div className="md:col-span-5 flex items-center gap-2">
            <PortalInput
              type="date"
              value={fromDate}
              onChange={(e) => {
                setFromDate(e.target.value);
                setPage(0);
              }}
              className="text-xs"
              aria-label="From date"
            />
            <span className="text-xs text-muted-foreground">to</span>
            <PortalInput
              type="date"
              value={toDate}
              onChange={(e) => {
                setToDate(e.target.value);
                setPage(0);
              }}
              className="text-xs"
              aria-label="To date"
            />
          </div>
        </div>

        {isLoading ? (
          <div className="space-y-2">
            <PortalSkeletonCard />
            <PortalSkeletonCard />
          </div>
        ) : paginated.length === 0 ? (
          <div className="py-10 text-center space-y-2">
            <History className="w-8 h-8 text-muted-foreground mx-auto opacity-60" />
            <p className="text-sm font-semibold text-foreground">No historical appointments found</p>
          </div>
        ) : (
          <>
            <div className="overflow-x-auto rounded-xl border border-border">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-border bg-muted/40 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                    <th className="py-3 px-4">Customer</th>
                    <th className="py-3 px-4">Service</th>
                    <th className="py-3 px-4">Date & Time</th>
                    <th className="py-3 px-4">Duration</th>
                    <th className="py-3 px-4">Status</th>
                    <th className="py-3 px-4">Payment</th>
                    <th className="py-3 px-4">Updated</th>
                    <th className="py-3 px-4 text-right">Details</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border text-xs">
                  {paginated.map((a) => {
                    const payBadge = paymentSummaryBadge(a);
                    return (
                      <tr key={a.id} className="hover:bg-muted/30">
                        <td className="py-3 px-4 font-semibold text-foreground">
                          {a.customer_name || "Guest"}
                        </td>
                        <td className="py-3 px-4 text-foreground">
                          {a.primary_service_name || "Salon Service"}
                        </td>
                        <td className="py-3 px-4 text-muted-foreground">
                          {fmtDate(a.start_at)} · {fmtTime(a.start_at)}
                        </td>
                        <td className="py-3 px-4 text-muted-foreground">
                          {totalDurationMin(a)} mins
                        </td>
                        <td className="py-3 px-4">
                          <PortalBadge variant={statusBadgeVariant(a.status)}>
                            {statusLabel(a.status)}
                          </PortalBadge>
                        </td>
                        <td className="py-3 px-4">
                          {canViewPayments ? (
                            <PortalBadge variant={payBadge.variant}>
                              {payBadge.label} ({fmtInr(a.grand_total)})
                            </PortalBadge>
                          ) : (
                            <PortalBadge variant={payBadge.variant}>{payBadge.label}</PortalBadge>
                          )}
                        </td>
                        <td className="py-3 px-4 text-muted-foreground">
                          {fmtDateTime(a.updated_at)}
                        </td>
                        <td className="py-3 px-4 text-right">
                          <Link href={`/appointments/${a.id}`}>
                            <PortalButton variant="outline">
                              View
                              <ArrowRight className="w-3 h-3" />
                            </PortalButton>
                          </Link>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            <div className="flex items-center justify-between text-xs text-muted-foreground pt-2">
              <span>
                Showing {page * PAGE_SIZE + 1}–{Math.min((page + 1) * PAGE_SIZE, filtered.length)} of{" "}
                {filtered.length}
              </span>
              <div className="flex items-center gap-2">
                <PortalButton
                  variant="outline"
                  onClick={() => setPage((p) => Math.max(0, p - 1))}
                  disabled={page === 0}
                >
                  <ChevronLeft className="w-3.5 h-3.5" />
                  Prev
                </PortalButton>
                <span>
                  Page {page + 1} / {totalPages}
                </span>
                <PortalButton
                  variant="outline"
                  onClick={() => setPage((p) => (p + 1 < totalPages ? p + 1 : p))}
                  disabled={page + 1 >= totalPages}
                >
                  Next
                  <ChevronRight className="w-3.5 h-3.5" />
                </PortalButton>
              </div>
            </div>
          </>
        )}
      </PortalCard>
    </div>
  );
}
