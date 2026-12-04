"use client";

import React, { useEffect, useState, useMemo, useCallback } from "react";
import { useAuth } from "@/lib/auth-context";
import { useBranch } from "@/lib/branch-context";
import { useToast } from "@/components/ui/toast";
import {
  Calendar as CalendarIcon,
  Clock,
  User,
  Users,
  Search,
  Plus,
  Phone,
  Scissors,
  CheckCircle2,
  XCircle,
  AlertCircle,
  AlertTriangle,
  RotateCcw,
  ChevronLeft,
  ChevronRight,
  Filter,
  DollarSign,
  History,
  FileText,
  Building2,
  ArrowRight,
  Play,
  CheckCheck,
  Ban,
  CalendarDays,
  ListFilter,
  Sparkles,
  ExternalLink,
  Info,
  CreditCard,
  Link2,
  Copy,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader, CardTitle, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Skeleton } from "@/components/ui/skeleton";
import { StatCard } from "@/components/ui/stat-card";

// ============================================================================
// TYPES & DATA CONTRACTS
// ============================================================================

export type AppointmentStatus =
  | "pending_payment"
  | "confirmed"
  | "checked_in"
  | "in_service"
  | "completed"
  | "cancelled"
  | "no_show"
  | "expired";

interface ServiceLineSummary {
  id: string;
  service_id: string;
  service_name: string;
  staff_id: string;
  staff_name: string;
  starts_at: string;
  ends_at: string;
  buffer_before_min: number;
  buffer_after_min: number;
  duration_min: number;
  price: string;
  status: string;
}

interface StatusHistoryItem {
  id: string;
  from_status?: string | null;
  to_status: string;
  changed_by_type: string;
  reason?: string | null;
  created_at: string;
}

interface AppointmentItem {
  id: string;
  organization_id: string;
  branch_id: string;
  branch_name?: string | null;
  customer_id: string;
  customer_name?: string | null;
  customer_phone?: string | null;
  status: AppointmentStatus;
  source: string;
  start_at: string;
  end_at: string;
  grand_total: string;
  advance_required: string;
  advance_paid: string;
  balance_due: string;
  notes?: string | null;
  version: number;
  services_count: number;
  primary_service_name?: string | null;
  primary_staff_name?: string | null;
  primary_staff_id?: string | null;
  services: ServiceLineSummary[];
  created_at: string;
  updated_at: string;
}

interface AppointmentDetail extends AppointmentItem {
  subtotal: string;
  discount_total: string;
  surge_total: string;
  tax_total: string;
  wallet_applied: string;
  pricing_snapshot?: any;
  cancelled_at?: string | null;
  cancel_reason?: string | null;
  completed_at?: string | null;
  status_history: StatusHistoryItem[];
}

interface BranchStaff {
  id: string;
  display_name: string;
  designation?: string | null;
  is_active: boolean;
  is_bookable: boolean;
}

interface BranchCatalogService {
  id: string;
  service_id: string;
  service_name?: string;
  service?: {
    id: string;
    name: string;
    category_id?: string;
  };
  base_price: string;
  duration_min: number;
  buffer_before_min?: number;
  buffer_after_min?: number;
  is_active: boolean;
}

interface CustomerOption {
  id: string;
  full_name: string;
  phone_e164: string;
  is_sensitive?: boolean;
}

// Status Visual Config
const STATUS_CONFIG: Record<
  AppointmentStatus,
  { label: string; badgeVariant: "default" | "primary" | "success" | "warning" | "destructive" | "outline" | "muted"; bg: string; border: string; text: string }
> = {
  pending_payment: {
    label: "Pending Deposit",
    badgeVariant: "warning",
    bg: "bg-amber-500/10 dark:bg-amber-500/20",
    border: "border-amber-500/40",
    text: "text-amber-700 dark:text-amber-400",
  },
  confirmed: {
    label: "Confirmed",
    badgeVariant: "primary",
    bg: "bg-blue-500/10 dark:bg-blue-500/20",
    border: "border-blue-500/40",
    text: "text-blue-700 dark:text-blue-400",
  },
  checked_in: {
    label: "Checked In",
    badgeVariant: "default",
    bg: "bg-purple-500/10 dark:bg-purple-500/20",
    border: "border-purple-500/40",
    text: "text-purple-700 dark:text-purple-400",
  },
  in_service: {
    label: "In Service",
    badgeVariant: "success",
    bg: "bg-emerald-500/15 dark:bg-emerald-500/25",
    border: "border-emerald-500/50",
    text: "text-emerald-700 dark:text-emerald-400",
  },
  completed: {
    label: "Completed",
    badgeVariant: "muted",
    bg: "bg-zinc-500/10 dark:bg-zinc-500/20",
    border: "border-zinc-500/30",
    text: "text-zinc-700 dark:text-zinc-400",
  },
  cancelled: {
    label: "Cancelled",
    badgeVariant: "destructive",
    bg: "bg-red-500/10 dark:bg-red-500/20",
    border: "border-red-500/30",
    text: "text-red-700 dark:text-red-400",
  },
  no_show: {
    label: "No Show",
    badgeVariant: "destructive",
    bg: "bg-rose-500/15 dark:bg-rose-500/25",
    border: "border-rose-500/40",
    text: "text-rose-700 dark:text-rose-400",
  },
  expired: {
    label: "Expired",
    badgeVariant: "muted",
    bg: "bg-zinc-500/10 dark:bg-zinc-500/20",
    border: "border-zinc-500/30",
    text: "text-zinc-500 dark:text-zinc-500",
  },
};

function toLocalDateStr(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function parseLocalDate(dateStr: string): Date {
  const [y, m, d] = dateStr.split("-").map(Number);
  return new Date(y, (m || 1) - 1, d || 1);
}

// ============================================================================
// COMPONENT
// ============================================================================

export default function AppointmentsPage() {
  const { user, hasPermission } = useAuth();
  const { branches, activeBranch, isLoadingBranches, fetchWithBranch } = useBranch();
  const { showToast } = useToast();
  const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || "/api/v1";

  // State: Navigation & Filters
  const [viewMode, setViewMode] = useState<"day" | "week" | "list">("week");
  const [selectedDate, setSelectedDate] = useState<string>(() => toLocalDateStr(new Date()));
  const [staffFilter, setStaffFilter] = useState<string>("all");
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [searchQuery, setSearchQuery] = useState<string>("");

  // State: Data
  const [appointments, setAppointments] = useState<AppointmentItem[]>([]);
  const [staffList, setStaffList] = useState<BranchStaff[]>([]);
  const [catalogServices, setCatalogServices] = useState<BranchCatalogService[]>([]);
  const [customers, setCustomers] = useState<CustomerOption[]>([]);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  // Modals
  const [selectedAppointmentId, setSelectedAppointmentId] = useState<string | null>(null);
  const [detailModalOpen, setDetailModalOpen] = useState<boolean>(false);
  const [appointmentDetail, setAppointmentDetail] = useState<AppointmentDetail | null>(null);
  const [isDetailLoading, setIsDetailLoading] = useState<boolean>(false);
  const [apptLoyalty, setApptLoyalty] = useState<any>(null);
  const [apptPackages, setApptPackages] = useState<any[]>([]);
  const [redeemPtsInput, setRedeemPtsInput] = useState<string>("");
  const [isBenefitSubmitting, setIsBenefitSubmitting] = useState<boolean>(false);
  const [branchProducts, setBranchProducts] = useState<any[]>([]);
  const [consumeSvcId, setConsumeSvcId] = useState<string | null>(null);
  const [consumeProdId, setConsumeProdId] = useState<string>("");
  const [consumeQty, setConsumeQty] = useState<string>("1");

  // New Booking Modal
  const [bookingModalOpen, setBookingModalOpen] = useState<boolean>(false);
  const [isBookingSubmitting, setIsBookingSubmitting] = useState<boolean>(false);
  const [bookingForm, setBookingForm] = useState({
    customerId: "",
    newCustomer: false,
    newCustomerName: "",
    newCustomerPhone: "",
    serviceId: "",
    staffId: "",
    timeSlot: "11:00",
    source: "dashboard",
    notes: "",
    isSensitive: false,
    overrideRestrictions: false,
    useWallet: true,
  });

  // Reschedule Modal
  const [rescheduleModalOpen, setRescheduleModalOpen] = useState<boolean>(false);
  const [rescheduleForm, setRescheduleForm] = useState({
    newDate: "",
    newTime: "11:00",
    newStaffId: "",
    reason: "",
  });
  const [isRescheduleSubmitting, setIsRescheduleSubmitting] = useState<boolean>(false);

  // Cancel Modal + Step 17 Policy Preview
  const [cancelModalOpen, setCancelModalOpen] = useState<boolean>(false);
  const [cancelReason, setCancelReason] = useState<string>("Client requested cancellation");
  const [cancelInitiatedBy, setCancelInitiatedBy] = useState<"customer" | "staff" | "salon">("customer");
  const [cancelResolution, setCancelResolution] = useState<"wallet_credit" | "refund_to_source">("wallet_credit");
  const [cancelForceMajeure, setCancelForceMajeure] = useState<boolean>(false);
  const [cancelPreview, setCancelPreview] = useState<{
    outcome: string;
    hours_before_start: string;
    total_committed_amount: string;
    credited_amount: string;
    refunded_amount: string;
    forfeited_amount: string;
    explanation: string;
    credit_expires_at?: string | null;
  } | null>(null);
  const [isEvaluatingCancel, setIsEvaluatingCancel] = useState<boolean>(false);
  const [isCancelSubmitting, setIsCancelSubmitting] = useState<boolean>(false);

  // Live Pricing Quote Preview (Admin Manual Booking)
  const [bookingQuote, setBookingQuote] = useState<{
    subtotal: string;
    discount_total: string;
    surge_total: string;
    grand_total: string;
    advance_required: string;
    wallet_available?: string;
    wallet_applied?: string;
    payable_now?: string;
    balance_due: string;
    applied_rules: { rule_name: string; rule_type: string; calculated_amount: string }[];
  } | null>(null);
  const [isQuoteLoading, setIsQuoteLoading] = useState<boolean>(false);

  // Counter / Offline Payment Modal & Advance Payment Link
  const [offlineModalOpen, setOfflineModalOpen] = useState<boolean>(false);
  const [offlineForm, setOfflineForm] = useState({
    amount: "",
    method: "upi" as "cash" | "upi" | "card" | "pos",
    notes: "",
  });
  const [isOfflineSubmitting, setIsOfflineSubmitting] = useState<boolean>(false);
  const [generatedPayLink, setGeneratedPayLink] = useState<string | null>(null);
  const [isGeneratingLink, setIsGeneratingLink] = useState<boolean>(false);

  const currentBranch = useMemo(
    () => activeBranch || branches[0],
    [branches, activeBranch]
  );

  // Permissions
  const canRead = hasPermission("appointments.read", currentBranch?.id);
  const canWrite = hasPermission("appointments.write", currentBranch?.id);
  const canStatus = hasPermission("appointments.status", currentBranch?.id);

  // ============================================================================
  // DATA FETCHING
  // ============================================================================

  const fetchStaffAndServices = useCallback(async () => {
    if (!currentBranch?.id) return;
    try {
      // 1. Fetch Staff
      const staffRes = await fetchWithBranch(`${API_BASE_URL}/branches/${currentBranch.id}/staff`);
      if (staffRes.ok) {
        const staffData: BranchStaff[] = await staffRes.json();
        setStaffList(staffData.filter((s) => s.is_active && s.is_bookable));
      }

      // 2. Fetch Branch Services
      const srvRes = await fetchWithBranch(`${API_BASE_URL}/branches/${currentBranch.id}/services`);
      if (srvRes.ok) {
        const srvData: BranchCatalogService[] = await srvRes.json();
        setCatalogServices(srvData.filter((s) => s.is_active));
      }

      // 3. Fetch Customers for Quick Picker
      const custRes = await fetchWithBranch(`${API_BASE_URL}/customers?limit=100`);
      if (custRes.ok) {
        const custData = await custRes.json();
        setCustomers(
          custData.map((c: any) => ({
            id: c.id,
            full_name: c.full_name,
            phone_e164: c.phone_e164,
            is_sensitive: c.is_sensitive,
          }))
        );
      }
    } catch (e) {
      console.error("Failed to load staff/services", e);
    }
  }, [currentBranch, fetchWithBranch, API_BASE_URL]);

  const fetchAppointments = useCallback(async () => {
    if (!currentBranch?.id) {
      if (!isLoadingBranches) {
        setIsLoading(false);
      }
      return;
    }
    setIsLoading(true);
    setError(null);
    try {
      let url = `${API_BASE_URL}/appointments?branch_id=${currentBranch.id}&limit=150`;

      if (viewMode === "day") {
        const startIso = new Date(`${selectedDate}T00:00:00`).toISOString();
        const endIso = new Date(`${selectedDate}T23:59:59.999`).toISOString();
        url += `&start_date=${encodeURIComponent(startIso)}&end_date=${encodeURIComponent(endIso)}`;
      }

      if (staffFilter !== "all") {
        url += `&staff_id=${staffFilter}`;
      }
      if (statusFilter !== "all") {
        url += `&status=${statusFilter}`;
      }
      if (searchQuery.trim()) {
        url += `&search=${encodeURIComponent(searchQuery.trim())}`;
      }

      const res = await fetchWithBranch(url);
      if (!res.ok) {
        const errJson = await res.json().catch(() => ({}));
        throw new Error(errJson.detail?.message || errJson.message || "Failed to load appointments");
      }
      const data: AppointmentItem[] = await res.json();
      setAppointments(data);
    } catch (err: any) {
      setError(err.message || "Network error loading appointments.");
    } finally {
      setIsLoading(false);
    }
  }, [currentBranch, isLoadingBranches, selectedDate, viewMode, staffFilter, statusFilter, searchQuery, fetchWithBranch, API_BASE_URL]);

  useEffect(() => {
    fetchStaffAndServices();
  }, [fetchStaffAndServices]);

  useEffect(() => {
    fetchAppointments();
  }, [fetchAppointments]);

  // Live Pricing Quote Effect for Admin Booking Modal
  useEffect(() => {
    if (!bookingModalOpen || !currentBranch?.id || !bookingForm.serviceId) {
      setBookingQuote(null);
      return;
    }
    let cancelled = false;
    async function loadQuote() {
      setIsQuoteLoading(true);
      try {
        const startsAtIso = new Date(`${selectedDate}T${bookingForm.timeSlot}:00`).toISOString();
        const res = await fetchWithBranch(`${API_BASE_URL}/pricing/quote`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            branch_id: currentBranch!.id,
            customer_id: !bookingForm.newCustomer && bookingForm.customerId ? bookingForm.customerId : undefined,
            use_wallet: !bookingForm.newCustomer && Boolean(bookingForm.customerId) && bookingForm.useWallet,
            services: [
              {
                service_id: bookingForm.serviceId,
                staff_id: bookingForm.staffId || undefined,
                starts_at: startsAtIso,
              },
            ],
          }),
        });
        if (res.ok && !cancelled) {
          setBookingQuote(await res.json());
        }
      } catch {
        // Ignore quote preview errors silently
      } finally {
        if (!cancelled) setIsQuoteLoading(false);
      }
    }
    loadQuote();
    return () => {
      cancelled = true;
    };
  }, [
    bookingModalOpen,
    currentBranch?.id,
    bookingForm.serviceId,
    bookingForm.staffId,
    bookingForm.customerId,
    bookingForm.newCustomer,
    bookingForm.useWallet,
    bookingForm.timeSlot,
    selectedDate,
    fetchWithBranch,
    API_BASE_URL,
  ]);

  // Step 17: Live Cancellation Eligibility Preview Effect
  useEffect(() => {
    if (!cancelModalOpen || !selectedAppointmentId) {
      setCancelPreview(null);
      return;
    }
    let cancelled = false;
    async function evaluateCancel() {
      setIsEvaluatingCancel(true);
      try {
        const res = await fetchWithBranch(`${API_BASE_URL}/cancellations/evaluate`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            appointment_id: selectedAppointmentId,
            initiated_by: cancelInitiatedBy,
            preferred_resolution: cancelResolution,
            force_majeure_override: cancelForceMajeure,
          }),
        });
        if (res.ok && !cancelled) {
          setCancelPreview(await res.json());
        }
      } catch {
        // Ignore silently
      } finally {
        if (!cancelled) setIsEvaluatingCancel(false);
      }
    }
    evaluateCancel();
    return () => {
      cancelled = true;
    };
  }, [
    cancelModalOpen,
    selectedAppointmentId,
    cancelInitiatedBy,
    cancelResolution,
    cancelForceMajeure,
    fetchWithBranch,
    API_BASE_URL,
  ]);

  // Load Appointment Details when viewing
  const loadAppointmentDetail = useCallback(async (appointmentId: string) => {
    setIsDetailLoading(true);
    setSelectedAppointmentId(appointmentId);
    setGeneratedPayLink(null);
    setDetailModalOpen(true);
    setApptLoyalty(null);
    setApptPackages([]);
    setRedeemPtsInput("");
    try {
      const res = await fetchWithBranch(`${API_BASE_URL}/appointments/${appointmentId}`);
      if (!res.ok) throw new Error("Failed to load appointment dossier");
      const data: AppointmentDetail = await res.json();
      setAppointmentDetail(data);
      if (data.customer_id) {
        const [lRes, pRes] = await Promise.all([
          fetchWithBranch(`${API_BASE_URL}/customers/${data.customer_id}/loyalty?branch_id=${data.branch_id}`),
          fetchWithBranch(`${API_BASE_URL}/customers/${data.customer_id}/packages`),
        ]);
        if (lRes.ok) {
          const lData = await lRes.json();
          setApptLoyalty(lData);
          if (lData?.rules?.min_redeem_points) {
            setRedeemPtsInput(String(lData.rules.min_redeem_points));
          }
        }
        if (pRes.ok) {
          const pData = await pRes.json();
          setApptPackages(
            Array.isArray(pData) ? pData.filter((p: any) => p.status === "active" && p.sessions_remaining > 0) : []
          );
        }
        try {
          const invRes = await fetchWithBranch(`${API_BASE_URL}/branches/${data.branch_id}/products`);
          if (invRes.ok) {
            const invData = await invRes.json();
            setBranchProducts(invData);
            if (invData.length > 0) setConsumeProdId(invData[0].id);
          } else {
            setBranchProducts([]);
          }
        } catch {
          setBranchProducts([]);
        }
      }
    } catch (e: any) {
      showToast(e.message || "Failed to load details", "error", "Error");
      setDetailModalOpen(false);
    } finally {
      setIsDetailLoading(false);
    }
  }, [showToast, fetchWithBranch, API_BASE_URL]);

  // ============================================================================
  // DATE HELPERS
  // ============================================================================

  const shiftDate = (deltaDays: number) => {
    const cur = parseLocalDate(selectedDate);
    cur.setDate(cur.getDate() + deltaDays);
    setSelectedDate(toLocalDateStr(cur));
  };

  const jumpToToday = () => {
    setSelectedDate(toLocalDateStr(new Date()));
  };

  const formattedSelectedDate = useMemo(() => {
    try {
      const [year, month, day] = selectedDate.split("-").map(Number);
      const d = new Date(year, month - 1, day);
      return d.toLocaleDateString("en-US", {
        weekday: "short",
        month: "short",
        day: "numeric",
        year: "numeric",
      });
    } catch {
      return selectedDate;
    }
  }, [selectedDate]);

  // Summary Metrics
  const metrics = useMemo(() => {
    const total = appointments.length;
    const confirmed = appointments.filter((a) => a.status === "confirmed").length;
    const checkedIn = appointments.filter((a) => a.status === "checked_in").length;
    const inService = appointments.filter((a) => a.status === "in_service").length;
    const completed = appointments.filter((a) => a.status === "completed").length;
    const cancelled = appointments.filter((a) => a.status === "cancelled" || a.status === "no_show").length;
    return { total, confirmed, checkedIn, inService, completed, cancelled };
  }, [appointments]);

  // ============================================================================
  // STATUS TRANSITION ACTIONS
  // ============================================================================

  const handleStatusTransition = async (newStatus: AppointmentStatus, reason?: string) => {
    if (!selectedAppointmentId) return;
    try {
      const res = await fetchWithBranch(`${API_BASE_URL}/appointments/${selectedAppointmentId}/status`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status: newStatus, reason: reason || `Updated to ${newStatus}` }),
      });
      if (!res.ok) {
        const errJson = await res.json().catch(() => ({}));
        throw new Error(errJson.detail?.message || errJson.message || `Failed to update status to ${newStatus}`);
      }
      showToast(`Appointment transitioned to ${STATUS_CONFIG[newStatus].label}.`, "success", "Status Updated");
      setDetailModalOpen(false);
      fetchAppointments();
    } catch (e: any) {
      showToast(e.message, "error", "Transition Rejected");
    }
  };

  // ============================================================================
  // COUNTER PAYMENT & ADVANCE PAYMENT LINK ACTIONS
  // ============================================================================

  const handleGenerateAdvanceLink = async () => {
    if (!appointmentDetail) return;
    setIsGeneratingLink(true);
    try {
      const res = await fetchWithBranch(`${API_BASE_URL}/payments/advance-link`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          appointment_id: appointmentDetail.id,
          retry_failed: true,
        }),
      });
      if (!res.ok) {
        const errJson = await res.json().catch(() => ({}));
        throw new Error(errJson.message || errJson.detail?.message || "Failed to generate payment link.");
      }
      const payData = await res.json();
      setGeneratedPayLink(payData.payment_url || null);
      showToast("Advance payment link ready to share with customer.", "success", "Payment Link Generated");
    } catch (e: any) {
      showToast(e.message, "error", "Payment Link Error");
    } finally {
      setIsGeneratingLink(false);
    }
  };

  const handleRecordOfflinePayment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!appointmentDetail) return;
    setIsOfflineSubmitting(true);
    try {
      const res = await fetchWithBranch(`${API_BASE_URL}/payments/record-offline`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          appointment_id: appointmentDetail.id,
          amount: parseFloat(offlineForm.amount),
          method: offlineForm.method,
          notes: offlineForm.notes.trim() || undefined,
        }),
      });
      if (!res.ok) {
        const errJson = await res.json().catch(() => ({}));
        throw new Error(errJson.message || errJson.detail?.message || "Failed to record offline payment.");
      }
      showToast("Payment recorded and appointment balance updated.", "success", "Payment Recorded");
      setOfflineModalOpen(false);
      await loadAppointmentDetail(appointmentDetail.id);
      fetchAppointments();
    } catch (e: any) {
      showToast(e.message, "error", "Payment Error");
    } finally {
      setIsOfflineSubmitting(false);
    }
  };

  const handleRedeemLoyaltyForVisit = async () => {
    if (!appointmentDetail || !redeemPtsInput) return;
    setIsBenefitSubmitting(true);
    try {
      const res = await fetchWithBranch(`${API_BASE_URL}/customers/${appointmentDetail.customer_id}/loyalty/redeem`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          points: Number(redeemPtsInput),
          appointment_id: appointmentDetail.id,
          branch_id: appointmentDetail.branch_id,
          reason: `Redeemed at visit checkout #${appointmentDetail.id.slice(0, 8)}`,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data?.detail?.message || data?.detail || "Loyalty redemption failed.");
      showToast(`Redeemed ${data.points_redeemed} pts (₹${data.discount_amount} deducted from balance).`, "success", "Loyalty Applied");
      await loadAppointmentDetail(appointmentDetail.id);
      fetchAppointments();
    } catch (e: any) {
      showToast(e.message, "error", "Loyalty Error");
    } finally {
      setIsBenefitSubmitting(false);
    }
  };

  const handleConsumePackageForVisit = async (pkgId: string, serviceId?: string) => {
    if (!appointmentDetail) return;
    setIsBenefitSubmitting(true);
    try {
      const res = await fetchWithBranch(
        `${API_BASE_URL}/customers/${appointmentDetail.customer_id}/packages/${pkgId}/consume`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            sessions: 1,
            appointment_id: appointmentDetail.id,
            service_id: serviceId || appointmentDetail.services[0]?.service_id || null,
            branch_id: appointmentDetail.branch_id,
            reason: `Consumed at appointment #${appointmentDetail.id.slice(0, 8)}`,
          }),
        }
      );
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data?.detail?.message || data?.detail || "Failed to consume prepaid package session.");
      showToast(`Consumed 1 session from ${data.plan_name}. Remaining: ${data.sessions_remaining}.`, "success", "Package Session Used");
      await loadAppointmentDetail(appointmentDetail.id);
    } catch (e: any) {
      showToast(e.message, "error", "Package Error");
    } finally {
      setIsBenefitSubmitting(false);
    }
  };

  const handleRecordTreatmentConsumption = async (svcId: string) => {
    if (!appointmentDetail || !consumeProdId || !consumeQty) return;
    setIsBenefitSubmitting(true);
    try {
      const res = await fetchWithBranch(`${API_BASE_URL}/appointment-services/${svcId}/consumption`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          items: [{ product_id: consumeProdId, actual_quantity: Number(consumeQty) }],
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data?.detail?.message || data?.detail || "Failed to record consumption.");
      showToast("Recorded actual approved treatment product consumption.", "success", "Inventory Updated");
      setConsumeSvcId(null);
      await loadAppointmentDetail(appointmentDetail.id);
    } catch (e: any) {
      showToast(e.message, "error", "Consumption Error");
    } finally {
      setIsBenefitSubmitting(false);
    }
  };

  // ============================================================================
  // MANUAL BOOKING SUBMISSION
  // ============================================================================

  const handleCreateBooking = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!currentBranch?.id) return;
    setIsBookingSubmitting(true);
    try {
      let finalCustomerId = bookingForm.customerId;

      // Inline Customer Creation if requested
      if (bookingForm.newCustomer) {
        if (!bookingForm.newCustomerName.trim() || !bookingForm.newCustomerPhone.trim()) {
          throw new Error("Client name and phone number are required.");
        }
        const custRes = await fetchWithBranch(`${API_BASE_URL}/customers`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            full_name: bookingForm.newCustomerName.trim(),
            phone_e164: bookingForm.newCustomerPhone.trim(),
            preferred_branch_id: currentBranch.id,
            is_sensitive: bookingForm.isSensitive,
            source: bookingForm.source === "walk_in" ? "walk_in" : "dashboard",
          }),
        });
        if (!custRes.ok) {
          const err = await custRes.json().catch(() => ({}));
          throw new Error(err.detail?.message || err.message || "Failed to register new client.");
        }
        const newCust = await custRes.json();
        finalCustomerId = newCust.id;
      }

      if (!finalCustomerId) {
        throw new Error("Please select or create a customer.");
      }
      if (!bookingForm.serviceId) {
        throw new Error("Please select a service.");
      }
      if (!bookingForm.staffId) {
        throw new Error("Please select a stylist.");
      }

      // Combine Date + TimeSlot into ISO (local salon timezone)
      const startsAtIso = new Date(`${selectedDate}T${bookingForm.timeSlot}:00`).toISOString();

      const payload = {
        branch_id: currentBranch.id,
        customer_id: finalCustomerId,
        source: bookingForm.source,
        notes: bookingForm.notes.trim() || undefined,
        use_wallet: !bookingForm.newCustomer && bookingForm.useWallet,
        override_notice_restrictions: bookingForm.overrideRestrictions,
        services: [
          {
            service_id: bookingForm.serviceId,
            staff_id: bookingForm.staffId,
            starts_at: startsAtIso,
          },
        ],
      };

      const res = await fetchWithBranch(`${API_BASE_URL}/appointments`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });

      if (!res.ok) {
        const errJson = await res.json().catch(() => ({}));
        if (res.status === 409) {
          throw new Error(
            errJson.detail?.message ||
              errJson.message ||
              "Slot unavailable: The stylist already has an overlapping appointment or hold during this window."
          );
        }
        throw new Error(errJson.detail?.message || errJson.message || "Failed to book appointment.");
      }

      showToast("Booking confirmed and stylist schedule reserved.", "success", "Appointment Created");
      setBookingModalOpen(false);
      fetchAppointments();
      fetchStaffAndServices();
    } catch (e: any) {
      showToast(e.message, "error", "Booking Failed");
    } finally {
      setIsBookingSubmitting(false);
    }
  };

  // ============================================================================
  // RESCHEDULE SUBMISSION
  // ============================================================================

  const handleReschedule = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedAppointmentId) return;
    setIsRescheduleSubmitting(true);
    try {
      const startsAtIso = new Date(`${rescheduleForm.newDate}T${rescheduleForm.newTime}:00`).toISOString();
      const payload: any = {
        new_starts_at: startsAtIso,
        reason: rescheduleForm.reason.trim() || "Rescheduled via staff dashboard",
      };
      if (rescheduleForm.newStaffId) {
        payload.new_staff_id = rescheduleForm.newStaffId;
      }

      const res = await fetchWithBranch(`${API_BASE_URL}/appointments/${selectedAppointmentId}/reschedule`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });

      if (!res.ok) {
        const errJson = await res.json().catch(() => ({}));
        throw new Error(errJson.detail?.message || errJson.message || "Failed to reschedule appointment.");
      }

      showToast("Appointment successfully shifted to the new slot.", "success", "Rescheduled");
      setRescheduleModalOpen(false);
      setDetailModalOpen(false);
      fetchAppointments();
    } catch (e: any) {
      showToast(e.message, "error", "Reschedule Conflict");
    } finally {
      setIsRescheduleSubmitting(false);
    }
  };

  // ============================================================================
  // CANCEL SUBMISSION
  // ============================================================================

  const handleCancelAppointment = async () => {
    if (!selectedAppointmentId) return;
    if (cancelReason.trim().length < 3) {
      showToast("Please provide a clear cancellation reason (min 3 chars).", "warning", "Reason Required");
      return;
    }
    setIsCancelSubmitting(true);
    try {
      const res = await fetchWithBranch(`${API_BASE_URL}/cancellations/execute`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          appointment_id: selectedAppointmentId,
          initiated_by: cancelInitiatedBy,
          preferred_resolution: cancelResolution,
          force_majeure_override: cancelForceMajeure,
          reason: cancelReason.trim(),
        }),
      });
      if (!res.ok) {
        const errJson = await res.json().catch(() => ({}));
        throw new Error(errJson.detail?.message || errJson.message || "Failed to execute policy cancellation.");
      }
      const rec = await res.json();
      showToast(
        `Outcome: ${rec.outcome} (Credited ₹${rec.credited_amount}, Refunded ₹${rec.refunded_amount}, Forfeited ₹${rec.forfeited_amount}).`,
        "success",
        "Appointment Cancelled"
      );
      setCancelModalOpen(false);
      setDetailModalOpen(false);
      fetchAppointments();
    } catch (e: any) {
      showToast(e.message, "error", "Cancellation Failed");
    } finally {
      setIsCancelSubmitting(false);
    }
  };

  // ============================================================================
  // RENDER HELPERS
  // ============================================================================

  const timeSlots = useMemo(() => {
    const slots = [];
    for (let h = 8; h <= 21; h++) {
      const hStr = h < 10 ? `0${h}` : `${h}`;
      slots.push(`${hStr}:00`);
      slots.push(`${hStr}:30`);
    }
    return slots;
  }, []);

  return (
    <div className="space-y-6">
      {/* 1. Header & Primary Navigation */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <div className="flex items-center gap-3">
            <h1 className="text-2xl font-bold tracking-tight text-zinc-900 dark:text-zinc-100">
              Appointments & Calendar
            </h1>
            <Badge variant="default" className="text-xs bg-brand-500/10 text-brand-700 dark:text-brand-300 border-brand-500/30">
              <Building2 className="w-3 h-3 mr-1" />
              {currentBranch?.name || "All Branches"}
            </Badge>
          </div>
          <p className="text-sm text-zinc-500 dark:text-zinc-400 mt-1">
            Real-time multi-stylist calendar, transactional slot protection, and visit lifecycle operations.
          </p>
        </div>

        {/* View Switcher & New Appointment CTA */}
        <div className="flex items-center gap-3">
          <div className="flex items-center rounded-lg bg-zinc-100 dark:bg-zinc-800 p-1 border border-zinc-200 dark:border-zinc-700">
            <button
              onClick={() => setViewMode("day")}
              className={`px-3 py-1.5 text-xs font-medium rounded-md transition-colors ${
                viewMode === "day"
                  ? "bg-white dark:bg-zinc-900 text-zinc-900 dark:text-zinc-100 shadow-sm"
                  : "text-zinc-600 dark:text-zinc-400 hover:text-zinc-900"
              }`}
            >
              <Clock className="w-3.5 h-3.5 inline-block mr-1.5" />
              Day Timeline
            </button>
            <button
              onClick={() => setViewMode("week")}
              className={`px-3 py-1.5 text-xs font-medium rounded-md transition-colors ${
                viewMode === "week"
                  ? "bg-white dark:bg-zinc-900 text-zinc-900 dark:text-zinc-100 shadow-sm"
                  : "text-zinc-600 dark:text-zinc-400 hover:text-zinc-900"
              }`}
            >
              <CalendarDays className="w-3.5 h-3.5 inline-block mr-1.5" />
              7-Day View
            </button>
            <button
              onClick={() => setViewMode("list")}
              className={`px-3 py-1.5 text-xs font-medium rounded-md transition-colors ${
                viewMode === "list"
                  ? "bg-white dark:bg-zinc-900 text-zinc-900 dark:text-zinc-100 shadow-sm"
                  : "text-zinc-600 dark:text-zinc-400 hover:text-zinc-900"
              }`}
            >
              <ListFilter className="w-3.5 h-3.5 inline-block mr-1.5" />
              Register List
            </button>
          </div>

          {canWrite && (
            <Button
              onClick={() => {
                setBookingForm({
                  customerId: "",
                  newCustomer: false,
                  newCustomerName: "",
                  newCustomerPhone: "",
                  serviceId: catalogServices[0]?.service_id || "",
                  staffId: staffList[0]?.id || "",
                  timeSlot: "11:00",
                  source: "dashboard",
                  notes: "",
                  isSensitive: false,
                  overrideRestrictions: false,
                  useWallet: false,
                });
                setBookingModalOpen(true);
              }}
              className="bg-brand-600 hover:bg-brand-700 text-white shadow-sm gap-2"
            >
              <Plus className="w-4 h-4" />
              Book Appointment
            </Button>
          )}
        </div>
      </div>

      {/* 2. Stat Ribbons */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
        <StatCard title="Total Scheduled" value={metrics.total} icon={<CalendarIcon className="w-4 h-4 text-brand-600" />} />
        <StatCard title="Confirmed" value={metrics.confirmed} icon={<CheckCircle2 className="w-4 h-4 text-blue-600" />} />
        <StatCard title="Checked In" value={metrics.checkedIn} icon={<User className="w-4 h-4 text-purple-600" />} />
        <StatCard title="In Service" value={metrics.inService} icon={<Scissors className="w-4 h-4 text-emerald-600" />} />
        <StatCard title="Completed" value={metrics.completed} icon={<CheckCheck className="w-4 h-4 text-zinc-600" />} />
        <StatCard title="Cancelled / No-Show" value={metrics.cancelled} icon={<Ban className="w-4 h-4 text-rose-600" />} />
      </div>

      {/* 3. Operational Toolbar (Date Controls & Filters) */}
      <Card className="p-4 bg-white dark:bg-zinc-900 border-zinc-200 dark:border-zinc-800">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
          {/* Date Picker & Jumpers */}
          <div className="flex items-center gap-2">
            <Button variant="outline" size="sm" onClick={() => shiftDate(viewMode === "week" ? -7 : -1)}>
              <ChevronLeft className="w-4 h-4" />
            </Button>
            <Button variant="outline" size="sm" onClick={jumpToToday}>
              Today
            </Button>
            <Button variant="outline" size="sm" onClick={() => shiftDate(viewMode === "week" ? 7 : 1)}>
              <ChevronRight className="w-4 h-4" />
            </Button>
            <div className="flex items-center gap-2 px-3 py-1.5 rounded-md border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-800/60">
              <CalendarIcon className="w-4 h-4 text-zinc-500" />
              <input
                type="date"
                value={selectedDate}
                onChange={(e) => setSelectedDate(e.target.value)}
                className="bg-transparent text-sm font-medium text-zinc-800 dark:text-zinc-200 focus:outline-none"
              />
            </div>
            <span className="text-sm font-semibold text-zinc-700 dark:text-zinc-300 ml-1">
              {formattedSelectedDate}
            </span>
          </div>

          {/* Stylist & Status Filters + Search */}
          <div className="flex flex-wrap items-center gap-2">
            {/* Staff Filter */}
            <select
              value={staffFilter}
              onChange={(e) => setStaffFilter(e.target.value)}
              className="text-xs rounded-md border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-800 px-2.5 py-1.5 text-zinc-700 dark:text-zinc-300 focus:outline-none focus:ring-1 focus:ring-brand-500"
            >
              <option value="all">All Stylists ({staffList.length})</option>
              {staffList.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.display_name} {s.designation ? `(${s.designation})` : ""}
                </option>
              ))}
            </select>

            {/* Status Filter */}
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="text-xs rounded-md border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-800 px-2.5 py-1.5 text-zinc-700 dark:text-zinc-300 focus:outline-none focus:ring-1 focus:ring-brand-500"
            >
              <option value="all">All Statuses</option>
              <option value="confirmed">Confirmed</option>
              <option value="checked_in">Checked In</option>
              <option value="in_service">In Service</option>
              <option value="completed">Completed</option>
              <option value="pending_payment">Pending Deposit</option>
              <option value="no_show">No Show</option>
              <option value="cancelled">Cancelled</option>
            </select>

            {/* Keyword Search */}
            <div className="relative">
              <Search className="w-3.5 h-3.5 absolute left-2.5 top-2.5 text-zinc-400" />
              <input
                type="text"
                placeholder="Search client, phone, note..."
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                className="text-xs pl-8 pr-3 py-1.5 rounded-md border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-800 text-zinc-800 dark:text-zinc-200 placeholder:text-zinc-400 focus:outline-none focus:ring-1 focus:ring-brand-500 w-48 sm:w-56"
              />
            </div>
          </div>
        </div>
      </Card>

      {/* 4. Main View Display */}
      {isLoading ? (
        <div className="space-y-4">
          <Skeleton className="h-12 w-full" />
          <Skeleton className="h-96 w-full" />
        </div>
      ) : error ? (
        <Card className="p-8 text-center bg-red-50 dark:bg-red-950/20 border-red-200 dark:border-red-900">
          <AlertCircle className="w-8 h-8 text-red-600 mx-auto mb-2" />
          <h3 className="font-semibold text-red-900 dark:text-red-200">Unable to load appointments</h3>
          <p className="text-sm text-red-700 dark:text-red-300 mt-1">{error}</p>
          <Button variant="outline" size="sm" onClick={fetchAppointments} className="mt-4">
            Retry Loading
          </Button>
        </Card>
      ) : (
        <>
          {/* VIEW 1: DAY TIMELINE (RESOURCE GRID) */}
          {viewMode === "day" && (
            <Card className="bg-white dark:bg-zinc-900 border-zinc-200 dark:border-zinc-800 overflow-hidden">
              <div className="p-4 border-b border-zinc-200 dark:border-zinc-800 flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Scissors className="w-4 h-4 text-brand-600" />
                  <span className="text-sm font-semibold text-zinc-900 dark:text-zinc-100">
                    Stylist Timeline Grid &bull; {formattedSelectedDate}
                  </span>
                </div>
                <div className="flex items-center gap-3 text-xs text-zinc-500">
                  <span>
                    {appointments.length} appointment{appointments.length === 1 ? "" : "s"} scheduled
                  </span>
                  {appointments.length === 0 && (
                    <button
                      type="button"
                      onClick={() => setViewMode("week")}
                      className="font-semibold text-brand-600 hover:underline"
                    >
                      View 7-Day Calendar &amp; All Bookings &rarr;
                    </button>
                  )}
                </div>
              </div>

              {staffList.length === 0 ? (
                <div className="p-8">
                  <EmptyState
                    icon={<Users className="w-8 h-8 text-zinc-400" />}
                    title="No bookable stylists found"
                    description="Assign stylists to this branch in Staff management to display the resource grid."
                  />
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <div className="min-w-[760px]">
                    {/* Column Headers (Stylists) */}
                    <div className="grid grid-cols-[100px_repeat(auto-fit,minmax(180px,1fr))] border-b border-zinc-200 dark:border-zinc-800 bg-zinc-50/70 dark:bg-zinc-800/50 sticky top-0 z-10">
                      <div className="p-3 text-xs font-semibold text-zinc-500 border-r border-zinc-200 dark:border-zinc-800 flex items-center justify-center">
                        TIME
                      </div>
                      {staffList.map((st) => (
                        <div
                          key={st.id}
                          className="p-3 border-r border-zinc-200 dark:border-zinc-800 text-center last:border-r-0"
                        >
                          <div className="font-semibold text-sm text-zinc-900 dark:text-zinc-100">
                            {st.display_name}
                          </div>
                          <div className="text-[11px] text-zinc-500 truncate">
                            {st.designation || "Stylist"}
                          </div>
                        </div>
                      ))}
                    </div>

                    {/* Timeline Rows */}
                    <div className="divide-y divide-zinc-100 dark:divide-zinc-800/60">
                      {timeSlots.map((time) => (
                        <div
                          key={time}
                          className="grid grid-cols-[100px_repeat(auto-fit,minmax(180px,1fr))] min-h-[52px] group"
                        >
                          {/* Time label */}
                          <div className="p-2 text-xs font-medium text-zinc-400 text-right pr-4 border-r border-zinc-200 dark:border-zinc-800 flex items-center justify-end select-none">
                            {time}
                          </div>

                          {/* Column Slots for each stylist */}
                          {staffList.map((st) => {
                            // Match appointment in local timezone bucketed to 30-min grid row
                            const matchingAppts = appointments.filter((a) => {
                              const aDate = new Date(a.start_at);
                              const h = aDate.getHours();
                              const m = Math.floor(aDate.getMinutes() / 30) * 30;
                              const slotStr = `${h < 10 ? `0${h}` : h}:${m < 10 ? `0${m}` : m}`;
                              const staffMatches = a.services?.some((s) => s.staff_id === st.id) || a.primary_staff_id === st.id;
                              return staffMatches && slotStr === time;
                            });

                            return (
                              <div
                                key={st.id}
                                className="p-1 border-r border-zinc-100 dark:border-zinc-800/60 relative hover:bg-zinc-50/40 dark:hover:bg-zinc-800/30 transition-colors last:border-r-0"
                              >
                                {matchingAppts.map((appt) => {
                                  const cfg = STATUS_CONFIG[appt.status] || STATUS_CONFIG.confirmed;
                                  const exactTime = new Date(appt.start_at).toLocaleTimeString([], {
                                    hour: "2-digit",
                                    minute: "2-digit",
                                  });
                                  return (
                                    <div
                                      key={appt.id}
                                      onClick={() => loadAppointmentDetail(appt.id)}
                                      className={`p-2 rounded-md border text-xs cursor-pointer shadow-sm transition-all hover:scale-[1.01] hover:shadow-md ${cfg.bg} ${cfg.border}`}
                                    >
                                      <div className="flex items-center justify-between gap-1 mb-1">
                                        <span className={`font-semibold truncate ${cfg.text}`}>
                                          {appt.customer_name || "Guest Client"}
                                        </span>
                                        <Badge variant={cfg.badgeVariant} className="text-[9px] px-1.5 py-0 uppercase">
                                          {cfg.label}
                                        </Badge>
                                      </div>
                                      <div className="text-[11px] text-zinc-600 dark:text-zinc-300 font-medium truncate flex items-center gap-1">
                                        <Scissors className="w-3 h-3 text-zinc-400 inline" />
                                        {exactTime} &bull; {appt.primary_service_name || "Salon Service"}
                                      </div>
                                      <div className="text-[10px] text-zinc-500 mt-1 flex items-center justify-between">
                                        <span>₹{appt.grand_total}</span>
                                        <span>{appt.customer_phone}</span>
                                      </div>
                                    </div>
                                  );
                                })}
                              </div>
                            );
                          })}
                        </div>
                      ))}
                    </div>
                  </div>
                </div>
              )}
            </Card>
          )}

          {/* VIEW 2: 7-DAY CALENDAR OVERVIEW */}
          {viewMode === "week" && (() => {
            const base = parseLocalDate(selectedDate);
            const day = base.getDay();
            const diffToMon = base.getDate() - day + (day === 0 ? -6 : 1);
            const weekDays = Array.from({ length: 7 }).map((_, idx) => {
              const dayDate = new Date(base.getFullYear(), base.getMonth(), diffToMon + idx);
              return { dayDate, isoDate: toLocalDateStr(dayDate) };
            });
            const weekIsoSet = new Set(weekDays.map((d) => d.isoDate));

            // Group any bookings outside the selected 7-day window so all appointments remain visible
            const outsideGrouped = new Map<string, { dayDate: Date; items: AppointmentItem[] }>();
            appointments.forEach((a) => {
              const dObj = new Date(a.start_at);
              const iso = toLocalDateStr(dObj);
              if (!weekIsoSet.has(iso)) {
                const existing = outsideGrouped.get(iso);
                if (existing) {
                  existing.items.push(a);
                } else {
                  outsideGrouped.set(iso, { dayDate: parseLocalDate(iso), items: [a] });
                }
              }
            });
            const outsideEntries = Array.from(outsideGrouped.entries()).sort((a, b) =>
              a[0].localeCompare(b[0])
            );

            const renderCalendarApptCard = (a: AppointmentItem) => {
              const cfg = STATUS_CONFIG[a.status] || STATUS_CONFIG.confirmed;
              const aTime = new Date(a.start_at).toLocaleTimeString([], {
                hour: "2-digit",
                minute: "2-digit",
              });
              return (
                <div
                  key={a.id}
                  onClick={() => loadAppointmentDetail(a.id)}
                  className={`p-2 rounded border text-xs cursor-pointer hover:opacity-90 transition-opacity ${cfg.bg} ${cfg.border}`}
                >
                  <div className="flex items-center justify-between text-[11px] font-semibold text-zinc-800 dark:text-zinc-200">
                    <span>{aTime}</span>
                    <span className={cfg.text}>{cfg.label}</span>
                  </div>
                  <div className="font-medium text-zinc-900 dark:text-zinc-100 truncate mt-0.5">
                    {a.customer_name || "Guest Client"}
                  </div>
                  <div className="text-[10px] text-zinc-500 truncate mt-0.5">
                    {a.primary_service_name || "Salon Service"} &bull; {a.primary_staff_name || "Stylist"}
                  </div>
                </div>
              );
            };

            return (
              <div className="space-y-6">
                <div className="grid grid-cols-1 md:grid-cols-7 gap-3">
                  {weekDays.map(({ dayDate, isoDate }) => {
                    const dayAppts = appointments.filter(
                      (a) => toLocalDateStr(new Date(a.start_at)) === isoDate
                    );
                    const isCurrent = isoDate === selectedDate;

                    return (
                      <Card
                        key={isoDate}
                        className={`border transition-all ${
                          isCurrent
                            ? "border-brand-500 bg-brand-500/5 shadow-sm"
                            : "border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900"
                        }`}
                      >
                        <div
                          onClick={() => {
                            setSelectedDate(isoDate);
                            setViewMode("day");
                          }}
                          className="p-3 border-b border-zinc-100 dark:border-zinc-800 cursor-pointer hover:bg-zinc-50 dark:hover:bg-zinc-800/40"
                        >
                          <div className="text-xs font-semibold text-zinc-500 uppercase">
                            {dayDate.toLocaleDateString("en-US", { weekday: "short" })}
                          </div>
                          <div className="text-base font-bold text-zinc-900 dark:text-zinc-100">
                            {dayDate.getDate()}{" "}
                            <span className="text-xs font-normal text-zinc-500">
                              {dayDate.toLocaleDateString("en-US", { month: "short" })}
                            </span>
                          </div>
                          <div className="text-[11px] text-zinc-500 mt-0.5">
                            {dayAppts.length} appointment{dayAppts.length === 1 ? "" : "s"}
                          </div>
                        </div>

                        <div className="p-2 space-y-2 max-h-[460px] overflow-y-auto">
                          {dayAppts.length === 0 ? (
                            <div className="py-6 text-center text-xs text-zinc-400">No bookings</div>
                          ) : (
                            dayAppts.map(renderCalendarApptCard)
                          )}
                        </div>
                      </Card>
                    );
                  })}
                </div>

                {outsideEntries.length > 0 && (
                  <div className="space-y-3">
                    <div className="flex items-center justify-between">
                      <h3 className="text-sm font-semibold text-zinc-800 dark:text-zinc-200 flex items-center gap-2">
                        <CalendarDays className="w-4 h-4 text-brand-600" />
                        Other Scheduled Dates ({outsideEntries.reduce((acc, [, g]) => acc + g.items.length, 0)} bookings)
                      </h3>
                      <span className="text-xs text-zinc-500">Click any date header to open its Day Timeline</span>
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
                      {outsideEntries.map(([isoDate, group]) => (
                        <Card
                          key={isoDate}
                          className="border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900"
                        >
                          <div
                            onClick={() => {
                              setSelectedDate(isoDate);
                              setViewMode("day");
                            }}
                            className="p-3 border-b border-zinc-100 dark:border-zinc-800 cursor-pointer hover:bg-zinc-50 dark:hover:bg-zinc-800/40"
                          >
                            <div className="text-xs font-semibold text-zinc-500 uppercase">
                              {group.dayDate.toLocaleDateString("en-US", { weekday: "short" })}
                            </div>
                            <div className="text-base font-bold text-zinc-900 dark:text-zinc-100">
                              {group.dayDate.getDate()}{" "}
                              <span className="text-xs font-normal text-zinc-500">
                                {group.dayDate.toLocaleDateString("en-US", { month: "short", year: "numeric" })}
                              </span>
                            </div>
                            <div className="text-[11px] text-zinc-500 mt-0.5">
                              {group.items.length} appointment{group.items.length === 1 ? "" : "s"}
                            </div>
                          </div>
                          <div className="p-2 space-y-2 max-h-[320px] overflow-y-auto">
                            {group.items.map(renderCalendarApptCard)}
                          </div>
                        </Card>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            );
          })()}

          {/* VIEW 3: REGISTER LIST (TABLE) */}
          {viewMode === "list" && (
            <Card className="bg-white dark:bg-zinc-900 border-zinc-200 dark:border-zinc-800 overflow-hidden">
              {appointments.length === 0 ? (
                <div className="p-12">
                  <EmptyState
                    icon={<CalendarIcon className="w-10 h-10 text-zinc-400" />}
                    title="No appointments found"
                    description="No bookings match the selected date, staff filter, or search query."
                  />
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-sm">
                    <thead className="bg-zinc-50 dark:bg-zinc-800/60 text-xs font-semibold text-zinc-500 uppercase border-b border-zinc-200 dark:border-zinc-800">
                      <tr>
                        <th className="px-4 py-3">Client</th>
                        <th className="px-4 py-3">Service & Stylist</th>
                        <th className="px-4 py-3">Time & Date</th>
                        <th className="px-4 py-3">Financials</th>
                        <th className="px-4 py-3">Status</th>
                        <th className="px-4 py-3 text-right">Actions</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-zinc-200 dark:divide-zinc-800">
                      {appointments.map((appt) => {
                        const cfg = STATUS_CONFIG[appt.status] || STATUS_CONFIG.confirmed;
                        const sDate = new Date(appt.start_at);
                        return (
                          <tr
                            key={appt.id}
                            className="hover:bg-zinc-50/50 dark:hover:bg-zinc-800/30 transition-colors"
                          >
                            <td className="px-4 py-3">
                              <div className="font-semibold text-zinc-900 dark:text-zinc-100">
                                {appt.customer_name || "Guest Client"}
                              </div>
                              <div className="text-xs text-zinc-500 flex items-center gap-1 mt-0.5">
                                <Phone className="w-3 h-3" />
                                {appt.customer_phone || "—"}
                              </div>
                            </td>
                            <td className="px-4 py-3">
                              <div className="text-zinc-900 dark:text-zinc-100 font-medium">
                                {appt.primary_service_name || "Salon Service"}
                              </div>
                              <div className="text-xs text-zinc-500 flex items-center gap-1 mt-0.5">
                                <User className="w-3 h-3 text-brand-600" />
                                {appt.primary_staff_name || "Assigned Stylist"}
                              </div>
                            </td>
                            <td className="px-4 py-3">
                              <div className="font-medium text-zinc-900 dark:text-zinc-100">
                                {sDate.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
                              </div>
                              <div className="text-xs text-zinc-500">
                                {sDate.toLocaleDateString("en-US", { month: "short", day: "numeric" })}
                              </div>
                            </td>
                            <td className="px-4 py-3">
                              <div className="font-semibold text-zinc-900 dark:text-zinc-100">
                                ₹{appt.grand_total}
                              </div>
                              {Number(appt.advance_required) > 0 && (
                                <div className="text-xs text-amber-600 dark:text-amber-400">
                                  Adv: ₹{appt.advance_required}
                                </div>
                              )}
                            </td>
                            <td className="px-4 py-3">
                              <Badge variant={cfg.badgeVariant} className="text-xs font-medium">
                                {cfg.label}
                              </Badge>
                            </td>
                            <td className="px-4 py-3 text-right">
                              <Button
                                variant="outline"
                                size="sm"
                                onClick={() => loadAppointmentDetail(appt.id)}
                                className="text-xs"
                              >
                                View Details
                              </Button>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
          )}
        </>
      )}

      {/* ==================================================================== */}
      {/* 5. APPOINTMENT DETAIL & OPERATIONAL WORKFLOW MODAL */}
      {/* ==================================================================== */}
      <Dialog
        isOpen={detailModalOpen}
        onClose={() => {
          setDetailModalOpen(false);
          setAppointmentDetail(null);
        }}
        title="Visit Dossier & Workflow"
        description="Review booking details, customer sensitivities, financial breakdown, and execute status operations."
        className="max-w-2xl"
      >
        {isDetailLoading || !appointmentDetail ? (
          <div className="p-6 space-y-4">
            <Skeleton className="h-6 w-48" />
            <Skeleton className="h-24 w-full" />
            <Skeleton className="h-32 w-full" />
          </div>
        ) : (
          <div className="space-y-6">
            {/* Status Header Banner */}
            <div
              className={`p-4 rounded-lg border flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 ${
                STATUS_CONFIG[appointmentDetail.status].bg
              } ${STATUS_CONFIG[appointmentDetail.status].border}`}
            >
              <div>
                <div className="flex items-center gap-2">
                  <Badge variant={STATUS_CONFIG[appointmentDetail.status].badgeVariant} className="text-xs uppercase">
                    {STATUS_CONFIG[appointmentDetail.status].label}
                  </Badge>
                  <span className="text-xs font-mono text-zinc-500">
                    ID: {appointmentDetail.id.slice(0, 8)}...
                  </span>
                </div>
                <div className="text-sm font-semibold text-zinc-900 dark:text-zinc-100 mt-1">
                  Scheduled for{" "}
                  {new Date(appointmentDetail.start_at).toLocaleTimeString([], {
                    hour: "2-digit",
                    minute: "2-digit",
                  })}{" "}
                  &bull;{" "}
                  {new Date(appointmentDetail.start_at).toLocaleDateString("en-US", {
                    weekday: "long",
                    month: "short",
                    day: "numeric",
                  })}
                </div>
              </div>

              {/* Status Action Workflow Buttons */}
              {canStatus && (
                <div className="flex flex-wrap items-center gap-2">
                  {appointmentDetail.status === "confirmed" && (
                    <>
                      <Button
                        size="sm"
                        onClick={() => handleStatusTransition("checked_in", "Client arrived at salon counter")}
                        className="bg-purple-600 hover:bg-purple-700 text-white text-xs gap-1.5"
                      >
                        <User className="w-3.5 h-3.5" />
                        Check In
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => handleStatusTransition("no_show", "Client failed to show up")}
                        className="text-rose-600 border-rose-300 hover:bg-rose-50 text-xs gap-1"
                      >
                        <Ban className="w-3.5 h-3.5" />
                        No Show
                      </Button>
                    </>
                  )}

                  {appointmentDetail.status === "checked_in" && (
                    <Button
                      size="sm"
                      onClick={() => handleStatusTransition("in_service", "Stylist began treatment")}
                      className="bg-emerald-600 hover:bg-emerald-700 text-white text-xs gap-1.5 animate-pulse"
                    >
                      <Play className="w-3.5 h-3.5" />
                      Start Service
                    </Button>
                  )}

                  {appointmentDetail.status === "in_service" && (
                    <Button
                      size="sm"
                      onClick={() => handleStatusTransition("completed", "Treatment completed")}
                      className="bg-zinc-800 hover:bg-zinc-900 text-white text-xs gap-1.5"
                    >
                      <CheckCheck className="w-3.5 h-3.5" />
                      Complete Service
                    </Button>
                  )}

                  {appointmentDetail.status === "pending_payment" && (
                    <Button
                      size="sm"
                      onClick={() => handleStatusTransition("confirmed", "Advance payment received or waived")}
                      className="bg-blue-600 hover:bg-blue-700 text-white text-xs gap-1.5"
                    >
                      <CheckCircle2 className="w-3.5 h-3.5" />
                      Confirm Booking
                    </Button>
                  )}
                </div>
              )}
            </div>

            {/* Client Info & Allergies Alert */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div className="p-3.5 rounded-lg border border-zinc-200 dark:border-zinc-800 bg-zinc-50/50 dark:bg-zinc-800/40">
                <span className="text-xs font-semibold text-zinc-500 uppercase">Client Information</span>
                <div className="text-base font-bold text-zinc-900 dark:text-zinc-100 mt-1">
                  {appointmentDetail.customer_name || "Guest Client"}
                </div>
                <div className="text-xs text-zinc-600 dark:text-zinc-300 flex items-center gap-2 mt-1">
                  <Phone className="w-3.5 h-3.5 text-zinc-400" />
                  <span>{appointmentDetail.customer_phone || "No phone registered"}</span>
                  {appointmentDetail.customer_phone && (
                    <a
                      href={`https://wa.me/${appointmentDetail.customer_phone.replace("+", "")}`}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="text-emerald-600 hover:underline flex items-center gap-0.5 font-medium"
                    >
                      WhatsApp <ExternalLink className="w-3 h-3" />
                    </a>
                  )}
                </div>
                <div className="text-xs text-zinc-500 mt-1">
                  Source: <span className="font-medium uppercase">{appointmentDetail.source}</span>
                </div>
              </div>

              <div className="p-3.5 rounded-lg border border-zinc-200 dark:border-zinc-800 bg-zinc-50/50 dark:bg-zinc-800/40">
                <span className="text-xs font-semibold text-zinc-500 uppercase">Financial Summary</span>
                <div className="grid grid-cols-2 gap-2 mt-1 text-xs">
                  <div>
                    <span className="text-zinc-500">Grand Total:</span>
                    <div className="text-sm font-bold text-zinc-900 dark:text-zinc-100">
                      ₹{appointmentDetail.grand_total}
                    </div>
                  </div>
                  <div>
                    <span className="text-zinc-500">Advance Paid:</span>
                    <div className="text-sm font-bold text-emerald-600">
                      ₹{appointmentDetail.advance_paid}
                    </div>
                  </div>
                  <div>
                    <span className="text-zinc-500">Balance Due:</span>
                    <div className="text-sm font-bold text-zinc-900 dark:text-zinc-100">
                      ₹{appointmentDetail.balance_due}
                    </div>
                  </div>
                  <div>
                    <span className="text-zinc-500">Required Adv:</span>
                    <div className="text-sm font-semibold text-amber-600">
                      ₹{appointmentDetail.advance_required}
                    </div>
                  </div>
                </div>
              </div>
            </div>

            {/* Applied Pricing Rules Snapshot */}
            {appointmentDetail.pricing_snapshot &&
              appointmentDetail.pricing_snapshot.applied_rules &&
              appointmentDetail.pricing_snapshot.applied_rules.length > 0 && (
                <div className="p-3 rounded-lg bg-zinc-50 dark:bg-zinc-800/40 border border-zinc-200 dark:border-zinc-800 text-xs space-y-1.5">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-zinc-900 dark:text-zinc-100 flex items-center gap-1.5">
                      <Sparkles className="w-3.5 h-3.5 text-primary" />
                      Applied Pricing Rules Snapshot (v{appointmentDetail.pricing_snapshot.snapshot_version || 1})
                    </span>
                    <span className="text-[10px] text-zinc-400">Locked at booking</span>
                  </div>
                  <div className="divide-y divide-zinc-200 dark:divide-zinc-700/60 pt-1">
                    {appointmentDetail.pricing_snapshot.applied_rules.map((rule: any, idx: number) => {
                      const isDiscount =
                        ["off_peak_discount", "promotional", "membership"].includes(rule.rule_type) ||
                        parseFloat(rule.calculated_amount) < 0;
                      return (
                        <div key={idx} className="py-1 flex items-center justify-between">
                          <span className="text-zinc-600 dark:text-zinc-400">
                            {rule.rule_name} ({rule.rule_type}):
                          </span>
                          <span
                            className={`font-mono font-semibold ${
                              isDiscount ? "text-emerald-600 dark:text-emerald-400" : "text-amber-600 dark:text-amber-400"
                            }`}
                          >
                            {isDiscount
                              ? `-₹${String(rule.calculated_amount).replace("-", "")}`
                              : `+₹${rule.calculated_amount}`}
                          </span>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}

            {/* Service Lines Breakdown */}
            <div>
              <h4 className="text-xs font-semibold text-zinc-500 uppercase mb-2">Booked Service Lines</h4>
              <div className="border border-zinc-200 dark:border-zinc-800 rounded-lg overflow-hidden divide-y divide-zinc-200 dark:divide-zinc-800">
                {appointmentDetail.services.map((svc) => (
                  <div key={svc.id} className="p-3 flex items-center justify-between text-xs">
                    <div>
                      <div className="font-semibold text-zinc-900 dark:text-zinc-100 text-sm">
                        {svc.service_name}
                      </div>
                      <div className="text-zinc-500 flex items-center gap-2 mt-0.5">
                        <span>Stylist: <strong>{svc.staff_name}</strong></span>
                        <span>&bull;</span>
                        <span>Duration: {svc.duration_min} min</span>
                        {svc.buffer_after_min > 0 && (
                          <span className="text-zinc-400">+{svc.buffer_after_min}m buffer</span>
                        )}
                      </div>
                    </div>
                    <div className="text-right">
                      <div className="font-bold text-zinc-900 dark:text-zinc-100 text-sm">₹{svc.price}</div>
                      <Badge variant="muted" className="text-[10px] uppercase">
                        {svc.status}
                      </Badge>
                      {["in_service", "completed"].includes(appointmentDetail.status) && branchProducts.length > 0 && (
                        <button
                          type="button"
                          onClick={() => setConsumeSvcId(consumeSvcId === svc.id ? null : svc.id)}
                          className="block ml-auto mt-1 text-[10px] text-primary font-semibold hover:underline"
                        >
                          {consumeSvcId === svc.id ? "Cancel Usage" : "+ Product Usage"}
                        </button>
                      )}
                    </div>
                  </div>
                ))}
                {consumeSvcId && branchProducts.length > 0 && (
                  <div className="p-3 bg-muted/30 flex flex-wrap items-center gap-2 text-xs">
                    <select
                      value={consumeProdId}
                      onChange={(e) => setConsumeProdId(e.target.value)}
                      className="flex-1 min-w-[160px] px-2 py-1 rounded border border-border bg-background"
                    >
                      {branchProducts.map((bp: any) => (
                        <option key={bp.id} value={bp.id}>
                          {bp.name} ({bp.unit})
                        </option>
                      ))}
                    </select>
                    <input
                      type="number"
                      step="0.001"
                      min="0.001"
                      value={consumeQty}
                      onChange={(e) => setConsumeQty(e.target.value)}
                      className="w-20 px-2 py-1 rounded border border-border bg-background"
                    />
                    <Button
                      type="button"
                      size="sm"
                      disabled={isBenefitSubmitting}
                      onClick={() => handleRecordTreatmentConsumption(consumeSvcId)}
                      className="h-7 text-[11px]"
                    >
                      Save Usage
                    </Button>
                  </div>
                )}
              </div>
            </div>

            {/* Step 24: Customer Loyalty & Prepaid Package Benefits */}
            {!["cancelled", "no_show", "expired"].includes(appointmentDetail.status) &&
              (apptLoyalty || apptPackages.length > 0) && (
                <div className="p-3.5 rounded-xl border border-border bg-muted/20 space-y-3 text-xs">
                  {apptLoyalty && (
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <span className="font-semibold text-foreground block">
                          Loyalty Points: {apptLoyalty.points_balance} pts (₹{apptLoyalty.estimated_monetary_value})
                        </span>
                        <span className="text-[11px] text-muted-foreground">
                          Min {apptLoyalty.rules?.min_redeem_points ?? 50} pts • Max {apptLoyalty.rules?.max_redeem_percent_of_bill ?? 25}% of bill
                        </span>
                      </div>
                      {canWrite &&
                        apptLoyalty.points_balance > 0 &&
                        parseFloat(appointmentDetail.balance_due) > 0 && (
                          <div className="flex items-center gap-1.5">
                            <input
                              type="number"
                              min="1"
                              value={redeemPtsInput}
                              onChange={(e) => setRedeemPtsInput(e.target.value)}
                              className="w-20 px-2 py-1 rounded border border-border bg-background text-xs"
                              placeholder="Pts"
                            />
                            <Button
                              type="button"
                              size="sm"
                              variant="outline"
                              disabled={isBenefitSubmitting}
                              onClick={handleRedeemLoyaltyForVisit}
                              className="h-7 text-[11px]"
                            >
                              Redeem Pts
                            </Button>
                          </div>
                        )}
                    </div>
                  )}

                  {apptPackages.length > 0 && (
                    <div className="pt-2 border-t border-border space-y-1.5">
                      <span className="font-semibold text-foreground block">Active Prepaid Packages</span>
                      {apptPackages.map((pkg: any) => (
                        <div key={pkg.id} className="flex items-center justify-between gap-2">
                          <span className="text-muted-foreground">
                            {pkg.plan_name} ({pkg.sessions_remaining}/{pkg.sessions_total} left)
                          </span>
                          {canWrite && (
                            <Button
                              type="button"
                              size="sm"
                              variant="outline"
                              disabled={isBenefitSubmitting}
                              onClick={() => handleConsumePackageForVisit(pkg.id)}
                              className="h-7 text-[11px]"
                            >
                              Consume 1 Session
                            </Button>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}

            {/* Client Notes */}
            {appointmentDetail.notes && (
              <div className="p-3 rounded-lg bg-zinc-50 dark:bg-zinc-800/40 border border-zinc-200 dark:border-zinc-800 text-xs">
                <span className="font-semibold text-zinc-700 dark:text-zinc-300 block mb-1">Visit Notes:</span>
                <p className="text-zinc-600 dark:text-zinc-400">{appointmentDetail.notes}</p>
              </div>
            )}

            {/* Audit History Timeline */}
            <div>
              <h4 className="text-xs font-semibold text-zinc-500 uppercase mb-2 flex items-center gap-1.5">
                <History className="w-3.5 h-3.5" />
                Audit Trail & Status History
              </h4>
              <div className="max-h-40 overflow-y-auto space-y-2 border border-zinc-200 dark:border-zinc-800 rounded-lg p-3 text-xs bg-zinc-50/50 dark:bg-zinc-800/30">
                {appointmentDetail.status_history.map((h) => (
                  <div key={h.id} className="flex items-start justify-between border-b border-zinc-100 dark:border-zinc-800/60 pb-1.5 last:border-0">
                    <div>
                      <span className="font-semibold uppercase text-zinc-800 dark:text-zinc-200">
                        {h.from_status ? `${h.from_status} → ${h.to_status}` : `Initial: ${h.to_status}`}
                      </span>
                      {h.reason && <p className="text-zinc-500 mt-0.5">{h.reason}</p>}
                    </div>
                    <div className="text-right text-[11px] text-zinc-400">
                      {new Date(h.created_at).toLocaleString([], {
                        month: "short",
                        day: "numeric",
                        hour: "2-digit",
                        minute: "2-digit",
                      })}
                    </div>
                  </div>
                ))}
              </div>
            </div>

            {/* Generated Payment Link Preview */}
            {generatedPayLink && (
              <div className="p-3 rounded-lg bg-amber-500/10 border border-amber-500/30 flex items-center justify-between gap-2 text-xs">
                <div className="truncate">
                  <span className="font-bold text-amber-800 dark:text-amber-300 block">
                    Advance Deposit Payment Link:
                  </span>
                  <span className="font-mono text-[11px] text-zinc-700 dark:text-zinc-300">
                    {generatedPayLink}
                  </span>
                </div>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => {
                    navigator.clipboard.writeText(
                      `${window.location.origin}${generatedPayLink.startsWith("/") ? "" : "/"}${generatedPayLink}`
                    );
                    showToast("Payment link copied to clipboard.", "info", "Copied");
                  }}
                  className="shrink-0 h-7 text-[11px] gap-1"
                >
                  <Copy className="w-3 h-3" /> Copy
                </Button>
              </div>
            )}

            {/* Modal Bottom Operational Actions */}
            <div className="flex flex-wrap items-center justify-between gap-3 pt-4 border-t border-zinc-200 dark:border-zinc-800">
              <div className="flex flex-wrap items-center gap-2">
                {canWrite &&
                  !["cancelled", "no_show", "expired"].includes(appointmentDetail.status) &&
                  parseFloat(appointmentDetail.balance_due) > 0 && (
                    <Button
                      size="sm"
                      onClick={() => {
                        const defaultAmt =
                          appointmentDetail.status === "pending_payment" &&
                          parseFloat(appointmentDetail.advance_required) >
                            parseFloat(appointmentDetail.advance_paid)
                            ? (
                                parseFloat(appointmentDetail.advance_required) -
                                parseFloat(appointmentDetail.advance_paid)
                              ).toFixed(2)
                            : appointmentDetail.balance_due;
                        setOfflineForm({ amount: defaultAmt, method: "upi", notes: "" });
                        setOfflineModalOpen(true);
                      }}
                      className="text-xs gap-1.5 bg-emerald-600 hover:bg-emerald-700 text-white"
                    >
                      <CreditCard className="w-3.5 h-3.5" />
                      Collect Counter Payment
                    </Button>
                  )}

                {canWrite &&
                  !["completed", "cancelled", "no_show", "expired"].includes(appointmentDetail.status) &&
                  parseFloat(appointmentDetail.advance_required) >
                    parseFloat(appointmentDetail.advance_paid) && (
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={handleGenerateAdvanceLink}
                      isLoading={isGeneratingLink}
                      className="text-xs gap-1.5 border-amber-300 text-amber-700 hover:bg-amber-50"
                    >
                      <Link2 className="w-3.5 h-3.5" />
                      Generate Deposit Link
                    </Button>
                  )}

                {canWrite && !["completed", "cancelled", "no_show"].includes(appointmentDetail.status) && (
                  <>
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => {
                        setRescheduleForm({
                          newDate: selectedDate,
                          newTime: "11:00",
                          newStaffId: appointmentDetail.primary_staff_id || "",
                          reason: "",
                        });
                        setRescheduleModalOpen(true);
                      }}
                      className="text-xs gap-1.5"
                    >
                      <RotateCcw className="w-3.5 h-3.5" />
                      Reschedule
                    </Button>
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => {
                        setCancelReason("Client requested cancellation");
                        setCancelModalOpen(true);
                      }}
                      className="text-rose-600 border-rose-300 hover:bg-rose-50 text-xs gap-1.5"
                    >
                      <XCircle className="w-3.5 h-3.5" />
                      Cancel Visit
                    </Button>
                  </>
                )}
              </div>

              <Button variant="outline" size="sm" onClick={() => setDetailModalOpen(false)}>
                Close
              </Button>
            </div>
          </div>
        )}
      </Dialog>

      {/* ==================================================================== */}
      {/* 6. NEW APPOINTMENT BOOKING MODAL */}
      {/* ==================================================================== */}
      <Dialog
        isOpen={bookingModalOpen}
        onClose={() => setBookingModalOpen(false)}
        title="Create Salon Appointment"
        description="Book a new client or walk-in. Slots are protected by database conflict constraints."
        className="max-w-xl"
      >
        <form onSubmit={handleCreateBooking} className="space-y-4">
          {/* Branch & Source */}
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-zinc-700 dark:text-zinc-300 mb-1">Branch</label>
              <input
                type="text"
                disabled
                value={currentBranch?.name || "Active Salon"}
                className="w-full text-xs rounded-md border border-zinc-200 dark:border-zinc-700 bg-zinc-100 dark:bg-zinc-800 px-3 py-2 text-zinc-500"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-zinc-700 dark:text-zinc-300 mb-1">Booking Source</label>
              <select
                value={bookingForm.source}
                onChange={(e) => setBookingForm({ ...bookingForm, source: e.target.value })}
                className="w-full text-xs rounded-md border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-800 px-3 py-2 text-zinc-800 dark:text-zinc-200"
              >
                <option value="dashboard">Front Counter / Phone</option>
                <option value="walk_in">Walk-in Client</option>
              </select>
            </div>
          </div>

          {/* Customer Selection or Inline Quick Add */}
          <div>
            <div className="flex items-center justify-between mb-1">
              <label className="text-xs font-medium text-zinc-700 dark:text-zinc-300">Client</label>
              <button
                type="button"
                onClick={() => setBookingForm({ ...bookingForm, newCustomer: !bookingForm.newCustomer })}
                className="text-xs text-brand-600 hover:underline font-medium"
              >
                {bookingForm.newCustomer ? "Pick Existing Client" : "+ New Client"}
              </button>
            </div>

            {bookingForm.newCustomer ? (
              <div className="grid grid-cols-2 gap-2 p-3 rounded-lg border border-brand-500/30 bg-brand-500/5">
                <div>
                  <input
                    type="text"
                    placeholder="Full Name *"
                    required
                    value={bookingForm.newCustomerName}
                    onChange={(e) => setBookingForm({ ...bookingForm, newCustomerName: e.target.value })}
                    className="w-full text-xs rounded border border-zinc-300 dark:border-zinc-700 px-2.5 py-1.5"
                  />
                </div>
                <div>
                  <input
                    type="tel"
                    placeholder="Phone (+91...) *"
                    required
                    value={bookingForm.newCustomerPhone}
                    onChange={(e) => setBookingForm({ ...bookingForm, newCustomerPhone: e.target.value })}
                    className="w-full text-xs rounded border border-zinc-300 dark:border-zinc-700 px-2.5 py-1.5"
                  />
                </div>
              </div>
            ) : (
              <select
                value={bookingForm.customerId}
                onChange={(e) => setBookingForm({ ...bookingForm, customerId: e.target.value })}
                required
                className="w-full text-xs rounded-md border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-800 px-3 py-2 text-zinc-800 dark:text-zinc-200"
              >
                <option value="">Select Existing Customer...</option>
                {customers.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.full_name} ({c.phone_e164}) {c.is_sensitive ? "⚠️ Sensitive" : ""}
                  </option>
                ))}
              </select>
            )}
          </div>

          {/* Service & Stylist */}
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-zinc-700 dark:text-zinc-300 mb-1">Service *</label>
              <select
                value={bookingForm.serviceId}
                onChange={(e) => setBookingForm({ ...bookingForm, serviceId: e.target.value })}
                required
                className="w-full text-xs rounded-md border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-800 px-3 py-2 text-zinc-800 dark:text-zinc-200"
              >
                <option value="">Select Service...</option>
                {catalogServices.map((cs) => (
                  <option key={cs.service_id} value={cs.service_id}>
                    {cs.service_name || cs.service?.name || "Service"} ({cs.duration_min}m - ₹{cs.base_price})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-zinc-700 dark:text-zinc-300 mb-1">Stylist *</label>
              <select
                value={bookingForm.staffId}
                onChange={(e) => setBookingForm({ ...bookingForm, staffId: e.target.value })}
                required
                className="w-full text-xs rounded-md border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-800 px-3 py-2 text-zinc-800 dark:text-zinc-200"
              >
                <option value="">Select Stylist...</option>
                {staffList.map((st) => (
                  <option key={st.id} value={st.id}>
                    {st.display_name} ({st.designation || "Stylist"})
                  </option>
                ))}
              </select>
            </div>
          </div>

          {/* Date & Time */}
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-zinc-700 dark:text-zinc-300 mb-1">Date</label>
              <input
                type="date"
                value={selectedDate}
                onChange={(e) => setSelectedDate(e.target.value)}
                required
                className="w-full text-xs rounded-md border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-800 px-3 py-2"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-zinc-700 dark:text-zinc-300 mb-1">Start Time</label>
              <select
                value={bookingForm.timeSlot}
                onChange={(e) => setBookingForm({ ...bookingForm, timeSlot: e.target.value })}
                className="w-full text-xs rounded-md border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-800 px-3 py-2"
              >
                {timeSlots.map((ts) => (
                  <option key={ts} value={ts}>
                    {ts}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {/* Notes & Sensitive scalp flag */}
          <div>
            <label className="block text-xs font-medium text-zinc-700 dark:text-zinc-300 mb-1">Notes</label>
            <input
              type="text"
              placeholder="e.g. Needs consultation, prefer senior staff"
              value={bookingForm.notes}
              onChange={(e) => setBookingForm({ ...bookingForm, notes: e.target.value })}
              className="w-full text-xs rounded-md border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-800 px-3 py-2"
            />
          </div>

          <div className="flex items-center gap-2 pt-1">
            <input
              type="checkbox"
              id="override"
              checked={bookingForm.overrideRestrictions}
              onChange={(e) => setBookingForm({ ...bookingForm, overrideRestrictions: e.target.checked })}
              className="rounded border-zinc-300 text-brand-600 focus:ring-brand-500"
            />
            <label htmlFor="override" className="text-xs text-zinc-600 dark:text-zinc-400">
              Override notice boundaries (Manager emergency walk-in exception)
            </label>
          </div>

          {/* Dynamic Pricing Quote Breakdown Preview */}
          {(isQuoteLoading || bookingQuote) && (
            <div className="p-3 rounded-lg border border-zinc-200 dark:border-zinc-800 bg-zinc-50 dark:bg-zinc-800/50 text-xs space-y-1.5">
              <div className="font-semibold text-zinc-700 dark:text-zinc-300 flex items-center justify-between">
                <span className="flex items-center gap-1.5">
                  <Sparkles className="w-3.5 h-3.5 text-primary" />
                  Live Pricing Breakdown
                </span>
                {isQuoteLoading && <span className="text-[11px] text-zinc-400">Calculating...</span>}
              </div>
              {bookingQuote && (
                <div className="space-y-1 pt-1 border-t border-zinc-200/70 dark:border-zinc-700/60">
                  <div className="flex justify-between text-zinc-500">
                    <span>Catalog Subtotal:</span>
                    <span className="font-mono">₹{bookingQuote.subtotal}</span>
                  </div>
                  {bookingQuote.applied_rules.map((r, i) => {
                    const isDiscount = r.rule_type === "off_peak_discount" || r.rule_type === "promotional";
                    return (
                      <div
                        key={i}
                        className={`flex justify-between font-medium ${
                          isDiscount ? "text-emerald-600" : "text-amber-600"
                        }`}
                      >
                        <span>{r.rule_name}:</span>
                        <span className="font-mono">
                          {isDiscount ? `-₹${r.calculated_amount}` : `+₹${r.calculated_amount}`}
                        </span>
                      </div>
                    );
                  })}
                  {parseFloat(bookingQuote.advance_required) > 0 && (
                    <div className="flex justify-between text-amber-600 font-semibold">
                      <span>Advance Deposit Policy:</span>
                      <span className="font-mono">₹{bookingQuote.advance_required}</span>
                    </div>
                  )}
                  {parseFloat(bookingQuote.wallet_available || "0") > 0 && (
                    <div className="pt-1 border-t border-zinc-200/70 dark:border-zinc-700/60 space-y-1">
                      <label className="flex items-center justify-between cursor-pointer text-emerald-700 dark:text-emerald-400 font-semibold">
                        <span className="flex items-center gap-1.5">
                          <input
                            type="checkbox"
                            checked={bookingForm.useWallet}
                            onChange={(e) => setBookingForm({ ...bookingForm, useWallet: e.target.checked })}
                          />
                          Apply Customer Wallet (Avail: ₹{bookingQuote.wallet_available})
                        </span>
                        <span className="font-mono">-₹{bookingQuote.wallet_applied || "0.00"}</span>
                      </label>
                    </div>
                  )}
                  <div className="flex justify-between font-bold text-zinc-900 dark:text-zinc-100 pt-1 border-t border-zinc-200 dark:border-zinc-700">
                    <span>Net Booking Total:</span>
                    <span className="font-mono">₹{bookingQuote.grand_total}</span>
                  </div>
                </div>
              )}
            </div>
          )}

          {/* Modal Actions */}
          <div className="flex items-center justify-end gap-2 pt-3 border-t border-zinc-200 dark:border-zinc-800">
            <Button type="button" variant="outline" size="sm" onClick={() => setBookingModalOpen(false)}>
              Cancel
            </Button>
            <Button
              type="submit"
              size="sm"
              disabled={isBookingSubmitting}
              className="bg-brand-600 hover:bg-brand-700 text-white"
            >
              {isBookingSubmitting ? "Reserving..." : "Confirm Booking"}
            </Button>
          </div>
        </form>
      </Dialog>

      {/* ==================================================================== */}
      {/* 7. RESCHEDULE MODAL */}
      {/* ==================================================================== */}
      <Dialog
        isOpen={rescheduleModalOpen}
        onClose={() => setRescheduleModalOpen(false)}
        title="Reschedule Appointment"
        description="Shift booking date/time or assign to another stylist. Slot conflicts are automatically checked."
        className="max-w-md"
      >
        <form onSubmit={handleReschedule} className="space-y-4">
          <div>
            <label className="block text-xs font-medium text-zinc-700 dark:text-zinc-300 mb-1">New Date</label>
            <input
              type="date"
              value={rescheduleForm.newDate}
              onChange={(e) => setRescheduleForm({ ...rescheduleForm, newDate: e.target.value })}
              required
              className="w-full text-xs rounded-md border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-800 px-3 py-2"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-zinc-700 dark:text-zinc-300 mb-1">New Start Time</label>
            <select
              value={rescheduleForm.newTime}
              onChange={(e) => setRescheduleForm({ ...rescheduleForm, newTime: e.target.value })}
              className="w-full text-xs rounded-md border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-800 px-3 py-2"
            >
              {timeSlots.map((ts) => (
                <option key={ts} value={ts}>
                  {ts}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-zinc-700 dark:text-zinc-300 mb-1">Reassign Stylist (Optional)</label>
            <select
              value={rescheduleForm.newStaffId}
              onChange={(e) => setRescheduleForm({ ...rescheduleForm, newStaffId: e.target.value })}
              className="w-full text-xs rounded-md border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-800 px-3 py-2"
            >
              <option value="">Keep Assigned Stylist</option>
              {staffList.map((st) => (
                <option key={st.id} value={st.id}>
                  {st.display_name} ({st.designation || "Stylist"})
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-zinc-700 dark:text-zinc-300 mb-1">Reason for Reschedule *</label>
            <input
              type="text"
              placeholder="e.g. Client requested 2 hours later"
              value={rescheduleForm.reason}
              onChange={(e) => setRescheduleForm({ ...rescheduleForm, reason: e.target.value })}
              required
              className="w-full text-xs rounded-md border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-800 px-3 py-2"
            />
          </div>
          <div className="flex items-center justify-end gap-2 pt-3 border-t border-zinc-200 dark:border-zinc-800">
            <Button type="button" variant="outline" size="sm" onClick={() => setRescheduleModalOpen(false)}>
              Cancel
            </Button>
            <Button
              type="submit"
              size="sm"
              disabled={isRescheduleSubmitting}
              className="bg-brand-600 hover:bg-brand-700 text-white"
            >
              {isRescheduleSubmitting ? "Shifting..." : "Confirm Reschedule"}
            </Button>
          </div>
        </form>
      </Dialog>

      {/* ==================================================================== */}
      {/* 8. CANCEL CONFIRMATION DIALOG (WITH STEP 17 ELIGIBILITY PREVIEW) */}
      {/* ==================================================================== */}
      <Dialog
        isOpen={cancelModalOpen}
        onClose={() => setCancelModalOpen(false)}
        title="Cancel Appointment & Evaluate Policy"
        description="Review cancellation policy outcome, credit/refund split, or forfeiture before releasing the slot."
        className="max-w-lg"
      >
        <div className="space-y-4 text-xs">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-medium text-zinc-700 dark:text-zinc-300 mb-1">Initiated By</label>
              <select
                value={cancelInitiatedBy}
                onChange={(e: any) => setCancelInitiatedBy(e.target.value)}
                className="w-full rounded-md border border-zinc-300 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-800 px-2.5 py-1.5"
              >
                <option value="customer">Customer Request</option>
                <option value="staff">Staff on Behalf of Client</option>
                <option value="salon">Salon-Initiated (100% Return)</option>
              </select>
            </div>
            <div>
              <label className="block font-medium text-zinc-700 dark:text-zinc-300 mb-1">Preferred Resolution</label>
              <select
                value={cancelResolution}
                onChange={(e: any) => setCancelResolution(e.target.value)}
                className="w-full rounded-md border border-zinc-300 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-800 px-2.5 py-1.5"
              >
                <option value="wallet_credit">Carry Forward to Wallet</option>
                <option value="refund_to_source">Refund to Source (if eligible)</option>
              </select>
            </div>
          </div>

          <label className="flex items-center gap-2 cursor-pointer text-zinc-700 dark:text-zinc-300">
            <input
              type="checkbox"
              checked={cancelForceMajeure}
              onChange={(e) => setCancelForceMajeure(e.target.checked)}
            />
            Manager Force Majeure Override (100% return; reason mandatory)
          </label>

          {/* Policy Eligibility Dry-Run Output */}
          <div className="p-3.5 rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-800/50 space-y-2">
            <div className="flex items-center justify-between font-bold">
              <span>Policy Outcome Preview</span>
              {isEvaluatingCancel ? (
                <span className="text-zinc-400">Evaluating...</span>
              ) : (
                cancelPreview && (
                  <Badge variant={cancelPreview.outcome === "forfeit" ? "destructive" : "success"}>
                    {cancelPreview.outcome}
                  </Badge>
                )
              )}
            </div>
            {cancelPreview && (
              <>
                <div className="grid grid-cols-3 gap-2 font-mono pt-1 border-t border-zinc-200 dark:border-zinc-700">
                  <div>
                    <span className="text-[10px] text-zinc-500 block">Wallet Credit</span>
                    <span className="font-bold text-emerald-600">₹{cancelPreview.credited_amount}</span>
                  </div>
                  <div>
                    <span className="text-[10px] text-zinc-500 block">Source Refund</span>
                    <span className="font-bold text-blue-600">₹{cancelPreview.refunded_amount}</span>
                  </div>
                  <div>
                    <span className="text-[10px] text-zinc-500 block">Forfeited</span>
                    <span className="font-bold text-rose-600">₹{cancelPreview.forfeited_amount}</span>
                  </div>
                </div>
                <p className="text-[11px] text-zinc-600 dark:text-zinc-400 leading-relaxed">
                  {cancelPreview.explanation}
                </p>
              </>
            )}
          </div>

          <div>
            <label className="block font-medium text-zinc-700 dark:text-zinc-300 mb-1">
              Cancellation Reason *
            </label>
            <input
              type="text"
              value={cancelReason}
              onChange={(e) => setCancelReason(e.target.value)}
              required
              className="w-full rounded-md border border-zinc-300 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-800 px-3 py-2 text-zinc-900 dark:text-zinc-100"
            />
          </div>
          <div className="flex items-center justify-end gap-2 pt-3 border-t border-zinc-200 dark:border-zinc-800">
            <Button variant="outline" size="sm" onClick={() => setCancelModalOpen(false)}>
              Keep Booking
            </Button>
            <Button
              variant="destructive"
              size="sm"
              onClick={handleCancelAppointment}
              disabled={isCancelSubmitting}
            >
              {isCancelSubmitting ? "Processing..." : "Confirm Cancellation"}
            </Button>
          </div>
        </div>
      </Dialog>

      {/* ==================================================================== */}
      {/* 9. COUNTER / OFFLINE PAYMENT DIALOG */}
      {/* ==================================================================== */}
      <Dialog
        isOpen={offlineModalOpen}
        onClose={() => setOfflineModalOpen(false)}
        title="Record Counter / POS Payment"
        description="Settle advance deposit or final balance received in person via Cash, UPI, Card, or POS."
        className="max-w-md"
      >
        <form onSubmit={handleRecordOfflinePayment} className="space-y-4 text-xs">
          <div>
            <label className="block font-medium text-zinc-700 dark:text-zinc-300 mb-1">
              Amount Collected (INR) *
            </label>
            <input
              type="number"
              step="0.01"
              min="0.01"
              value={offlineForm.amount}
              onChange={(e) => setOfflineForm({ ...offlineForm, amount: e.target.value })}
              required
              className="w-full rounded-md border border-zinc-300 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-800 px-3 py-2"
            />
          </div>
          <div>
            <label className="block font-medium text-zinc-700 dark:text-zinc-300 mb-1">
              Payment Method *
            </label>
            <select
              value={offlineForm.method}
              onChange={(e: any) => setOfflineForm({ ...offlineForm, method: e.target.value })}
              className="w-full rounded-md border border-zinc-300 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-800 px-3 py-2"
            >
              <option value="upi">UPI (Counter QR / App)</option>
              <option value="cash">Cash</option>
              <option value="card">Debit / Credit Card</option>
              <option value="pos">POS Terminal</option>
            </select>
          </div>
          <div>
            <label className="block font-medium text-zinc-700 dark:text-zinc-300 mb-1">
              Receipt / Notes (Optional)
            </label>
            <input
              type="text"
              placeholder="e.g., UPI Ref #123456 or settled at counter"
              value={offlineForm.notes}
              onChange={(e) => setOfflineForm({ ...offlineForm, notes: e.target.value })}
              className="w-full rounded-md border border-zinc-300 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-800 px-3 py-2"
            />
          </div>
          <div className="flex justify-end gap-2 pt-3 border-t border-zinc-200 dark:border-zinc-800">
            <Button type="button" variant="outline" size="sm" onClick={() => setOfflineModalOpen(false)}>
              Cancel
            </Button>
            <Button
              type="submit"
              size="sm"
              isLoading={isOfflineSubmitting}
              className="bg-emerald-600 hover:bg-emerald-700 text-white"
            >
              Record Payment
            </Button>
          </div>
        </form>
      </Dialog>
    </div>
  );
}
