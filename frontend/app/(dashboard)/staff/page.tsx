"use client";

import React, { useEffect, useState, useMemo, useCallback } from "react";
import { useAuth } from "@/lib/auth-context";
import { useBranch } from "@/lib/branch-context";
import { useToast } from "@/components/ui/toast";
import {
  Users,
  UserCheck,
  Calendar,
  Clock,
  Sparkles,
  Scissors,
  Plus,
  Search,
  CheckCircle2,
  AlertCircle,
  Edit3,
  Trash2,
  CalendarDays,
  Coffee,
  Briefcase,
  Phone,
  Eye,
  RefreshCw,
  Info,
  ExternalLink,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader, CardTitle, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Dialog, ConfirmDialog } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Skeleton } from "@/components/ui/skeleton";
import { StatCard } from "@/components/ui/stat-card";

// Types
interface StaffSummary {
  id: string;
  organization_id: string;
  branch_id: string;
  branch_name?: string | null;
  display_name: string;
  phone?: string | null;
  photo_url?: string | null;
  bio?: string | null;
  designation: string;
  is_bookable: boolean;
  is_active: boolean;
  user_id?: string | null;
  services_count: number;
  created_at: string;
  updated_at: string;
}

interface ScheduleItem {
  id?: string;
  staff_id?: string;
  weekday: number;
  start_time: string;
  end_time: string;
  kind: "work" | "break";
}

interface StaffLeaveItem {
  id: string;
  staff_id: string;
  start_time: string;
  end_time: string;
  reason: string;
  status: "approved" | "pending" | "rejected" | "cancelled";
  created_at: string;
}

interface StaffAssignedService {
  branch_service_id: string;
  service_id: string;
  service_name: string;
  category_name?: string | null;
  standard_duration_min: number;
  effective_duration_min: number;
  base_price: string;
  is_active: boolean;
}

interface BranchServiceOption {
  id: string;
  service_id: string;
  service_name: string;
  category_name?: string | null;
  duration_min: number;
  base_price: string;
}

interface PublicStaffPreviewItem {
  staff_id: string;
  display_name: string;
  designation: string;
  photo_url?: string | null;
  bio?: string | null;
  supported_branch_service_ids: string[];
}

const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000/api/v1";

export default function StaffManagementPage() {
  const { token, hasPermission, isOwner } = useAuth();
  const { activeBranch, branches, fetchWithBranch } = useBranch();
  const { showToast } = useToast();

  const canManage = isOwner || hasPermission("staff.manage");

  // State
  const [staffList, setStaffList] = useState<StaffSummary[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<"all" | "active" | "inactive">("all");
  const [bookableFilter, setBookableFilter] = useState<"all" | "bookable" | "off_calendar">("all");

  // Branch available services (for assigning)
  const [branchServices, setBranchServices] = useState<BranchServiceOption[]>([]);

  // Modals
  const [profileModalOpen, setProfileModalOpen] = useState(false);
  const [editingStaff, setEditingStaff] = useState<StaffSummary | null>(null);

  const [scheduleModalOpen, setScheduleModalOpen] = useState(false);
  const [selectedStaffForSchedule, setSelectedStaffForSchedule] = useState<StaffSummary | null>(null);
  const [weeklySchedule, setWeeklySchedule] = useState<{
    [day: number]: {
      enabled: boolean;
      workStart: string;
      workEnd: string;
      hasBreak: boolean;
      breakStart: string;
      breakEnd: string;
    };
  }>({});

  const [servicesModalOpen, setServicesModalOpen] = useState(false);
  const [selectedStaffForServices, setSelectedStaffForServices] = useState<StaffSummary | null>(null);
  const [assignedServiceMap, setAssignedServiceMap] = useState<Map<string, number | null>>(new Map());

  const [leaveModalOpen, setLeaveModalOpen] = useState(false);
  const [selectedStaffForLeave, setSelectedStaffForLeave] = useState<StaffSummary | null>(null);
  const [leaveList, setLeaveList] = useState<StaffLeaveItem[]>([]);

  const [archiveModalOpen, setArchiveModalOpen] = useState(false);
  const [staffToArchive, setStaffToArchive] = useState<StaffSummary | null>(null);

  const [previewModalOpen, setPreviewModalOpen] = useState(false);
  const [publicStaffPreview, setPublicStaffPreview] = useState<PublicStaffPreviewItem[]>([]);
  const [isLoadingPreview, setIsLoadingPreview] = useState(false);

  const [isSubmitting, setIsSubmitting] = useState(false);

  // Profile Form
  const [profileForm, setProfileForm] = useState({
    display_name: "",
    designation: "Senior Stylist",
    phone: "",
    photo_url: "",
    bio: "",
    is_bookable: true,
    is_active: true,
    branch_id: "",
  });

  // Leave Form
  const [leaveForm, setLeaveForm] = useState({
    start_time: "",
    end_time: "",
    reason: "",
  });

  // 1. Fetch Staff & Branch Services
  const loadStaffData = useCallback(async () => {
    if (!token || !activeBranch) return;
    setIsLoading(true);
    try {
      // 1. Fetch staff for active branch
      const res = await fetchWithBranch(`${API_BASE_URL}/branches/${activeBranch.id}/staff`);
      if (res.ok) {
        const data: StaffSummary[] = await res.json();
        setStaffList(data);
      }

      // 2. Fetch services configured at this branch
      const srvRes = await fetchWithBranch(`${API_BASE_URL}/branches/${activeBranch.id}/services`);
      if (srvRes.ok) {
        const srvData = await srvRes.json();
        setBranchServices(
          srvData.map((bs: any) => ({
            id: bs.id,
            service_id: bs.service_id,
            service_name: bs.service_name,
            category_name: bs.category_name,
            duration_min: bs.duration_min,
            base_price: bs.base_price,
          }))
        );
      }
    } catch (err) {
      showToast("Failed to load staff workforce data.", "error", "Network Error");
    } finally {
      setIsLoading(false);
    }
  }, [token, activeBranch, fetchWithBranch, showToast]);

  useEffect(() => {
    loadStaffData();
  }, [loadStaffData]);

  // Metrics computation
  const metrics = useMemo(() => {
    const total = staffList.length;
    const bookable = staffList.filter((s) => s.is_bookable && s.is_active).length;
    const active = staffList.filter((s) => s.is_active).length;
    return { total, bookable, active };
  }, [staffList]);

  // Filtered staff list
  const filteredStaff = useMemo(() => {
    return staffList.filter((s) => {
      if (statusFilter === "active" && !s.is_active) return false;
      if (statusFilter === "inactive" && s.is_active) return false;
      if (bookableFilter === "bookable" && !s.is_bookable) return false;
      if (bookableFilter === "off_calendar" && s.is_bookable) return false;

      if (searchQuery.trim()) {
        const q = searchQuery.toLowerCase();
        const matchesName = s.display_name.toLowerCase().includes(q);
        const matchesDesig = s.designation.toLowerCase().includes(q);
        const matchesPhone = s.phone?.toLowerCase().includes(q) || false;
        if (!matchesName && !matchesDesig && !matchesPhone) return false;
      }

      return true;
    });
  }, [staffList, statusFilter, bookableFilter, searchQuery]);

  // =========================================================================
  // HANDLERS: PROFILE
  // =========================================================================

  const openCreateModal = () => {
    setEditingStaff(null);
    setProfileForm({
      display_name: "",
      designation: "Stylist",
      phone: "+91 ",
      photo_url: "",
      bio: "",
      is_bookable: true,
      is_active: true,
      branch_id: activeBranch?.id || "",
    });
    setProfileModalOpen(true);
  };

  const openEditModal = (staff: StaffSummary) => {
    setEditingStaff(staff);
    setProfileForm({
      display_name: staff.display_name,
      designation: staff.designation,
      phone: staff.phone || "",
      photo_url: staff.photo_url || "",
      bio: staff.bio || "",
      is_bookable: staff.is_bookable,
      is_active: staff.is_active,
      branch_id: staff.branch_id,
    });
    setProfileModalOpen(true);
  };

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!profileForm.display_name.trim()) {
      showToast("Please enter a staff name.", "warning", "Required Field");
      return;
    }
    const targetBranchId = profileForm.branch_id || activeBranch?.id;
    if (!targetBranchId) return;

    setIsSubmitting(true);
    try {
      const payload: any = {
        branch_id: targetBranchId,
        display_name: profileForm.display_name.trim(),
        designation: profileForm.designation.trim() || "Stylist",
        phone: profileForm.phone.trim() || null,
        photo_url: profileForm.photo_url.trim() || null,
        bio: profileForm.bio.trim() || null,
        is_bookable: profileForm.is_bookable,
        is_active: profileForm.is_active,
      };

      const url = editingStaff
        ? `${API_BASE_URL}/staff/${editingStaff.id}`
        : `${API_BASE_URL}/branches/${targetBranchId}/staff`;
      const method = editingStaff ? "PATCH" : "POST";

      const res = await fetchWithBranch(url, {
        method,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });

      if (!res.ok) {
        const errorData = await res.json();
        showToast(errorData.error?.message || "Failed to save staff profile.", "error", "Error");
        return;
      }

      showToast(
        `Staff profile '${payload.display_name}' saved successfully.`,
        "success",
        editingStaff ? "Profile Updated" : "Staff Created"
      );
      setProfileModalOpen(false);
      loadStaffData();
    } catch (err) {
      showToast("Network error while saving staff profile.", "error", "Error");
    } finally {
      setIsSubmitting(false);
    }
  };

  // =========================================================================
  // HANDLERS: SCHEDULE & SHIFTS
  // =========================================================================

  const openScheduleModal = async (staff: StaffSummary) => {
    setSelectedStaffForSchedule(staff);
    setIsSubmitting(true);
    setScheduleModalOpen(true);
    try {
      const res = await fetchWithBranch(`${API_BASE_URL}/staff/${staff.id}/schedule`);
      const schedules: ScheduleItem[] = res.ok ? await res.json() : [];

      // Build day map
      const dayMap: any = {};
      for (let day = 0; day < 7; day++) {
        const work = schedules.find((s) => s.weekday === day && s.kind === "work");
        const brk = schedules.find((s) => s.weekday === day && s.kind === "break");
        dayMap[day] = {
          enabled: !!work,
          workStart: work ? work.start_time.substring(0, 5) : "10:00",
          workEnd: work ? work.end_time.substring(0, 5) : "19:00",
          hasBreak: !!brk,
          breakStart: brk ? brk.start_time.substring(0, 5) : "13:30",
          breakEnd: brk ? brk.end_time.substring(0, 5) : "14:30",
        };
      }
      setWeeklySchedule(dayMap);
    } catch (err) {
      showToast("Failed to load staff schedule.", "error", "Error");
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleSaveSchedule = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedStaffForSchedule) return;

    const schedulesPayload: any[] = [];
    for (let day = 0; day < 7; day++) {
      const config = weeklySchedule[day];
      if (config && config.enabled) {
        if (config.workEnd <= config.workStart) {
          showToast(
            `Work end time must be after start time on ${WEEKDAYS[day]}.`,
            "warning",
            "Schedule Error"
          );
          return;
        }
        schedulesPayload.push({
          weekday: day,
          start_time: config.workStart,
          end_time: config.workEnd,
          kind: "work",
        });

        if (config.hasBreak) {
          if (config.breakEnd <= config.breakStart) {
            showToast(
              `Break end time must be after start time on ${WEEKDAYS[day]}.`,
              "warning",
              "Break Error"
            );
            return;
          }
          if (config.breakStart < config.workStart || config.breakEnd > config.workEnd) {
            showToast(
              `Break on ${WEEKDAYS[day]} must fall within the work shift (${config.workStart}-${config.workEnd}).`,
              "warning",
              "Break Out of Bounds"
            );
            return;
          }
          schedulesPayload.push({
            weekday: day,
            start_time: config.breakStart,
            end_time: config.breakEnd,
            kind: "break",
          });
        }
      }
    }

    setIsSubmitting(true);
    try {
      const res = await fetchWithBranch(
        `${API_BASE_URL}/staff/${selectedStaffForSchedule.id}/schedule`,
        {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ schedules: schedulesPayload }),
        }
      );

      if (!res.ok) {
        const err = await res.json();
        showToast(err.error?.message || "Failed to update schedule.", "error", "Schedule Error");
        return;
      }

      showToast(
        `Weekly shift schedule for ${selectedStaffForSchedule.display_name} updated.`,
        "success",
        "Schedule Saved"
      );
      setScheduleModalOpen(false);
    } catch (err) {
      showToast("Network error while saving schedule.", "error", "Error");
    } finally {
      setIsSubmitting(false);
    }
  };

  // =========================================================================
  // HANDLERS: SERVICE SKILLS
  // =========================================================================

  const openServicesModal = async (staff: StaffSummary) => {
    setSelectedStaffForServices(staff);
    setIsSubmitting(true);
    setServicesModalOpen(true);
    try {
      const res = await fetchWithBranch(`${API_BASE_URL}/staff/${staff.id}/services`);
      const assigned: StaffAssignedService[] = res.ok ? await res.json() : [];
      const map = new Map<string, number | null>();
      assigned.forEach((a) => {
        map.set(
          a.branch_service_id,
          a.effective_duration_min !== a.standard_duration_min ? a.effective_duration_min : null
        );
      });
      setAssignedServiceMap(map);
    } catch (err) {
      showToast("Failed to load assigned services.", "error", "Error");
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleToggleService = (bsId: string) => {
    const next = new Map(assignedServiceMap);
    if (next.has(bsId)) {
      next.delete(bsId);
    } else {
      next.set(bsId, null);
    }
    setAssignedServiceMap(next);
  };

  const handleOverrideDuration = (bsId: string, duration: number | null) => {
    const next = new Map(assignedServiceMap);
    next.set(bsId, duration);
    setAssignedServiceMap(next);
  };

  const handleSaveServices = async () => {
    if (!selectedStaffForServices) return;
    setIsSubmitting(true);
    try {
      const assignments = Array.from(assignedServiceMap.entries()).map(([bsId, override]) => ({
        branch_service_id: bsId,
        duration_override_min: override || null,
      }));

      const res = await fetchWithBranch(
        `${API_BASE_URL}/staff/${selectedStaffForServices.id}/services`,
        {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ assignments }),
        }
      );

      if (!res.ok) {
        const err = await res.json();
        showToast(err.error?.message || "Failed to update service skills.", "error", "Error");
        return;
      }

      showToast(
        `Assigned ${assignments.length} services to ${selectedStaffForServices.display_name}.`,
        "success",
        "Services Updated"
      );
      setServicesModalOpen(false);
      loadStaffData();
    } catch (err) {
      showToast("Error updating assigned services.", "error", "Error");
    } finally {
      setIsSubmitting(false);
    }
  };

  // =========================================================================
  // HANDLERS: LEAVE / TIME OFF
  // =========================================================================

  const openLeaveModal = async (staff: StaffSummary) => {
    setSelectedStaffForLeave(staff);
    setIsSubmitting(true);
    setLeaveModalOpen(true);
    // Initialize default leave date to tomorrow 09:00 - 18:00
    const tomorrow = new Date();
    tomorrow.setDate(tomorrow.getDate() + 1);
    const dateStr = tomorrow.toISOString().split("T")[0];
    setLeaveForm({
      start_time: `${dateStr}T10:00`,
      end_time: `${dateStr}T19:00`,
      reason: "",
    });

    try {
      const res = await fetchWithBranch(`${API_BASE_URL}/staff/${staff.id}/leave`);
      if (res.ok) {
        const data = await res.json();
        setLeaveList(data);
      }
    } catch (err) {
      showToast("Failed to load staff leave records.", "error", "Error");
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleCreateLeave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedStaffForLeave || !leaveForm.reason.trim()) return;

    if (leaveForm.end_time <= leaveForm.start_time) {
      showToast("Leave end time must be after start time.", "warning", "Invalid Dates");
      return;
    }

    setIsSubmitting(true);
    try {
      const res = await fetchWithBranch(
        `${API_BASE_URL}/staff/${selectedStaffForLeave.id}/leave`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            start_time: new Date(leaveForm.start_time).toISOString(),
            end_time: new Date(leaveForm.end_time).toISOString(),
            reason: leaveForm.reason.trim(),
          }),
        }
      );

      if (!res.ok) {
        const err = await res.json();
        showToast(err.error?.message || "Failed to schedule leave.", "error", "Leave Error");
        return;
      }

      showToast("Staff leave approved and recorded.", "success", "Leave Scheduled");
      setLeaveForm({ ...leaveForm, reason: "" });

      // Refresh list
      const updatedRes = await fetchWithBranch(
        `${API_BASE_URL}/staff/${selectedStaffForLeave.id}/leave`
      );
      if (updatedRes.ok) {
        setLeaveList(await updatedRes.json());
      }
    } catch (err) {
      showToast("Network error scheduling leave.", "error", "Error");
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleUpdateLeaveStatus = async (leaveId: string, status: "approved" | "cancelled") => {
    try {
      const res = await fetchWithBranch(`${API_BASE_URL}/staff/leave/${leaveId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status }),
      });
      if (res.ok) {
        showToast(`Leave status marked as ${status}.`, "success", "Status Updated");
        if (selectedStaffForLeave) {
          const updated = await fetchWithBranch(
            `${API_BASE_URL}/staff/${selectedStaffForLeave.id}/leave`
          );
          if (updated.ok) setLeaveList(await updated.json());
        }
      }
    } catch (err) {
      showToast("Failed to update leave status.", "error", "Error");
    }
  };

  // =========================================================================
  // HANDLERS: SOFT DELETE / ARCHIVE
  // =========================================================================

  const handleArchiveConfirm = async () => {
    if (!staffToArchive) return;
    setIsSubmitting(true);
    try {
      const res = await fetchWithBranch(`${API_BASE_URL}/staff/${staffToArchive.id}`, {
        method: "DELETE",
      });
      if (!res.ok) {
        showToast("Failed to deactivate staff member.", "error", "Error");
        return;
      }
      showToast(
        `'${staffToArchive.display_name}' has been safely deactivated. Historic appointments, commissions, and revenue logs remain intact.`,
        "success",
        "Staff Deactivated"
      );
      setArchiveModalOpen(false);
      setStaffToArchive(null);
      loadStaffData();
    } catch (err) {
      showToast("Network error during deactivation.", "error", "Error");
    } finally {
      setIsSubmitting(false);
    }
  };

  // =========================================================================
  // HANDLERS: PUBLIC PREVIEW
  // =========================================================================

  const openPublicPreview = async () => {
    if (!activeBranch) return;
    setIsLoadingPreview(true);
    setPreviewModalOpen(true);
    try {
      const res = await fetch(`${API_BASE_URL}/public/branches/${activeBranch.id}/staff`);
      if (res.ok) {
        const data = await res.json();
        setPublicStaffPreview(data);
      }
    } catch (err) {
      showToast("Could not load public staff preview.", "error", "Preview Error");
    } finally {
      setIsLoadingPreview(false);
    }
  };

  return (
    <div className="space-y-6 pb-12">
      {/* 1. Header Banner */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 border-b border-rose-100 pb-5">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-2xl font-serif font-bold text-slate-900 tracking-tight">
              Staff Directory & Shift Schedules
            </h1>
            <Badge variant="outline" className="bg-rose-50 text-rose-700 border-rose-200">
              Live Module
            </Badge>
          </div>
          <p className="text-sm text-slate-500 mt-1">
            Stylist profiles, service skill matrix, weekly shifts, break intervals, and approved leave.
          </p>
        </div>

        {/* Global Action Buttons */}
        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={openPublicPreview}
            className="border-slate-200 text-slate-700 hover:bg-slate-50"
          >
            <Eye className="w-4 h-4 mr-1.5 text-slate-500" />
            WhatsApp & Web Preview
          </Button>

          {canManage && (
            <Button
              size="sm"
              onClick={openCreateModal}
              className="bg-rose-600 hover:bg-rose-700 text-white shadow-sm"
            >
              <Plus className="w-4 h-4 mr-1.5" />
              Add Staff Member
            </Button>
          )}
        </div>
      </div>

      {/* 2. Stat Summary Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <StatCard
          title="Total Stylists & Staff"
          value={metrics.total}
          icon={<Users className="w-5 h-5 text-rose-600" />}
          change={`${metrics.active} active profile${metrics.active === 1 ? "" : "s"}`}
          trend="neutral"
        />
        <StatCard
          title="Client Bookable Stylists"
          value={metrics.bookable}
          icon={<UserCheck className="w-5 h-5 text-emerald-600" />}
          change="Available for online & WhatsApp bookings"
          trend="up"
        />
        <StatCard
          title={`Location: ${activeBranch?.name || "Flagship"}`}
          value={metrics.total}
          icon={<Briefcase className="w-5 h-5 text-indigo-600" />}
          change={activeBranch?.city || "Kolkata"}
          trend="neutral"
        />
      </div>

      {/* 3. Branch Context Bar */}
      {activeBranch && (
        <div className="bg-rose-50/70 border border-rose-100 rounded-xl p-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-sm">
          <div className="flex items-center gap-2.5 text-rose-900 font-medium">
            <span className="flex h-2.5 w-2.5 rounded-full bg-emerald-500" />
            <span>Branch Workforce Roster:</span>
            <span className="font-semibold text-rose-950 underline decoration-rose-300">
              {activeBranch.name} ({activeBranch.city})
            </span>
          </div>
          <span className="text-xs text-rose-700 bg-white/80 px-2.5 py-1 rounded-md border border-rose-200/50">
            Schedules and service qualifications are isolated per branch
          </span>
        </div>
      )}

      {/* 4. Filter Toolbar */}
      <div className="bg-white p-4 rounded-xl border border-slate-200/80 shadow-sm flex flex-col sm:flex-row items-center justify-between gap-3">
        <div className="relative w-full sm:w-80">
          <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
          <input
            type="text"
            placeholder="Search stylist by name, designation, or phone..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="w-full pl-9 pr-3 py-1.5 text-xs rounded-lg border border-slate-200 focus:outline-none focus:ring-1 focus:ring-rose-500 bg-slate-50/50"
          />
        </div>

        <div className="flex items-center gap-2 w-full sm:w-auto justify-end">
          <select
            value={bookableFilter}
            onChange={(e: any) => setBookableFilter(e.target.value)}
            className="text-xs bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1.5 text-slate-700 focus:outline-none focus:ring-1 focus:ring-rose-500"
          >
            <option value="all">All Bookability</option>
            <option value="bookable">Bookable Only</option>
            <option value="off_calendar">Off-Calendar</option>
          </select>

          <select
            value={statusFilter}
            onChange={(e: any) => setStatusFilter(e.target.value)}
            className="text-xs bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1.5 text-slate-700 focus:outline-none focus:ring-1 focus:ring-rose-500"
          >
            <option value="all">All Statuses</option>
            <option value="active">Active Only</option>
            <option value="inactive">Inactive Only</option>
          </select>

          <Button
            variant="outline"
            size="sm"
            onClick={loadStaffData}
            disabled={isLoading}
            className="h-8 px-2.5 text-slate-600 border-slate-200"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
          </Button>
        </div>
      </div>

      {/* 5. Staff Table / Cards */}
      {isLoading ? (
        <div className="space-y-3">
          {[1, 2, 3].map((i) => (
            <div
              key={i}
              className="h-20 bg-white border border-slate-200 rounded-xl p-4 flex items-center justify-between"
            >
              <div className="flex items-center gap-4">
                <Skeleton className="w-12 h-12 rounded-full" />
                <div className="space-y-2">
                  <Skeleton className="w-48 h-4" />
                  <Skeleton className="w-32 h-3" />
                </div>
              </div>
              <Skeleton className="w-24 h-6 rounded-full" />
            </div>
          ))}
        </div>
      ) : filteredStaff.length === 0 ? (
        <EmptyState
          title="No staff members found"
          description={
            searchQuery
              ? "No staff matching your search filter."
              : "Get started by adding stylists and staff to this branch."
          }
          actionLabel={canManage && !searchQuery ? "Add Staff Member" : undefined}
          onAction={canManage && !searchQuery ? openCreateModal : undefined}
        />
      ) : (
        <div className="bg-white rounded-xl border border-slate-200/80 shadow-xs overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs border-collapse">
              <thead>
                <tr className="bg-slate-50/80 text-slate-600 font-semibold border-b border-slate-200">
                  <th className="py-3 px-4">Staff Member</th>
                  <th className="py-3 px-4">Contact</th>
                  <th className="py-3 px-4">Service Skills</th>
                  <th className="py-3 px-4">Bookability</th>
                  <th className="py-3 px-4">Status</th>
                  <th className="py-3 px-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {filteredStaff.map((staff) => (
                  <tr key={staff.id} className="hover:bg-slate-50/60 transition-colors">
                    {/* Name & Photo */}
                    <td className="py-3.5 px-4">
                      <div className="flex items-center gap-3">
                        {staff.photo_url ? (
                          <img
                            src={staff.photo_url}
                            alt={staff.display_name}
                            className="w-10 h-10 rounded-full object-cover border border-slate-200"
                          />
                        ) : (
                          <div className="w-10 h-10 rounded-full bg-rose-100 border border-rose-200 flex items-center justify-center text-rose-700 font-bold text-sm">
                            {staff.display_name.charAt(0)}
                          </div>
                        )}
                        <div>
                          <div className="font-semibold text-slate-900 text-sm">
                            {staff.display_name}
                          </div>
                          <div className="text-[11px] text-slate-500 font-medium">
                            {staff.designation}
                          </div>
                        </div>
                      </div>
                    </td>

                    {/* Phone */}
                    <td className="py-3.5 px-4 text-slate-600">
                      {staff.phone ? (
                        <span className="flex items-center gap-1">
                          <Phone className="w-3 h-3 text-slate-400" />
                          {staff.phone}
                        </span>
                      ) : (
                        <span className="text-slate-400 italic">No phone</span>
                      )}
                    </td>

                    {/* Service Skills */}
                    <td className="py-3.5 px-4">
                      <Badge
                        variant="outline"
                        className="bg-indigo-50 text-indigo-700 border-indigo-200 cursor-pointer hover:bg-indigo-100"
                        onClick={() => openServicesModal(staff)}
                      >
                        <Scissors className="w-3 h-3 mr-1" />
                        {staff.services_count} Service{staff.services_count === 1 ? "" : "s"}
                      </Badge>
                    </td>

                    {/* Bookable status */}
                    <td className="py-3.5 px-4">
                      {staff.is_bookable ? (
                        <Badge variant="default" className="bg-emerald-50 text-emerald-700 border-emerald-200">
                          <UserCheck className="w-3 h-3 mr-1" />
                          Bookable
                        </Badge>
                      ) : (
                        <Badge variant="outline" className="bg-slate-100 text-slate-500 border-slate-200">
                          Off-calendar
                        </Badge>
                      )}
                    </td>

                    {/* Active status */}
                    <td className="py-3.5 px-4">
                      {staff.is_active ? (
                        <span className="text-emerald-600 font-medium text-xs">Active</span>
                      ) : (
                        <span className="text-slate-400 text-xs">Inactive</span>
                      )}
                    </td>

                    {/* Actions */}
                    <td className="py-3.5 px-4 text-right">
                      <div className="flex items-center justify-end gap-1.5">
                        {canManage && (
                          <>
                            <Button
                              variant="outline"
                              size="sm"
                              onClick={() => openScheduleModal(staff)}
                              title="Edit Weekly Working Shifts & Breaks"
                              className="h-7 px-2 text-xs border-slate-200 hover:bg-rose-50 hover:text-rose-700"
                            >
                              <CalendarDays className="w-3.5 h-3.5 mr-1" />
                              Shifts
                            </Button>

                            <Button
                              variant="outline"
                              size="sm"
                              onClick={() => openServicesModal(staff)}
                              title="Assign Services & Duration Overrides"
                              className="h-7 px-2 text-xs border-slate-200 hover:bg-rose-50 hover:text-rose-700"
                            >
                              <Scissors className="w-3.5 h-3.5 mr-1" />
                              Skills
                            </Button>

                            <Button
                              variant="outline"
                              size="sm"
                              onClick={() => openLeaveModal(staff)}
                              title="Manage Leave & Time Off"
                              className="h-7 px-2 text-xs border-slate-200 hover:bg-slate-100"
                            >
                              <Coffee className="w-3.5 h-3.5 mr-1" />
                              Leave
                            </Button>

                            <Button
                              variant="outline"
                              size="sm"
                              onClick={() => openEditModal(staff)}
                              title="Edit Staff Profile"
                              className="h-7 w-7 p-0 text-slate-600 border-slate-200 hover:bg-slate-100"
                            >
                              <Edit3 className="w-3.5 h-3.5" />
                            </Button>

                            <Button
                              variant="outline"
                              size="sm"
                              onClick={() => {
                                setStaffToArchive(staff);
                                setArchiveModalOpen(true);
                              }}
                              title="Deactivate Staff Member"
                              className="h-7 w-7 p-0 text-slate-400 hover:text-rose-600 border-slate-200 hover:bg-rose-50"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </Button>
                          </>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* =========================================================================
          DIALOG 1: CREATE / EDIT STAFF PROFILE
         ========================================================================= */}
      <Dialog
        isOpen={profileModalOpen}
        onClose={() => setProfileModalOpen(false)}
        title={editingStaff ? "Edit Staff Profile" : "Add Staff Member"}
        description="Configure stylist information, designation, and appointment availability."
        className="max-w-lg"
      >
        <form onSubmit={handleSaveProfile} className="space-y-4 pt-2">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Full Display Name <span className="text-rose-500">*</span>
              </label>
              <Input
                required
                placeholder="e.g. Pooja Banerjee"
                value={profileForm.display_name}
                onChange={(e) => setProfileForm({ ...profileForm, display_name: e.target.value })}
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Designation / Title
              </label>
              <Input
                placeholder="e.g. Senior Master Stylist"
                value={profileForm.designation}
                onChange={(e) => setProfileForm({ ...profileForm, designation: e.target.value })}
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Phone Number
              </label>
              <Input
                placeholder="+91 98300 00000"
                value={profileForm.phone}
                onChange={(e) => setProfileForm({ ...profileForm, phone: e.target.value })}
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Photo URL (Optional)
              </label>
              <Input
                type="url"
                placeholder="https://images.unsplash.com/..."
                value={profileForm.photo_url}
                onChange={(e) => setProfileForm({ ...profileForm, photo_url: e.target.value })}
              />
            </div>
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1">
              Bio (Used by WhatsApp Receptionist AI)
            </label>
            <textarea
              rows={2}
              placeholder="Highlight specialties, experience, and certifications..."
              value={profileForm.bio}
              onChange={(e) => setProfileForm({ ...profileForm, bio: e.target.value })}
              className="w-full p-2.5 text-xs rounded-lg border border-slate-200 focus:outline-none focus:ring-1 focus:ring-rose-500 resize-none"
            />
          </div>

          <div className="bg-slate-50 p-3 rounded-lg space-y-2 border border-slate-200/60">
            <label className="flex items-center gap-2.5 text-xs text-slate-800 cursor-pointer">
              <input
                type="checkbox"
                checked={profileForm.is_bookable}
                onChange={(e) => setProfileForm({ ...profileForm, is_bookable: e.target.checked })}
                className="rounded border-slate-300 text-rose-600 focus:ring-rose-500"
              />
              <span className="font-medium">
                Available for client appointments (WhatsApp & Online Booking)
              </span>
            </label>

            <label className="flex items-center gap-2.5 text-xs text-slate-800 cursor-pointer">
              <input
                type="checkbox"
                checked={profileForm.is_active}
                onChange={(e) => setProfileForm({ ...profileForm, is_active: e.target.checked })}
                className="rounded border-slate-300 text-rose-600 focus:ring-rose-500"
              />
              <span className="font-medium">Active employee status</span>
            </label>
          </div>

          <div className="flex justify-end gap-2 pt-2 border-t border-slate-100">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setProfileModalOpen(false)}
              disabled={isSubmitting}
            >
              Cancel
            </Button>
            <Button
              type="submit"
              size="sm"
              disabled={isSubmitting}
              className="bg-rose-600 hover:bg-rose-700 text-white"
            >
              {isSubmitting ? "Saving..." : editingStaff ? "Update Profile" : "Create Staff"}
            </Button>
          </div>
        </form>
      </Dialog>

      {/* =========================================================================
          DIALOG 2: WEEKLY SHIFTS & BREAKS
         ========================================================================= */}
      <Dialog
        isOpen={scheduleModalOpen}
        onClose={() => setScheduleModalOpen(false)}
        title={`Weekly Working Shifts: ${selectedStaffForSchedule?.display_name || ""}`}
        description="Configure recurring working hours and mandatory lunch/rest breaks for each day of the week."
        className="max-w-2xl"
      >
        <form onSubmit={handleSaveSchedule} className="space-y-4 pt-2">
          <div className="space-y-2.5 max-h-[60vh] overflow-y-auto pr-1">
            {WEEKDAYS.map((dayName, dayIndex) => {
              const cfg = weeklySchedule[dayIndex] || {
                enabled: false,
                workStart: "10:00",
                workEnd: "19:00",
                hasBreak: false,
                breakStart: "13:30",
                breakEnd: "14:30",
              };

              return (
                <div
                  key={dayIndex}
                  className={`p-3 rounded-lg border text-xs transition-colors ${
                    cfg.enabled ? "bg-white border-slate-200" : "bg-slate-50 border-slate-200/60 opacity-75"
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <input
                        type="checkbox"
                        checked={cfg.enabled}
                        onChange={(e) =>
                          setWeeklySchedule({
                            ...weeklySchedule,
                            [dayIndex]: { ...cfg, enabled: e.target.checked },
                          })
                        }
                        className="rounded border-slate-300 text-rose-600 focus:ring-rose-500 cursor-pointer"
                      />
                      <span className="font-semibold text-slate-900">{dayName}</span>
                    </div>

                    {!cfg.enabled && (
                      <span className="text-[11px] text-slate-400 font-medium">Day Off</span>
                    )}
                  </div>

                  {cfg.enabled && (
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 mt-3 pt-2.5 border-t border-slate-100">
                      {/* Work Shift */}
                      <div>
                        <div className="text-[11px] font-medium text-slate-700 mb-1 flex items-center gap-1">
                          <Clock className="w-3 h-3 text-rose-500" />
                          <span>Work Shift Hours:</span>
                        </div>
                        <div className="flex items-center gap-1.5">
                          <input
                            type="time"
                            value={cfg.workStart}
                            onChange={(e) =>
                              setWeeklySchedule({
                                ...weeklySchedule,
                                [dayIndex]: { ...cfg, workStart: e.target.value },
                              })
                            }
                            className="w-24 p-1 text-xs border border-slate-200 rounded"
                          />
                          <span className="text-slate-400">to</span>
                          <input
                            type="time"
                            value={cfg.workEnd}
                            onChange={(e) =>
                              setWeeklySchedule({
                                ...weeklySchedule,
                                [dayIndex]: { ...cfg, workEnd: e.target.value },
                              })
                            }
                            className="w-24 p-1 text-xs border border-slate-200 rounded"
                          />
                        </div>
                      </div>

                      {/* Lunch / Break */}
                      <div>
                        <div className="text-[11px] font-medium text-slate-700 mb-1 flex items-center gap-1">
                          <Coffee className="w-3 h-3 text-amber-500" />
                          <label className="flex items-center gap-1 cursor-pointer">
                            <input
                              type="checkbox"
                              checked={cfg.hasBreak}
                              onChange={(e) =>
                                setWeeklySchedule({
                                  ...weeklySchedule,
                                  [dayIndex]: { ...cfg, hasBreak: e.target.checked },
                                })
                              }
                              className="rounded border-slate-300 text-amber-500"
                            />
                            <span>Break / Rest:</span>
                          </label>
                        </div>
                        {cfg.hasBreak ? (
                          <div className="flex items-center gap-1.5">
                            <input
                              type="time"
                              value={cfg.breakStart}
                              onChange={(e) =>
                                setWeeklySchedule({
                                  ...weeklySchedule,
                                  [dayIndex]: { ...cfg, breakStart: e.target.value },
                                })
                              }
                              className="w-24 p-1 text-xs border border-slate-200 rounded"
                            />
                            <span className="text-slate-400">to</span>
                            <input
                              type="time"
                              value={cfg.breakEnd}
                              onChange={(e) =>
                                setWeeklySchedule({
                                  ...weeklySchedule,
                                  [dayIndex]: { ...cfg, breakEnd: e.target.value },
                                })
                              }
                              className="w-24 p-1 text-xs border border-slate-200 rounded"
                            />
                          </div>
                        ) : (
                          <span className="text-[11px] text-slate-400 italic">No scheduled break</span>
                        )}
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>

          <div className="flex justify-end gap-2 pt-2 border-t border-slate-100">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setScheduleModalOpen(false)}
              disabled={isSubmitting}
            >
              Cancel
            </Button>
            <Button
              type="submit"
              size="sm"
              disabled={isSubmitting}
              className="bg-rose-600 hover:bg-rose-700 text-white"
            >
              {isSubmitting ? "Saving..." : "Save Weekly Shifts"}
            </Button>
          </div>
        </form>
      </Dialog>

      {/* =========================================================================
          DIALOG 3: SERVICE SKILLS MATRIX
         ========================================================================= */}
      <Dialog
        isOpen={servicesModalOpen}
        onClose={() => setServicesModalOpen(false)}
        title={`Service Skills: ${selectedStaffForServices?.display_name || ""}`}
        description="Select which branch services this stylist can perform and optionally specify custom durations."
        className="max-w-lg"
      >
        <div className="space-y-4 pt-2">
          {branchServices.length === 0 ? (
            <div className="text-center py-6 text-slate-400 text-xs">
              No services have been enabled for this branch yet.
            </div>
          ) : (
            <div className="space-y-2 max-h-[55vh] overflow-y-auto pr-1">
              {branchServices.map((bs) => {
                const isAssigned = assignedServiceMap.has(bs.id);
                const customDuration = assignedServiceMap.get(bs.id);

                return (
                  <div
                    key={bs.id}
                    className={`p-3 rounded-lg border text-xs transition-colors ${
                      isAssigned ? "bg-white border-rose-200 shadow-2xs" : "bg-slate-50 border-slate-200"
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <label className="flex items-center gap-2 cursor-pointer font-medium text-slate-900">
                        <input
                          type="checkbox"
                          checked={isAssigned}
                          onChange={() => handleToggleService(bs.id)}
                          className="rounded border-slate-300 text-rose-600 focus:ring-rose-500"
                        />
                        <span>{bs.service_name}</span>
                        {bs.category_name && (
                          <Badge variant="outline" className="text-[10px] py-0">
                            {bs.category_name}
                          </Badge>
                        )}
                      </label>

                      <div className="text-slate-500 text-[11px]">
                        Base: {bs.duration_min}m · ₹{parseFloat(bs.base_price).toLocaleString("en-IN")}
                      </div>
                    </div>

                    {isAssigned && (
                      <div className="mt-2 pt-2 border-t border-slate-100 flex items-center justify-between text-[11px] text-slate-600">
                        <span>Duration Override (minutes):</span>
                        <input
                          type="number"
                          min="5"
                          step="5"
                          placeholder={`${bs.duration_min} mins`}
                          value={customDuration || ""}
                          onChange={(e) =>
                            handleOverrideDuration(
                              bs.id,
                              e.target.value ? Number(e.target.value) : null
                            )
                          }
                          className="w-20 p-1 text-xs border border-slate-200 rounded text-right"
                        />
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}

          <div className="flex justify-end gap-2 pt-2 border-t border-slate-100">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setServicesModalOpen(false)}
              disabled={isSubmitting}
            >
              Cancel
            </Button>
            <Button
              size="sm"
              onClick={handleSaveServices}
              disabled={isSubmitting}
              className="bg-rose-600 hover:bg-rose-700 text-white"
            >
              {isSubmitting ? "Saving..." : "Save Assigned Skills"}
            </Button>
          </div>
        </div>
      </Dialog>

      {/* =========================================================================
          DIALOG 4: LEAVE & TIME-OFF
         ========================================================================= */}
      <Dialog
        isOpen={leaveModalOpen}
        onClose={() => setLeaveModalOpen(false)}
        title={`Leave & Time-Off: ${selectedStaffForLeave?.display_name || ""}`}
        description="Schedule holidays, medical absences, or personal time off."
        className="max-w-lg"
      >
        <div className="space-y-4 pt-2">
          {/* Form */}
          <form onSubmit={handleCreateLeave} className="p-3 bg-slate-50 border border-slate-200 rounded-lg space-y-3">
            <div className="text-xs font-semibold text-slate-800">Schedule New Leave</div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="block text-[11px] text-slate-600 mb-1">Start Date & Time</label>
                <input
                  type="datetime-local"
                  required
                  value={leaveForm.start_time}
                  onChange={(e) => setLeaveForm({ ...leaveForm, start_time: e.target.value })}
                  className="w-full p-1.5 text-xs rounded border border-slate-200 bg-white"
                />
              </div>

              <div>
                <label className="block text-[11px] text-slate-600 mb-1">End Date & Time</label>
                <input
                  type="datetime-local"
                  required
                  value={leaveForm.end_time}
                  onChange={(e) => setLeaveForm({ ...leaveForm, end_time: e.target.value })}
                  className="w-full p-1.5 text-xs rounded border border-slate-200 bg-white"
                />
              </div>
            </div>

            <Input
              required
              placeholder="Reason (e.g. Annual Vacation, Family Function)"
              value={leaveForm.reason}
              onChange={(e) => setLeaveForm({ ...leaveForm, reason: e.target.value })}
            />

            <div className="flex justify-end">
              <Button type="submit" size="sm" disabled={isSubmitting} className="bg-rose-600 text-white text-xs">
                {isSubmitting ? "Submitting..." : "Schedule Leave"}
              </Button>
            </div>
          </form>

          {/* Existing records */}
          <div className="space-y-2">
            <div className="text-xs font-semibold text-slate-700">Scheduled Leaves & Absences</div>
            {leaveList.length === 0 ? (
              <div className="text-slate-400 text-xs py-3 text-center">No leaves recorded.</div>
            ) : (
              <div className="divide-y divide-slate-100 max-h-48 overflow-y-auto">
                {leaveList.map((l) => (
                  <div key={l.id} className="py-2 flex items-center justify-between text-xs">
                    <div>
                      <div className="font-medium text-slate-800">{l.reason}</div>
                      <div className="text-[10px] text-slate-500">
                        {new Date(l.start_time).toLocaleString()} -{" "}
                        {new Date(l.end_time).toLocaleString()}
                      </div>
                    </div>

                    <div className="flex items-center gap-1.5">
                      <Badge
                        variant="outline"
                        className={`text-[10px] ${
                          l.status === "approved"
                            ? "bg-emerald-50 text-emerald-700 border-emerald-200"
                            : l.status === "cancelled"
                            ? "bg-slate-100 text-slate-400 border-slate-200"
                            : "bg-amber-50 text-amber-700 border-amber-200"
                        }`}
                      >
                        {l.status}
                      </Badge>
                      {l.status === "approved" && (
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => handleUpdateLeaveStatus(l.id, "cancelled")}
                          className="h-6 w-6 p-0 text-slate-400 hover:text-rose-600"
                          title="Cancel Leave"
                        >
                          <XCircle className="w-3.5 h-3.5" />
                        </Button>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="flex justify-end pt-2 border-t border-slate-100">
            <Button size="sm" variant="outline" onClick={() => setLeaveModalOpen(false)}>
              Close
            </Button>
          </div>
        </div>
      </Dialog>

      {/* =========================================================================
          DIALOG 5: DEACTIVATE / ARCHIVE CONFIRMATION
         ========================================================================= */}
      <ConfirmDialog
        isOpen={archiveModalOpen}
        onClose={() => setArchiveModalOpen(false)}
        onConfirm={handleArchiveConfirm}
        title={`Deactivate ${staffToArchive?.display_name}?`}
        description="This will safely remove the staff member from the booking calendar and receptionist roster while guaranteeing all historic appointment records, payment logs, and service history remain completely uncorrupted."
        confirmText={isSubmitting ? "Deactivating..." : "Deactivate Staff"}
        variant="destructive"
      />

      {/* =========================================================================
          DIALOG 6: PUBLIC WHATSAPP & BOOKING ROSTER PREVIEW
         ========================================================================= */}
      <Dialog
        isOpen={previewModalOpen}
        onClose={() => setPreviewModalOpen(false)}
        title="WhatsApp Bot & Online Booking Staff Roster"
        description="This is the exact active stylist list available to clients during self-service online booking and WhatsApp AI receptionist interactions."
        className="max-w-xl"
      >
        <div className="space-y-4 pt-2">
          {isLoadingPreview ? (
            <div className="space-y-3 py-6">
              <Skeleton className="w-full h-12" />
              <Skeleton className="w-full h-24" />
            </div>
          ) : (
            <div className="space-y-3 max-h-[60vh] overflow-y-auto pr-1">
              <div className="bg-emerald-50 border border-emerald-200 rounded-xl p-3 flex items-center gap-3">
                <div className="p-2 bg-emerald-600 text-white rounded-lg">
                  <ExternalLink className="w-5 h-5" />
                </div>
                <div>
                  <div className="font-semibold text-emerald-950 text-xs">
                    Public Endpoint: /api/v1/public/branches/{activeBranch?.id}/staff
                  </div>
                  <div className="text-[11px] text-emerald-700">
                    Accessible by external bots, WhatsApp Cloud Webhook, and guest booking widget without staff credentials.
                  </div>
                </div>
              </div>

              {publicStaffPreview.map((st) => (
                <div
                  key={st.staff_id}
                  className="p-3 bg-white border border-slate-200 rounded-xl flex items-center justify-between"
                >
                  <div className="flex items-center gap-3">
                    {st.photo_url ? (
                      <img
                        src={st.photo_url}
                        alt={st.display_name}
                        className="w-11 h-11 rounded-full object-cover border border-slate-200"
                      />
                    ) : (
                      <div className="w-11 h-11 rounded-full bg-rose-50 text-rose-600 font-bold flex items-center justify-center">
                        {st.display_name.charAt(0)}
                      </div>
                    )}
                    <div>
                      <div className="font-semibold text-slate-900 text-xs">{st.display_name}</div>
                      <div className="text-[11px] text-rose-600 font-medium">{st.designation}</div>
                      {st.bio && <div className="text-[10px] text-slate-500 line-clamp-1">{st.bio}</div>}
                    </div>
                  </div>

                  <Badge variant="outline" className="text-[10px] bg-slate-50">
                    {st.supported_branch_service_ids.length} Qualified Services
                  </Badge>
                </div>
              ))}
            </div>
          )}

          <div className="flex justify-end pt-2 border-t border-slate-100">
            <Button size="sm" variant="outline" onClick={() => setPreviewModalOpen(false)}>
              Close Preview
            </Button>
          </div>
        </div>
      </Dialog>
    </div>
  );
}
