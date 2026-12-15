"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { ConfirmModal } from "@/components/confirm-modal";
import {
  PortalBadge,
  PortalButton,
  PortalCard,
  PortalInput,
  usePortalAuth,
} from "@salon360/portal-shared";
import {
  AlertTriangle,
  Calendar,
  ChevronLeft,
  ChevronRight,
  Clock,
  Lock,
  Mail,
  Phone,
  Plus,
  RefreshCw,
  Save,
  Scissors,
  Search,
  ShieldCheck,
  UserCheck,
  Users,
} from "lucide-react";

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const PAGE_SIZE = 12;

interface ScheduleSlot {
  id?: string;
  weekday: number;
  start_time: string;
  end_time: string;
  kind: "work" | "break";
}

interface LeaveRecord {
  id: string;
  start_time: string;
  end_time: string;
  reason: string;
  status: string;
}

interface StaffDirectoryItem {
  entry_id: string;
  staff_id?: string | null;
  user_id?: string | null;
  organization_id: string;
  branch_id?: string | null;
  branch_name?: string | null;
  role: "stylist" | "receptionist" | "branch_manager" | "owner";
  display_name: string;
  email?: string | null;
  phone?: string | null;
  designation: string;
  is_bookable: boolean;
  account_is_active?: boolean | null;
  employment_is_active: boolean;
  services_count: number;
  schedules: ScheduleSlot[];
  leave_records: LeaveRecord[];
}

interface StaffDirectoryResponse {
  items: StaffDirectoryItem[];
  total: number;
  counts_by_role: {
    all?: number;
    stylist?: number;
    receptionist?: number;
  };
}

interface AssignedServiceItem {
  branch_service_id: string;
  service_name: string;
  effective_duration_min: number;
}

export default function BranchStaffPage() {
  const { activeBranch, hasPermission, apiFetch } = usePortalAuth();
  const branchId = activeBranch?.id;
  const canManage = hasPermission("staff.manage", branchId);

  const [roleFilter, setRoleFilter] = useState<"all" | "stylist" | "receptionist">("all");
  const [accountFilter, setAccountFilter] = useState<"all" | "active" | "inactive">("all");
  const [searchInput, setSearchInput] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [page, setPage] = useState(0);
  const [viewMode, setViewMode] = useState<"manage" | "schedules">("manage");

  const [items, setItems] = useState<StaffDirectoryItem[]>([]);
  const [total, setTotal] = useState(0);
  const [countsByRole, setCountsByRole] = useState({ all: 0, stylist: 0, receptionist: 0 });
  const [selected, setSelected] = useState<StaffDirectoryItem | null>(null);
  const [schedules, setSchedules] = useState<ScheduleSlot[]>([]);
  const [leaves, setLeaves] = useState<LeaveRecord[]>([]);
  const [stylistServices, setStylistServices] = useState<AssignedServiceItem[]>([]);

  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ type: "success" | "error"; text: string } | null>(null);
  const [confirmDeactivate, setConfirmDeactivate] = useState<StaffDirectoryItem | null>(null);

  // Add stylist profile form
  const [showAdd, setShowAdd] = useState(false);
  const [newName, setNewName] = useState("");
  const [newRole, setNewRole] = useState("Senior Stylist");
  const [newPhone, setNewPhone] = useState("");

  // Add leave form
  const [leaveStart, setLeaveStart] = useState("");
  const [leaveEnd, setLeaveEnd] = useState("");
  const [leaveReason, setLeaveReason] = useState("");

  useEffect(() => {
    const t = setTimeout(() => {
      setDebouncedSearch(searchInput.trim());
      setPage(0);
    }, 250);
    return () => clearTimeout(t);
  }, [searchInput]);

  const loadDirectory = useCallback(async () => {
    if (!branchId || !canManage) {
      setIsLoading(false);
      return;
    }
    setIsLoading(true);
    setErrorMsg(null);
    try {
      const params = new URLSearchParams();
      params.set("branch_id", branchId);
      if (roleFilter !== "all") params.set("role", roleFilter);
      if (accountFilter !== "all") params.set("account_status", accountFilter);
      if (debouncedSearch) params.set("search", debouncedSearch);
      params.set("limit", String(PAGE_SIZE));
      params.set("offset", String(page * PAGE_SIZE));

      const res = await apiFetch(`/staff/directory?${params.toString()}`);
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err?.error?.message || err?.detail || `Failed to load staff (${res.status})`);
      }
      const data: StaffDirectoryResponse = await res.json();
      setItems(data.items || []);
      setTotal(data.total || 0);
      setCountsByRole({
        all: data.counts_by_role?.all ?? 0,
        stylist: data.counts_by_role?.stylist ?? 0,
        receptionist: data.counts_by_role?.receptionist ?? 0,
      });

      setSelected((prev) => {
        if (!data.items || data.items.length === 0) return null;
        if (prev) {
          const match = data.items.find((x) => x.entry_id === prev.entry_id);
          if (match) return match;
        }
        return data.items[0];
      });
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to load branch staff directory.");
    } finally {
      setIsLoading(false);
    }
  }, [branchId, canManage, roleFilter, accountFilter, debouncedSearch, page, apiFetch]);

  const loadSelectedDetail = useCallback(
    async (entry: StaffDirectoryItem | null) => {
      if (!entry || !canManage) {
        setSchedules([]);
        setLeaves([]);
        setStylistServices([]);
        return;
      }

      if (!entry.staff_id) {
        setSchedules(
          (entry.schedules || []).map((x) => ({
            weekday: x.weekday,
            start_time: String(x.start_time).slice(0, 5),
            end_time: String(x.end_time).slice(0, 5),
            kind: x.kind || "work",
          }))
        );
        setLeaves(entry.leave_records || []);
        setStylistServices([]);
        return;
      }

      const [sRes, lRes, svcRes] = await Promise.all([
        apiFetch(`/staff/${entry.staff_id}/schedule`),
        apiFetch(`/staff/${entry.staff_id}/leave`),
        entry.role === "stylist" ? apiFetch(`/staff/${entry.staff_id}/services`) : Promise.resolve(null),
      ]);

      if (sRes.ok) {
        const sData = await sRes.json();
        setSchedules(
          Array.isArray(sData)
            ? sData.map((x: any) => ({
                weekday: x.weekday,
                start_time: String(x.start_time).slice(0, 5),
                end_time: String(x.end_time).slice(0, 5),
                kind: x.kind || "work",
              }))
            : []
        );
      }
      if (lRes.ok) setLeaves(await lRes.json());
      if (svcRes && svcRes.ok) {
        setStylistServices(await svcRes.json());
      } else {
        setStylistServices([]);
      }
    },
    [canManage, apiFetch]
  );

  useEffect(() => {
    loadDirectory();
  }, [loadDirectory]);

  useEffect(() => {
    loadSelectedDetail(selected);
  }, [selected, loadSelectedDetail]);

  if (!canManage) {
    return (
      <PortalCard className="p-8 text-center space-y-2 border-amber-200 bg-amber-50/40">
        <Lock className="w-8 h-8 text-amber-600 mx-auto" />
        <h1 className="text-base font-bold text-slate-900">Access Denied</h1>
        <p className="text-xs text-slate-600">
          Missing <code>staff.manage</code> permission for {activeBranch?.name || "this branch"}.
        </p>
      </PortalCard>
    );
  }

  const ensureStaffId = async (entry: StaffDirectoryItem): Promise<string | null> => {
    if (entry.staff_id) return entry.staff_id;
    if (!entry.user_id || !branchId) return null;
    const res = await apiFetch("/staff/ensure-profile", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ user_id: entry.user_id, branch_id: branchId }),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      setMsg({ type: "error", text: err?.error?.message || err?.detail || "Could not initialize shift profile." });
      return null;
    }
    const created = await res.json();
    return created.id;
  };

  const handleCreateStaff = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!branchId || !newName.trim()) return;
    setIsSaving(true);
    setMsg(null);
    try {
      const res = await apiFetch(`/branches/${branchId}/staff`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          branch_id: branchId,
          display_name: newName.trim(),
          designation: newRole.trim(),
          phone: newPhone.trim() || undefined,
          is_bookable: true,
          is_active: true,
        }),
      });
      if (res.ok) {
        setNewName("");
        setNewPhone("");
        setShowAdd(false);
        await loadDirectory();
        setMsg({ type: "success", text: "Stylist profile created in branch." });
      } else {
        const err = await res.json().catch(() => ({}));
        setMsg({ type: "error", text: err?.error?.message || err?.detail || "Failed to create staff." });
      }
    } finally {
      setIsSaving(false);
    }
  };

  const toggleStaffActive = async (member: StaffDirectoryItem) => {
    setIsSaving(true);
    setMsg(null);
    try {
      const staffId = await ensureStaffId(member);
      if (!staffId) return;
      const res = await apiFetch(`/staff/${staffId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ is_active: !member.employment_is_active }),
      });
      if (res.ok) {
        await loadDirectory();
        setMsg({
          type: "success",
          text: `${member.display_name} is now ${!member.employment_is_active ? "active" : "inactive"}.`,
        });
      } else {
        const err = await res.json().catch(() => ({}));
        setMsg({ type: "error", text: err?.error?.message || err?.detail || "Failed to update status." });
      }
    } finally {
      setIsSaving(false);
    }
  };

  const handleSaveSchedule = async () => {
    if (!selected) return;
    setIsSaving(true);
    setMsg(null);
    try {
      const staffId = await ensureStaffId(selected);
      if (!staffId) return;
      const res = await apiFetch(`/staff/${staffId}/schedule`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ schedules }),
      });
      if (res.ok) {
        await loadDirectory();
        setMsg({
          type: "success",
          text: `${selected.role === "receptionist" ? "Front-desk shifts" : "Schedule"} saved for ${selected.display_name}.`,
        });
      } else {
        const err = await res.json().catch(() => ({}));
        setMsg({ type: "error", text: err?.error?.message || err?.detail || "Failed to save schedule." });
      }
    } finally {
      setIsSaving(false);
    }
  };

  const handleCreateLeave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selected || !leaveStart || !leaveEnd || !leaveReason.trim()) return;
    setIsSaving(true);
    setMsg(null);
    try {
      const staffId = await ensureStaffId(selected);
      if (!staffId) return;
      const res = await apiFetch(`/staff/${staffId}/leave`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          start_time: new Date(leaveStart).toISOString(),
          end_time: new Date(leaveEnd).toISOString(),
          reason: leaveReason.trim(),
        }),
      });
      if (res.ok) {
        setLeaveStart("");
        setLeaveEnd("");
        setLeaveReason("");
        await loadDirectory();
        setMsg({ type: "success", text: "Leave recorded and synced." });
      } else {
        const err = await res.json().catch(() => ({}));
        setMsg({ type: "error", text: err?.error?.message || err?.detail || "Failed to add leave." });
      }
    } finally {
      setIsSaving(false);
    }
  };

  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-4 border-b border-slate-200">
        <div>
          <div className="flex items-center gap-2 flex-wrap">
            <h1 className="text-xl font-bold text-slate-900">Branch Staff, Shifts &amp; Leave</h1>
            <PortalBadge variant="primary">{activeBranch?.name}</PortalBadge>
          </div>
          <p className="text-xs text-slate-500 mt-0.5">
            Manage Stylists and Receptionists assigned to your branch, their working hours, breaks, and leave.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-lg border border-slate-200 bg-slate-50 p-0.5">
            <button
              type="button"
              onClick={() => setViewMode("manage")}
              className={`px-3 py-1 text-xs font-semibold rounded-md cursor-pointer ${
                viewMode === "manage" ? "bg-white text-slate-900 shadow-xs" : "text-slate-600"
              }`}
            >
              Staff Directory
            </button>
            <button
              type="button"
              onClick={() => setViewMode("schedules")}
              className={`px-3 py-1 text-xs font-semibold rounded-md cursor-pointer ${
                viewMode === "schedules" ? "bg-white text-slate-900 shadow-xs" : "text-slate-600"
              }`}
            >
              Schedule Overview
            </button>
          </div>
          <PortalButton variant="outline" onClick={loadDirectory} disabled={isLoading}>
            <RefreshCw className={`w-3.5 h-3.5 mr-1.5 ${isLoading ? "animate-spin" : ""}`} />
            Refresh
          </PortalButton>
          <PortalButton onClick={() => setShowAdd((p) => !p)}>
            <Plus className="w-3.5 h-3.5 mr-1.5" />
            Add Stylist Profile
          </PortalButton>
        </div>
      </div>

      {/* Role Filter Tabs + Search & Account Status */}
      <PortalCard className="p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-1.5">
            {(
              [
                ["all", "All Staff", countsByRole.all],
                ["stylist", "Stylists", countsByRole.stylist],
                ["receptionist", "Receptionists", countsByRole.receptionist],
              ] as const
            ).map(([key, label, count]) => (
              <button
                key={key}
                type="button"
                onClick={() => {
                  setRoleFilter(key);
                  setPage(0);
                }}
                className={`px-3 py-1.5 rounded-lg text-xs font-semibold border transition-colors cursor-pointer ${
                  roleFilter === key
                    ? "bg-primary text-primary-foreground border-primary"
                    : "bg-slate-50 text-slate-600 border-slate-200 hover:bg-slate-100"
                }`}
              >
                {label} ({count})
              </button>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="relative w-64">
              <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-2.5" />
              <PortalInput
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value)}
                placeholder="Search name, email, or phone..."
                className="pl-8 text-xs"
              />
            </div>
            <select
              value={accountFilter}
              onChange={(e: any) => {
                setAccountFilter(e.target.value);
                setPage(0);
              }}
              aria-label="Filter by account status"
              className="rounded-lg border border-slate-200 bg-white px-2.5 py-2 text-xs text-slate-700"
            >
              <option value="all">All Accounts</option>
              <option value="active">Active Only</option>
              <option value="inactive">Inactive Only</option>
            </select>
          </div>
        </div>
      </PortalCard>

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

      {errorMsg && (
        <PortalCard className="p-4 border-rose-200 bg-rose-50 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-xs text-rose-800">
            <AlertTriangle className="w-4 h-4 shrink-0" />
            <span>{errorMsg}</span>
          </div>
          <PortalButton variant="outline" onClick={loadDirectory}>Retry</PortalButton>
        </PortalCard>
      )}

      {showAdd && (
        <PortalCard className="p-5">
          <form onSubmit={handleCreateStaff} className="grid grid-cols-1 sm:grid-cols-4 gap-3 items-end">
            <div className="space-y-1">
              <label className="text-xs font-semibold text-slate-700">Display Name</label>
              <PortalInput required value={newName} onChange={(e) => setNewName(e.target.value)} />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-semibold text-slate-700">Designation</label>
              <PortalInput value={newRole} onChange={(e) => setNewRole(e.target.value)} />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-semibold text-slate-700">Phone</label>
              <PortalInput value={newPhone} onChange={(e) => setNewPhone(e.target.value)} />
            </div>
            <PortalButton type="submit" disabled={isSaving}>
              Create Profile
            </PortalButton>
          </form>
        </PortalCard>
      )}

      {viewMode === "schedules" ? (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {items.length === 0 ? (
            <PortalCard className="p-8 text-center text-xs text-slate-500 lg:col-span-2">
              No staff members match your current filter.
            </PortalCard>
          ) : (
            items.map((m) => (
              <PortalCard key={m.entry_id} className="p-4 space-y-3 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="font-bold text-sm text-slate-900">{m.display_name}</span>
                      <PortalBadge variant={m.role === "receptionist" ? "primary" : "success"}>
                        {m.role === "receptionist" ? "Receptionist" : "Stylist"}
                      </PortalBadge>
                    </div>
                    <p className="text-[11px] text-slate-500 mt-0.5">
                      {m.role === "stylist"
                        ? `Client-bookable · ${m.services_count} service(s)`
                        : "Front-desk shifts (Non-bookable)"}
                    </p>
                  </div>
                  <PortalButton
                    variant="outline"
                    onClick={() => {
                      setSelected(m);
                      setViewMode("manage");
                    }}
                  >
                    Edit {m.role === "receptionist" ? "Shifts" : "Schedule"}
                  </PortalButton>
                </div>

                <div className="grid grid-cols-2 gap-1.5">
                  {WEEKDAYS.map((day, idx) => {
                    const works = (m.schedules || []).filter((s) => s.weekday === idx && s.kind === "work");
                    const brks = (m.schedules || []).filter((s) => s.weekday === idx && s.kind === "break");
                    return (
                      <div key={day} className="rounded-lg border border-slate-200 px-2.5 py-1.5 flex justify-between">
                        <span className="font-semibold text-slate-700">{day}</span>
                        {works.length > 0 ? (
                          <div className="text-right">
                            <span className="text-slate-900 font-medium">
                              {works.map((w) => `${w.start_time}-${w.end_time}`).join(", ")}
                            </span>
                            {brks.length > 0 && (
                              <span className="block text-[10px] text-slate-400">
                                Brk {brks.map((b) => `${b.start_time}-${b.end_time}`).join(", ")}
                              </span>
                            )}
                          </div>
                        ) : (
                          <span className="text-slate-400">Off</span>
                        )}
                      </div>
                    );
                  })}
                </div>
              </PortalCard>
            ))
          )}
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          {/* Left: Branch Staff Roster */}
          <PortalCard className="p-4 space-y-3">
            <h2 className="text-xs font-bold uppercase tracking-wider text-slate-500 flex items-center gap-1.5">
              <Users className="w-3.5 h-3.5" /> Branch Staff ({total})
            </h2>
            {isLoading ? (
              <p className="text-xs text-slate-500 py-6 text-center">Loading staff...</p>
            ) : items.length === 0 ? (
              <p className="text-xs text-slate-500 py-6 text-center">No staff members found.</p>
            ) : (
              <div className="space-y-1.5">
                {items.map((m) => (
                  <button
                    key={m.entry_id}
                    type="button"
                    onClick={() => setSelected(m)}
                    className={`w-full text-left p-3 rounded-xl border text-xs transition-all space-y-1 cursor-pointer ${
                      selected?.entry_id === m.entry_id
                        ? "bg-rose-50 border-rose-300"
                        : "bg-white hover:bg-slate-50 border-slate-200"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2 min-w-0">
                        <span className="w-6 h-6 rounded-full bg-rose-100 text-rose-700 font-bold text-[11px] flex items-center justify-center shrink-0">
                          {m.display_name.charAt(0).toUpperCase()}
                        </span>
                        <span className="font-bold text-slate-900 truncate">{m.display_name}</span>
                      </div>
                      <PortalBadge variant={m.role === "receptionist" ? "primary" : "success"}>
                        {m.role === "receptionist" ? "Receptionist" : "Stylist"}
                      </PortalBadge>
                    </div>
                    <div className="text-[11px] text-slate-500 flex items-center justify-between gap-2">
                      <span className="truncate">{m.email || m.designation}</span>
                      <span className={m.account_is_active === false ? "text-rose-600 font-medium" : "text-emerald-600 font-medium"}>
                        {m.account_is_active === false ? "Inactive" : "Active"}
                      </span>
                    </div>
                  </button>
                ))}
              </div>
            )}

            {total > PAGE_SIZE && (
              <div className="flex items-center justify-between pt-2 border-t border-slate-100 text-xs">
                <PortalButton
                  variant="outline"
                  disabled={page === 0}
                  onClick={() => setPage((p) => Math.max(0, p - 1))}
                >
                  <ChevronLeft className="w-3.5 h-3.5" />
                </PortalButton>
                <span className="text-slate-500">
                  Page {page + 1} / {totalPages}
                </span>
                <PortalButton
                  variant="outline"
                  disabled={(page + 1) * PAGE_SIZE >= total}
                  onClick={() => setPage((p) => p + 1)}
                >
                  <ChevronRight className="w-3.5 h-3.5" />
                </PortalButton>
              </div>
            )}
          </PortalCard>

          {/* Right: Role-Specific Profile & Schedule Editor */}
          <div className="lg:col-span-2 space-y-6">
            {!selected ? (
              <PortalCard className="p-8 text-center text-xs text-slate-500">
                Select a Stylist or Receptionist to view their details, shifts, and leave records.
              </PortalCard>
            ) : (
              <>
                <PortalCard className="p-5 space-y-4">
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                    <div>
                      <div className="flex items-center gap-2 flex-wrap">
                        <h3 className="font-bold text-base text-slate-900">{selected.display_name}</h3>
                        <PortalBadge variant={selected.role === "receptionist" ? "primary" : "success"}>
                          {selected.role === "receptionist" ? "Receptionist" : "Stylist"}
                        </PortalBadge>
                        {selected.role === "stylist" ? (
                          <PortalBadge variant={selected.is_bookable ? "success" : "neutral"}>
                            <UserCheck className="w-3 h-3 mr-1" />
                            {selected.is_bookable ? "Client-Bookable" : "Off-Calendar"}
                          </PortalBadge>
                        ) : (
                          <PortalBadge variant="neutral">Front Desk (Non-Bookable)</PortalBadge>
                        )}
                      </div>
                      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-500 mt-1">
                        {selected.email && (
                          <span className="flex items-center gap-1">
                            <Mail className="w-3 h-3" /> {selected.email}
                          </span>
                        )}
                        {selected.phone && (
                          <span className="flex items-center gap-1">
                            <Phone className="w-3 h-3" /> {selected.phone}
                          </span>
                        )}
                        <span>Branch: {selected.branch_name || activeBranch?.name}</span>
                      </div>
                    </div>

                    <div className="flex items-center gap-2">
                      {selected.role === "stylist" && (
                        <Link href="/appointments">
                          <PortalButton variant="outline">
                            <Calendar className="w-3.5 h-3.5 mr-1" />
                            Appointments
                          </PortalButton>
                        </Link>
                      )}
                      {selected.staff_id && (
                        <PortalButton
                          variant="outline"
                          disabled={isSaving}
                          onClick={() => setConfirmDeactivate(selected)}
                        >
                          {selected.employment_is_active ? "Deactivate" : "Reactivate"}
                        </PortalButton>
                      )}
                    </div>
                  </div>

                  {/* Role-specific info block */}
                  {selected.role === "stylist" ? (
                    <div className="rounded-xl bg-slate-50 border border-slate-200 p-3 text-xs space-y-1.5">
                      <div className="font-semibold text-slate-800 flex items-center gap-1.5">
                        <Scissors className="w-3.5 h-3.5 text-rose-600" />
                        Assigned Services ({stylistServices.length})
                      </div>
                      {stylistServices.length === 0 ? (
                        <p className="text-slate-500">No services assigned to this stylist yet.</p>
                      ) : (
                        <div className="flex flex-wrap gap-1.5">
                          {stylistServices.map((s) => (
                            <PortalBadge key={s.branch_service_id} variant="neutral">
                              {s.service_name} ({s.effective_duration_min}m)
                            </PortalBadge>
                          ))}
                        </div>
                      )}
                    </div>
                  ) : (
                    <div className="rounded-xl bg-sky-50/60 border border-sky-200 p-3 text-xs space-y-1">
                      <div className="font-semibold text-sky-900 flex items-center gap-1.5">
                        <ShieldCheck className="w-3.5 h-3.5 text-sky-600" />
                        Front-Desk Receptionist Role &amp; Access
                      </div>
                      <p className="text-sky-800">
                        Permissions are controlled centrally by the Salon Owner (appointments, check-in, customer lookup, read-only wallets). Working hours below define front-desk shifts only and do not expose client booking slots.
                      </p>
                    </div>
                  )}

                  {/* Shift & Break Editor */}
                  <div className="flex items-center justify-between pt-2 border-t border-slate-100">
                    <h4 className="font-bold text-xs uppercase tracking-wider text-slate-500 flex items-center gap-1.5">
                      <Clock className="w-3.5 h-3.5" />
                      {selected.role === "receptionist" ? "Front-Desk Shifts & Breaks" : "Weekly Working Hours & Breaks"}
                    </h4>
                    <PortalButton onClick={handleSaveSchedule} disabled={isSaving}>
                      <Save className="w-3.5 h-3.5 mr-1.5" />
                      Save {selected.role === "receptionist" ? "Shifts" : "Schedule"}
                    </PortalButton>
                  </div>

                  <div className="space-y-2 text-xs">
                    {WEEKDAYS.map((day, idx) => {
                      const work = schedules.find((s) => s.weekday === idx && s.kind === "work");
                      const brk = schedules.find((s) => s.weekday === idx && s.kind === "break");
                      return (
                        <div
                          key={day}
                          className="p-2.5 rounded-xl bg-slate-50 border border-slate-200 flex flex-wrap items-center gap-3"
                        >
                          <span className="w-10 font-bold text-slate-700">{day}</span>
                          {work ? (
                            <>
                              <PortalInput
                                type="time"
                                className="w-28 py-1"
                                value={work.start_time}
                                onChange={(e) =>
                                  setSchedules((prev) =>
                                    prev.map((s) =>
                                      s.weekday === idx && s.kind === "work"
                                        ? { ...s, start_time: e.target.value }
                                        : s
                                    )
                                  )
                                }
                              />
                              <span>to</span>
                              <PortalInput
                                type="time"
                                className="w-28 py-1"
                                value={work.end_time}
                                onChange={(e) =>
                                  setSchedules((prev) =>
                                    prev.map((s) =>
                                      s.weekday === idx && s.kind === "work"
                                        ? { ...s, end_time: e.target.value }
                                        : s
                                    )
                                  )
                                }
                              />
                              <span className="text-slate-400">
                                {brk ? `Break ${brk.start_time}-${brk.end_time}` : "No break"}
                              </span>
                              <button
                                type="button"
                                className="ml-auto text-rose-600 hover:underline cursor-pointer"
                                onClick={() =>
                                  setSchedules((prev) => prev.filter((s) => s.weekday !== idx))
                                }
                              >
                                Day Off
                              </button>
                            </>
                          ) : (
                            <button
                              type="button"
                              className="text-rose-600 font-semibold hover:underline cursor-pointer"
                              onClick={() =>
                                setSchedules((prev) => [
                                  ...prev,
                                  { weekday: idx, start_time: "10:00", end_time: "19:00", kind: "work" },
                                ])
                              }
                            >
                              + Add Shift (10:00–19:00)
                            </button>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </PortalCard>

                {/* Leave Exceptions */}
                <PortalCard className="p-5 space-y-4">
                  <h4 className="font-bold text-sm text-slate-900 flex items-center gap-1.5">
                    <Calendar className="w-4 h-4 text-rose-600" />
                    Leave &amp; Time-Off Exceptions
                  </h4>
                  <form onSubmit={handleCreateLeave} className="grid grid-cols-1 sm:grid-cols-4 gap-2 items-end">
                    <div className="space-y-1">
                      <label className="text-[11px] font-semibold text-slate-600">From</label>
                      <PortalInput
                        type="datetime-local"
                        required
                        value={leaveStart}
                        onChange={(e) => setLeaveStart(e.target.value)}
                      />
                    </div>
                    <div className="space-y-1">
                      <label className="text-[11px] font-semibold text-slate-600">To</label>
                      <PortalInput
                        type="datetime-local"
                        required
                        value={leaveEnd}
                        onChange={(e) => setLeaveEnd(e.target.value)}
                      />
                    </div>
                    <div className="space-y-1">
                      <label className="text-[11px] font-semibold text-slate-600">Reason</label>
                      <PortalInput
                        required
                        placeholder="Reason"
                        value={leaveReason}
                        onChange={(e) => setLeaveReason(e.target.value)}
                      />
                    </div>
                    <PortalButton type="submit" disabled={isSaving}>
                      Add Leave
                    </PortalButton>
                  </form>

                  {leaves.length === 0 ? (
                    <p className="text-xs text-slate-500">No leave records for {selected.display_name}.</p>
                  ) : (
                    <div className="space-y-2 text-xs">
                      {leaves.map((lv) => (
                        <div
                          key={lv.id}
                          className="p-3 rounded-xl border border-slate-200 flex items-center justify-between"
                        >
                          <div>
                            <span className="font-semibold text-slate-900">{lv.reason}</span>
                            <p className="text-[11px] text-slate-500">
                              {new Date(lv.start_time).toLocaleString()} – {new Date(lv.end_time).toLocaleString()}
                            </p>
                          </div>
                          <PortalBadge variant={lv.status === "approved" ? "success" : "neutral"}>
                            {lv.status}
                          </PortalBadge>
                        </div>
                      ))}
                    </div>
                  )}
                </PortalCard>
              </>
            )}
          </div>
        </div>
      )}

      <ConfirmModal
        isOpen={Boolean(confirmDeactivate)}
        title={confirmDeactivate?.employment_is_active ? "Deactivate Staff Profile" : "Reactivate Staff Profile"}
        description={
          confirmDeactivate
            ? `${
                confirmDeactivate.employment_is_active ? "Deactivating" : "Reactivating"
              } ${confirmDeactivate.display_name} updates their branch roster availability immediately.`
            : ""
        }
        confirmText={confirmDeactivate?.employment_is_active ? "Deactivate" : "Reactivate"}
        variant={confirmDeactivate?.employment_is_active ? "destructive" : "primary"}
        isLoading={isSaving}
        onClose={() => setConfirmDeactivate(null)}
        onConfirm={async () => {
          if (confirmDeactivate) {
            await toggleStaffActive(confirmDeactivate);
            setConfirmDeactivate(null);
          }
        }}
      />
    </div>
  );
}
