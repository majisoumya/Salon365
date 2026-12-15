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

interface StaffDirectoryBranchAssignment {
  branch_id?: string | null;
  branch_name?: string | null;
  role: string;
}

interface StaffDirectoryItem {
  entry_id: string;
  staff_id?: string | null;
  user_id?: string | null;
  organization_id: string;
  branch_id?: string | null;
  branch_name?: string | null;
  assigned_branches: StaffDirectoryBranchAssignment[];
  role: "branch_manager" | "receptionist" | "stylist" | "owner";
  display_name: string;
  email?: string | null;
  phone?: string | null;
  photo_url?: string | null;
  bio?: string | null;
  designation: string;
  is_bookable: boolean;
  account_is_active?: boolean | null;
  employment_is_active: boolean;
  services_count: number;
  schedules: ScheduleItem[];
  leave_records: StaffLeaveItem[];
  created_at: string;
}

interface StaffDirectoryResponse {
  items: StaffDirectoryItem[];
  total: number;
  counts_by_role: {
    all?: number;
    stylist?: number;
    receptionist?: number;
    branch_manager?: number;
  };
  limit: number;
  offset: number;
}

const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const ROLE_LABELS: Record<string, string> = {
  branch_manager: "Branch Manager",
  receptionist: "Receptionist",
  stylist: "Stylist",
  owner: "Owner",
};
const DIRECTORY_PAGE_SIZE = 15;

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || "/api/v1";

export default function StaffManagementPage() {
  const { token, hasPermission, isOwner } = useAuth();
  const { activeBranch, branches, fetchWithBranch } = useBranch();
  const { showToast } = useToast();

  const canManage = isOwner || hasPermission("staff.manage");

  // State
  const [directoryItems, setDirectoryItems] = useState<StaffDirectoryItem[]>([]);
  const [directoryTotal, setDirectoryTotal] = useState(0);
  const [countsByRole, setCountsByRole] = useState<{
    all: number;
    stylist: number;
    receptionist: number;
    branch_manager: number;
  }>({ all: 0, stylist: 0, receptionist: 0, branch_manager: 0 });
  const [selectedBranchScope, setSelectedBranchScope] = useState<string>("active");
  const [roleFilter, setRoleFilter] = useState<"all" | "stylist" | "receptionist" | "branch_manager">("all");
  const [viewMode, setViewMode] = useState<"directory" | "schedule">("directory");
  const [isLoading, setIsLoading] = useState(true);
  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<"all" | "active" | "inactive">("all");
  const [accountStatusFilter, setAccountStatusFilter] = useState<"all" | "active" | "inactive">("all");
  const [page, setPage] = useState(0);

  const [detailEntry, setDetailEntry] = useState<StaffDirectoryItem | null>(null);
  const [detailServices, setDetailServices] = useState<StaffAssignedService[]>([]);
  const [detailLoading, setDetailLoading] = useState(false);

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

  const effectiveBranchId =
    selectedBranchScope === "all"
      ? null
      : selectedBranchScope === "active"
      ? activeBranch?.id || null
      : selectedBranchScope;

  // 1. Fetch Role-Based Staff Directory & Branch Services
  const loadStaffData = useCallback(async () => {
    if (!token) return;
    setIsLoading(true);
    try {
      const params = new URLSearchParams();
      if (effectiveBranchId) params.set("branch_id", effectiveBranchId);
      if (roleFilter !== "all") params.set("role", roleFilter);
      if (accountStatusFilter !== "all") params.set("account_status", accountStatusFilter);
      if (statusFilter !== "all") params.set("employment_status", statusFilter);
      if (searchQuery.trim()) params.set("search", searchQuery.trim());
      params.set("limit", String(DIRECTORY_PAGE_SIZE));
      params.set("offset", String(page * DIRECTORY_PAGE_SIZE));

      const svcBranchId = effectiveBranchId || activeBranch?.id;
      const [res, srvRes] = await Promise.all([
        fetchWithBranch(`${API_BASE_URL}/staff/directory?${params.toString()}`),
        svcBranchId
          ? fetchWithBranch(`${API_BASE_URL}/branches/${svcBranchId}/services`)
          : Promise.resolve(null),
      ]);

      if (res.ok) {
        const dirData: StaffDirectoryResponse = await res.json();
        setDirectoryItems(dirData.items || []);
        setDirectoryTotal(dirData.total || 0);
        setCountsByRole({
          all: dirData.counts_by_role?.all ?? 0,
          stylist: dirData.counts_by_role?.stylist ?? 0,
          receptionist: dirData.counts_by_role?.receptionist ?? 0,
          branch_manager: dirData.counts_by_role?.branch_manager ?? 0,
        });
      }
      if (srvRes && srvRes.ok) {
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
    } catch {
      showToast("Failed to load staff directory.", "error", "Network Error");
    } finally {
      setIsLoading(false);
    }
  }, [
    token,
    effectiveBranchId,
    activeBranch?.id,
    roleFilter,
    accountStatusFilter,
    statusFilter,
    searchQuery,
    page,
    fetchWithBranch,
    showToast,
  ]);

  useEffect(() => {
    setPage(0);
  }, [effectiveBranchId, roleFilter, accountStatusFilter, statusFilter, searchQuery]);

  useEffect(() => {
    loadStaffData();
  }, [loadStaffData]);

  const directoryEntryToStaffSummary = (entry: StaffDirectoryItem, resolvedStaffId?: string): StaffSummary => ({
    id: resolvedStaffId || entry.staff_id || "",
    organization_id: entry.organization_id,
    branch_id: entry.branch_id || effectiveBranchId || activeBranch?.id || "",
    branch_name: entry.branch_name,
    display_name: entry.display_name,
    phone: entry.phone,
    photo_url: entry.photo_url,
    bio: entry.bio,
    designation: entry.designation,
    is_bookable: entry.is_bookable,
    is_active: entry.employment_is_active,
    user_id: entry.user_id,
    services_count: entry.services_count,
    created_at: entry.created_at,
    updated_at: entry.created_at,
  });

  const ensureStaffSummaryForEntry = async (entry: StaffDirectoryItem): Promise<StaffSummary | null> => {
    if (entry.staff_id) {
      return directoryEntryToStaffSummary(entry);
    }
    const targetBranchId = entry.branch_id || effectiveBranchId || activeBranch?.id;
    if (!entry.user_id || !targetBranchId) {
      showToast("Assign a branch to this user before configuring shifts.", "warning", "Branch Required");
      return null;
    }
    try {
      const res = await fetchWithBranch(`${API_BASE_URL}/staff/ensure-profile`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ user_id: entry.user_id, branch_id: targetBranchId }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        showToast(err?.error?.message || "Could not prepare schedule profile.", "error", "Error");
        return null;
      }
      const created = await res.json();
      await loadStaffData();
      return directoryEntryToStaffSummary(entry, created.id);
    } catch {
      showToast("Network error preparing schedule profile.", "error", "Error");
      return null;
    }
  };

  const handleOpenDetail = async (entry: StaffDirectoryItem) => {
    setDetailEntry(entry);
    setDetailServices([]);
    if (entry.role === "stylist" && entry.staff_id) {
      setDetailLoading(true);
      try {
        const res = await fetchWithBranch(`${API_BASE_URL}/staff/${entry.staff_id}/services`);
        if (res.ok) {
          setDetailServices(await res.json());
        }
      } finally {
        setDetailLoading(false);
      }
    }
  };

  const handleToggleAccountStatus = async (entry: StaffDirectoryItem) => {
    if (!entry.user_id || entry.account_is_active === null || entry.account_is_active === undefined) return;
    const nextActive = !entry.account_is_active;
    try {
      const res = await fetchWithBranch(`${API_BASE_URL}/users/${entry.user_id}/status`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ is_active: nextActive }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        showToast(err?.error?.message || "Failed to update account status.", "error", "Error");
        return;
      }
      showToast(
        `${entry.display_name} account ${nextActive ? "activated" : "deactivated"}.`,
        "success",
        "Account Updated"
      );
      setDetailEntry((prev) => (prev ? { ...prev, account_is_active: nextActive } : null));
      await loadStaffData();
    } catch {
      showToast("Network error updating account status.", "error", "Error");
    }
  };

  // Metrics computation
  const metrics = useMemo(() => {
    return {
      total: countsByRole.all,
      stylists: countsByRole.stylist,
      receptionists: countsByRole.receptionist,
      managers: countsByRole.branch_manager,
    };
  }, [countsByRole]);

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
          <div className="flex items-center gap-2 flex-wrap">
            <h1 className="text-2xl font-serif font-bold text-slate-900 tracking-tight">
              Staff Directory & Role Schedules
            </h1>
            <Badge variant="outline" className="bg-rose-50 text-rose-700 border-rose-200">
              All Roles
            </Badge>
          </div>
          <p className="text-sm text-slate-500 mt-1">
            View and manage Branch Managers, Receptionists, and Stylists across authorized branches.
          </p>
        </div>

        {/* Global Action Buttons */}
        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-lg border border-slate-200 bg-slate-50 p-0.5">
            <button
              type="button"
              onClick={() => setViewMode("directory")}
              className={`px-3 py-1 text-xs font-semibold rounded-md transition-colors cursor-pointer ${
                viewMode === "directory"
                  ? "bg-white text-slate-900 shadow-xs"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              Staff Directory
            </button>
            <button
              type="button"
              onClick={() => setViewMode("schedule")}
              className={`px-3 py-1 text-xs font-semibold rounded-md transition-colors cursor-pointer ${
                viewMode === "schedule"
                  ? "bg-white text-slate-900 shadow-xs"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              Role-Based Schedules
            </button>
          </div>

          <Button
            variant="outline"
            size="sm"
            onClick={openPublicPreview}
            className="border-slate-200 text-slate-700 hover:bg-slate-50"
          >
            <Eye className="w-4 h-4 mr-1.5 text-slate-500" />
            Public Preview
          </Button>

          {canManage && (
            <Button
              size="sm"
              onClick={openCreateModal}
              className="bg-rose-600 hover:bg-rose-700 text-white shadow-sm"
            >
              <Plus className="w-4 h-4 mr-1.5" />
              Add Stylist Profile
            </Button>
          )}
        </div>
      </div>

      {/* 2. Stat Summary Cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard
          title="All Operational Staff"
          value={metrics.total}
          icon={<Users className="w-5 h-5 text-rose-600" />}
          change={
            effectiveBranchId
              ? branches.find((b) => b.id === effectiveBranchId)?.name || activeBranch?.name || "Selected Branch"
              : "All Authorized Branches"
          }
          trend="neutral"
        />
        <StatCard
          title="Stylists"
          value={metrics.stylists}
          icon={<Scissors className="w-5 h-5 text-emerald-600" />}
          change="Service-bookable professionals"
          trend="up"
        />
        <StatCard
          title="Receptionists"
          value={metrics.receptionists}
          icon={<UserCheck className="w-5 h-5 text-sky-600" />}
          change="Front-desk & booking operations"
          trend="neutral"
        />
        <StatCard
          title="Branch Managers"
          value={metrics.managers}
          icon={<ShieldCheck className="w-5 h-5 text-indigo-600" />}
          change="Branch leadership & oversight"
          trend="neutral"
        />
      </div>

      {/* 3. Role Filter Tabs + Branch & Status Toolbar */}
      <div className="bg-white p-4 rounded-xl border border-slate-200/80 shadow-sm space-y-3">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-1.5">
            {(
              [
                ["all", "All Staff", countsByRole.all],
                ["stylist", "Stylists", countsByRole.stylist],
                ["receptionist", "Receptionists", countsByRole.receptionist],
                ["branch_manager", "Branch Managers", countsByRole.branch_manager],
              ] as const
            ).map(([key, label, count]) => (
              <button
                key={key}
                type="button"
                onClick={() => setRoleFilter(key)}
                className={`px-3 py-1.5 rounded-lg text-xs font-semibold border transition-colors cursor-pointer ${
                  roleFilter === key
                    ? "bg-rose-600 text-white border-rose-600"
                    : "bg-slate-50 text-slate-600 border-slate-200 hover:bg-slate-100"
                }`}
              >
                {label} ({count})
              </button>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <select
              value={selectedBranchScope}
              onChange={(e) => setSelectedBranchScope(e.target.value)}
              aria-label="Filter by branch"
              className="text-xs bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1.5 text-slate-700 focus:outline-none focus:ring-1 focus:ring-rose-500"
            >
              <option value="all">All Authorized Branches</option>
              {activeBranch && (
                <option value="active">Current Branch: {activeBranch.name}</option>
              )}
              {branches.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name} ({b.city})
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="flex flex-col sm:flex-row items-center justify-between gap-3 pt-2 border-t border-slate-100">
          <div className="relative w-full sm:w-80">
            <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
            <input
              type="text"
              placeholder="Search by name, email, phone, or designation..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="w-full pl-9 pr-3 py-1.5 text-xs rounded-lg border border-slate-200 focus:outline-none focus:ring-1 focus:ring-rose-500 bg-slate-50/50"
            />
          </div>

          <div className="flex flex-wrap items-center gap-2 w-full sm:w-auto justify-end">
            <select
              value={accountStatusFilter}
              onChange={(e: any) => setAccountStatusFilter(e.target.value)}
              aria-label="Filter by account status"
              className="text-xs bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1.5 text-slate-700 focus:outline-none focus:ring-1 focus:ring-rose-500"
            >
              <option value="all">All Account Statuses</option>
              <option value="active">Account Active</option>
              <option value="inactive">Account Inactive</option>
            </select>

            <select
              value={statusFilter}
              onChange={(e: any) => setStatusFilter(e.target.value)}
              aria-label="Filter by employment status"
              className="text-xs bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1.5 text-slate-700 focus:outline-none focus:ring-1 focus:ring-rose-500"
            >
              <option value="all">All Employment</option>
              <option value="active">Active Staff</option>
              <option value="inactive">Inactive Staff</option>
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
      </div>

      {/* 5. Directory or Role-Based Schedule View */}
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
      ) : directoryItems.length === 0 ? (
        <EmptyState
          title="No staff members found"
          description={
            searchQuery || roleFilter !== "all"
              ? "No staff members match the selected branch, role, or search filters."
              : "Add stylists here or create Branch Manager / Receptionist accounts in Roles & Permissions."
          }
          actionLabel={canManage && !searchQuery ? "Add Stylist Profile" : undefined}
          onAction={canManage && !searchQuery ? openCreateModal : undefined}
        />
      ) : viewMode === "schedule" ? (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {directoryItems.map((entry) => {
            const workDaysCount = new Set(
              (entry.schedules || []).filter((s) => s.kind === "work").map((s) => s.weekday)
            ).size;
            return (
              <Card key={entry.entry_id} className="border-slate-200/80 shadow-xs">
                <CardHeader className="pb-3 flex flex-row items-start justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-2 flex-wrap">
                      <CardTitle className="text-sm font-bold text-slate-900">
                        {entry.display_name}
                      </CardTitle>
                      <Badge
                        variant="outline"
                        className={
                          entry.role === "branch_manager"
                            ? "bg-indigo-50 text-indigo-700 border-indigo-200"
                            : entry.role === "receptionist"
                            ? "bg-sky-50 text-sky-700 border-sky-200"
                            : "bg-emerald-50 text-emerald-700 border-emerald-200"
                        }
                      >
                        {ROLE_LABELS[entry.role] || entry.role}
                      </Badge>
                      <Badge variant="outline" className="bg-slate-50 text-slate-600 border-slate-200">
                        {entry.role === "stylist"
                          ? entry.is_bookable
                            ? "Client-Bookable"
                            : "Stylist Off-Calendar"
                          : entry.role === "receptionist"
                          ? "Front-Desk Shifts"
                          : "Management Hours"}
                      </Badge>
                    </div>
                    <p className="text-[11px] text-slate-500 mt-0.5">
                      {entry.branch_name || "Organization-wide"} · {workDaysCount} working day{workDaysCount === 1 ? "" : "s"}/week
                      {entry.role === "stylist" ? ` · ${entry.services_count} assigned services` : ""}
                    </p>
                  </div>
                  <div className="flex items-center gap-1.5">
                    {canManage && (
                      <>
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={async () => {
                            const sum = await ensureStaffSummaryForEntry(entry);
                            if (sum) openScheduleModal(sum);
                          }}
                          className="h-7 px-2 text-xs border-slate-200"
                        >
                          <CalendarDays className="w-3.5 h-3.5 mr-1" />
                          {entry.role === "stylist" ? "Shifts" : "Hours"}
                        </Button>
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={async () => {
                            const sum = await ensureStaffSummaryForEntry(entry);
                            if (sum) openLeaveModal(sum);
                          }}
                          className="h-7 px-2 text-xs border-slate-200"
                        >
                          <Coffee className="w-3.5 h-3.5 mr-1" />
                          Leave
                        </Button>
                      </>
                    )}
                  </div>
                </CardHeader>
                <CardContent className="space-y-2 text-xs">
                  {(!entry.schedules || entry.schedules.length === 0) ? (
                    <div className="rounded-lg border border-dashed border-slate-200 p-3 text-slate-500 text-center">
                      No weekly shifts configured yet. Click{" "}
                      <strong>{entry.role === "stylist" ? "Shifts" : "Hours"}</strong> to assign working hours.
                    </div>
                  ) : (
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
                      {WEEKDAYS.map((dayName, idx) => {
                        const dayItems = entry.schedules.filter((s) => s.weekday === idx);
                        const works = dayItems.filter((s) => s.kind === "work");
                        const breaks = dayItems.filter((s) => s.kind === "break");
                        return (
                          <div
                            key={dayName}
                            className="rounded-lg border border-slate-100 bg-slate-50/60 px-2.5 py-1.5 flex items-center justify-between gap-2"
                          >
                            <span className="font-medium text-slate-700">{dayName.slice(0, 3)}</span>
                            {works.length > 0 ? (
                              <div className="text-right">
                                <span className="text-slate-900 font-semibold">
                                  {works.map((w) => `${w.start_time}-${w.end_time}`).join(", ")}
                                </span>
                                {breaks.length > 0 && (
                                  <span className="block text-[10px] text-slate-400">
                                    Brk: {breaks.map((b) => `${b.start_time}-${b.end_time}`).join(", ")}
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
                  )}
                </CardContent>
              </Card>
            );
          })}
        </div>
      ) : (
        <div className="bg-white rounded-xl border border-slate-200/80 shadow-xs overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs border-collapse">
              <thead>
                <tr className="bg-slate-50/80 text-slate-600 font-semibold border-b border-slate-200">
                  <th className="py-3 px-4">Staff Member</th>
                  <th className="py-3 px-4">Role</th>
                  <th className="py-3 px-4">Assigned Branch</th>
                  <th className="py-3 px-4">Contact</th>
                  <th className="py-3 px-4">Schedule / Role Info</th>
                  <th className="py-3 px-4">Account Status</th>
                  <th className="py-3 px-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {directoryItems.map((entry) => {
                  const workDays = new Set(
                    (entry.schedules || []).filter((s) => s.kind === "work").map((s) => s.weekday)
                  ).size;
                  return (
                    <tr key={entry.entry_id} className="hover:bg-slate-50/60 transition-colors">
                      <td className="py-3.5 px-4">
                        <div className="flex items-center gap-3">
                          {entry.photo_url ? (
                            <img
                              src={entry.photo_url}
                              alt={entry.display_name}
                              className="w-9 h-9 rounded-full object-cover border border-slate-200"
                            />
                          ) : (
                            <div className="w-9 h-9 rounded-full bg-rose-100 border border-rose-200 flex items-center justify-center text-rose-700 font-bold text-xs">
                              {entry.display_name.charAt(0).toUpperCase()}
                            </div>
                          )}
                          <div>
                            <button
                              type="button"
                              onClick={() => handleOpenDetail(entry)}
                              className="font-semibold text-slate-900 text-sm hover:text-rose-600 text-left cursor-pointer"
                            >
                              {entry.display_name}
                            </button>
                            <div className="text-[11px] text-slate-500">{entry.designation}</div>
                          </div>
                        </div>
                      </td>

                      <td className="py-3.5 px-4">
                        <Badge
                          variant="outline"
                          className={
                            entry.role === "branch_manager"
                              ? "bg-indigo-50 text-indigo-700 border-indigo-200"
                              : entry.role === "receptionist"
                              ? "bg-sky-50 text-sky-700 border-sky-200"
                              : "bg-emerald-50 text-emerald-700 border-emerald-200"
                          }
                        >
                          {ROLE_LABELS[entry.role] || entry.role}
                        </Badge>
                      </td>

                      <td className="py-3.5 px-4 text-slate-700">
                        <div className="font-medium">{entry.branch_name || "All Branches"}</div>
                        {entry.assigned_branches.length > 1 && (
                          <div className="text-[10px] text-slate-400">
                            +{entry.assigned_branches.length - 1} more branch assignment
                          </div>
                        )}
                      </td>

                      <td className="py-3.5 px-4 text-slate-600 space-y-0.5">
                        {entry.email && <div className="text-[11px]">{entry.email}</div>}
                        {entry.phone ? (
                          <div className="flex items-center gap-1 text-[11px]">
                            <Phone className="w-3 h-3 text-slate-400" />
                            {entry.phone}
                          </div>
                        ) : (
                          !entry.email && <span className="text-slate-400 italic">No contact</span>
                        )}
                      </td>

                      <td className="py-3.5 px-4">
                        {entry.role === "stylist" ? (
                          <div className="space-y-1">
                            <span className="inline-block text-[11px] font-medium text-indigo-700 bg-indigo-50 px-2 py-0.5 rounded border border-indigo-200">
                              {entry.services_count} Service{entry.services_count === 1 ? "" : "s"}
                            </span>
                            <div className="text-[10px] text-slate-500">
                              {workDays} shift day{workDays === 1 ? "" : "s"}/wk ·{" "}
                              {entry.is_bookable ? "Bookable" : "Off-calendar"}
                            </div>
                          </div>
                        ) : (
                          <div className="text-[11px] text-slate-600">
                            <div>
                              {entry.role === "receptionist" ? "Front-Desk Shifts" : "Management Hours"}
                            </div>
                            <div className="text-[10px] text-slate-400">
                              {workDays > 0 ? `${workDays} working day${workDays === 1 ? "" : "s"}/wk` : "No shifts set"}
                            </div>
                          </div>
                        )}
                      </td>

                      <td className="py-3.5 px-4">
                        <div className="space-y-0.5">
                          {entry.account_is_active === true && (
                            <span className="text-emerald-600 font-medium text-xs block">Account Active</span>
                          )}
                          {entry.account_is_active === false && (
                            <span className="text-rose-600 font-medium text-xs block">Account Inactive</span>
                          )}
                          {entry.account_is_active === null && (
                            <span className="text-slate-400 text-[11px] block">Profile Only</span>
                          )}
                          <span className="text-[10px] text-slate-400">
                            Employment: {entry.employment_is_active ? "Active" : "Inactive"}
                          </span>
                        </div>
                      </td>

                      <td className="py-3.5 px-4 text-right">
                        <div className="flex items-center justify-end gap-1.5">
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => handleOpenDetail(entry)}
                            className="h-7 px-2 text-xs border-slate-200"
                          >
                            <Eye className="w-3.5 h-3.5 mr-1" />
                            View
                          </Button>
                          {canManage && (
                            <>
                              <Button
                                variant="outline"
                                size="sm"
                                onClick={async () => {
                                  const sum = await ensureStaffSummaryForEntry(entry);
                                  if (sum) openScheduleModal(sum);
                                }}
                                className="h-7 px-2 text-xs border-slate-200 hover:bg-rose-50 hover:text-rose-700"
                              >
                                <CalendarDays className="w-3.5 h-3.5 mr-1" />
                                Shifts
                              </Button>

                              {entry.role === "stylist" && entry.staff_id && (
                                <Button
                                  variant="outline"
                                  size="sm"
                                  onClick={() => openServicesModal(directoryEntryToStaffSummary(entry))}
                                  className="h-7 px-2 text-xs border-slate-200 hover:bg-rose-50 hover:text-rose-700"
                                >
                                  <Scissors className="w-3.5 h-3.5 mr-1" />
                                  Skills
                                </Button>
                              )}

                              <Button
                                variant="outline"
                                size="sm"
                                onClick={async () => {
                                  const sum = await ensureStaffSummaryForEntry(entry);
                                  if (sum) openLeaveModal(sum);
                                }}
                                className="h-7 px-2 text-xs border-slate-200 hover:bg-slate-100"
                              >
                                <Coffee className="w-3.5 h-3.5 mr-1" />
                                Leave
                              </Button>

                              {entry.staff_id && (
                                <Button
                                  variant="outline"
                                  size="sm"
                                  onClick={() => openEditModal(directoryEntryToStaffSummary(entry))}
                                  title="Edit Staff Profile"
                                  className="h-7 w-7 p-0 text-slate-600 border-slate-200 hover:bg-slate-100"
                                >
                                  <Edit3 className="w-3.5 h-3.5" />
                                </Button>
                              )}
                            </>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {/* Pagination */}
          {directoryTotal > DIRECTORY_PAGE_SIZE && (
            <div className="flex items-center justify-between px-4 py-3 border-t border-slate-100 text-xs text-slate-600">
              <span>
                Showing {page * DIRECTORY_PAGE_SIZE + 1}–
                {Math.min((page + 1) * DIRECTORY_PAGE_SIZE, directoryTotal)} of {directoryTotal}
              </span>
              <div className="flex items-center gap-2">
                <Button
                  variant="outline"
                  size="sm"
                  disabled={page === 0}
                  onClick={() => setPage((p) => Math.max(0, p - 1))}
                >
                  Previous
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  disabled={(page + 1) * DIRECTORY_PAGE_SIZE >= directoryTotal}
                  onClick={() => setPage((p) => p + 1)}
                >
                  Next
                </Button>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Role-Specific Staff Profile Modal */}
      <Dialog
        isOpen={Boolean(detailEntry)}
        onClose={() => setDetailEntry(null)}
        title={detailEntry ? `${detailEntry.display_name} — ${ROLE_LABELS[detailEntry.role] || detailEntry.role}` : "Staff Profile"}
        description={detailEntry?.branch_name || "Assigned branch & role details"}
        className="max-w-xl"
      >
        {detailEntry && (
          <div className="space-y-4 pt-2 text-xs">
            <div className="grid grid-cols-2 gap-3 rounded-lg bg-slate-50 p-3 border border-slate-200">
              <div>
                <span className="text-slate-400 block">Role</span>
                <span className="font-semibold text-slate-900">
                  {ROLE_LABELS[detailEntry.role] || detailEntry.role}
                </span>
              </div>
              <div>
                <span className="text-slate-400 block">Assigned Branch(es)</span>
                <span className="font-semibold text-slate-900">
                  {detailEntry.assigned_branches.map((b) => b.branch_name || "All").join(", ") ||
                    detailEntry.branch_name ||
                    "—"}
                </span>
              </div>
              <div>
                <span className="text-slate-400 block">Email</span>
                <span className="font-medium text-slate-800">{detailEntry.email || "—"}</span>
              </div>
              <div>
                <span className="text-slate-400 block">Phone</span>
                <span className="font-medium text-slate-800">{detailEntry.phone || "—"}</span>
              </div>
              <div>
                <span className="text-slate-400 block">Account Status</span>
                <span className="font-semibold text-slate-900">
                  {detailEntry.account_is_active === null
                    ? "Profile only"
                    : detailEntry.account_is_active
                    ? "Active"
                    : "Deactivated"}
                </span>
              </div>
              <div>
                <span className="text-slate-400 block">Employment Status</span>
                <span className="font-semibold text-slate-900">
                  {detailEntry.employment_is_active ? "Active" : "Inactive"}
                </span>
              </div>
            </div>

            {detailEntry.role === "stylist" && (
              <div className="space-y-1.5">
                <h4 className="font-semibold text-slate-800">Assigned Services</h4>
                {detailLoading ? (
                  <Skeleton className="h-10 w-full" />
                ) : detailServices.length === 0 ? (
                  <p className="text-slate-500">No services assigned yet.</p>
                ) : (
                  <div className="flex flex-wrap gap-1.5">
                    {detailServices.map((s) => (
                      <Badge key={s.branch_service_id} variant="outline" className="bg-indigo-50 text-indigo-700 border-indigo-200">
                        {s.service_name} ({s.effective_duration_min}m)
                      </Badge>
                    ))}
                  </div>
                )}
              </div>
            )}

            <div className="space-y-1.5">
              <h4 className="font-semibold text-slate-800">
                {detailEntry.role === "stylist"
                  ? "Stylist Working Hours & Breaks"
                  : detailEntry.role === "receptionist"
                  ? "Front-Desk Shifts & Breaks"
                  : "Management Working Hours"}
              </h4>
              {(!detailEntry.schedules || detailEntry.schedules.length === 0) ? (
                <p className="text-slate-500">No working hours configured.</p>
              ) : (
                <div className="grid grid-cols-2 gap-1.5">
                  {WEEKDAYS.map((dayName, idx) => {
                    const works = detailEntry.schedules.filter((s) => s.weekday === idx && s.kind === "work");
                    return (
                      <div key={dayName} className="rounded border border-slate-200 px-2.5 py-1 flex justify-between">
                        <span className="font-medium text-slate-700">{dayName.slice(0, 3)}</span>
                        <span className="text-slate-900">
                          {works.length > 0 ? works.map((w) => `${w.start_time}-${w.end_time}`).join(", ") : "Off"}
                        </span>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 pt-3 border-t border-slate-200">
              <div className="flex items-center gap-2">
                {detailEntry.user_id && detailEntry.account_is_active !== null && canManage && (
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => handleToggleAccountStatus(detailEntry)}
                  >
                    {detailEntry.account_is_active ? "Deactivate Account" : "Activate Account"}
                  </Button>
                )}
                <a
                  href="/roles"
                  className="text-xs font-semibold text-rose-600 hover:underline inline-flex items-center gap-1"
                >
                  <ShieldCheck className="w-3.5 h-3.5" />
                  Manage Role & Permissions
                </a>
              </div>
              <Button variant="outline" size="sm" onClick={() => setDetailEntry(null)}>
                Close
              </Button>
            </div>
          </div>
        )}
      </Dialog>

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
