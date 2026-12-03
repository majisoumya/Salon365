"use client";

import React, { useEffect, useState, useMemo, useCallback } from "react";
import { useAuth } from "@/lib/auth-context";
import { useBranch } from "@/lib/branch-context";
import { useToast } from "@/components/ui/toast";
import {
  Users,
  UserCheck,
  Search,
  Plus,
  Phone,
  Mail,
  ShieldCheck,
  ShieldAlert,
  AlertTriangle,
  Heart,
  MessageCircle,
  FileText,
  Calendar,
  Sparkles,
  RefreshCw,
  Edit3,
  Trash2,
  ExternalLink,
  CheckCircle2,
  XCircle,
  User,
  SlidersHorizontal,
  Info,
  Clock,
  VolumeX,
  Volume2,
  Building2,
  Copy,
  Check,
  Award,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader, CardTitle, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Dialog, ConfirmDialog } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Skeleton } from "@/components/ui/skeleton";
import { StatCard } from "@/components/ui/stat-card";

// ============================================================================
// TYPES
// ============================================================================

interface CustomerSummary {
  id: string;
  organization_id: string;
  full_name: string;
  phone_e164: string;
  email?: string | null;
  gender?: "female" | "male" | "non_binary" | "prefer_not_to_say" | null;
  date_of_birth?: string | null;
  source: string;
  referral_code?: string | null;
  marketing_opt_in: boolean;
  whatsapp_opt_in: boolean;
  preferred_language: string;
  preferred_branch_id?: string | null;
  preferred_branch_name?: string | null;
  preferred_staff_id?: string | null;
  preferred_staff_name?: string | null;
  is_sensitive: boolean;
  allergies_summary?: string | null;
  first_visit_at?: string | null;
  last_visit_at?: string | null;
  created_at: string;
  updated_at: string;
}

interface CustomerPreference {
  allergies_sensitivities?: string | null;
  is_sensitive: boolean;
  preferred_time_of_day?: string | null;
  quiet_hours: boolean;
  communication_channel: "whatsapp" | "sms" | "email" | "phone";
}

interface CustomerNote {
  id: string;
  customer_id: string;
  branch_id: string;
  branch_name?: string | null;
  author_user_id: string;
  author_name?: string | null;
  note: string;
  visibility: "branch" | "org";
  created_at: string;
  updated_at: string;
}

interface CustomerDetail extends CustomerSummary {
  marketing_opt_in_at?: string | null;
  marketing_opt_out_at?: string | null;
  preferences?: CustomerPreference | null;
  notes: CustomerNote[];
}

interface StaffOption {
  id: string;
  display_name: string;
  branch_id: string;
  designation: string;
}

interface CustomerLookupResult {
  id: string;
  full_name: string;
  phone_e164: string;
  email?: string | null;
  preferred_branch_id?: string | null;
  preferred_staff_id?: string | null;
  is_sensitive: boolean;
  last_visit_at?: string | null;
}

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000/api/v1";

export default function CustomersManagementPage() {
  const { token, hasPermission } = useAuth();
  const { branches, activeBranch } = useBranch();
  const { showToast } = useToast();

  const canRead = hasPermission("customers.read");
  const canWrite = hasPermission("customers.write");

  // State
  const [customers, setCustomers] = useState<CustomerSummary[]>([]);
  const [staffList, setStaffList] = useState<StaffOption[]>([]);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [isRefreshing, setIsRefreshing] = useState<boolean>(false);

  // Filters
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [branchFilter, setBranchFilter] = useState<string>("all");
  const [marketingFilter, setMarketingFilter] = useState<string>("all");
  const [genderFilter, setGenderFilter] = useState<string>("all");

  // Copied state for phone numbers
  const [copiedPhoneId, setCopiedPhoneId] = useState<string | null>(null);

  // Modals & Drawers
  const [isCreateOpen, setIsCreateOpen] = useState<boolean>(false);
  const [isDetailOpen, setIsDetailOpen] = useState<boolean>(false);
  const [selectedCustomer, setSelectedCustomer] = useState<CustomerDetail | null>(null);
  const [isLoadingDetail, setIsLoadingDetail] = useState<boolean>(false);
  const [activeDetailTab, setActiveDetailTab] = useState<"profile" | "preferences" | "consent" | "notes" | "rewards">("profile");
  const [custRewardsSummary, setCustRewardsSummary] = useState<{
    loyalty: any;
    memberships: any[];
    packages: any[];
    referrals: any;
  } | null>(null);

  // Phone Lookup Modal
  const [isLookupOpen, setIsLookupOpen] = useState<boolean>(false);
  const [lookupPhone, setLookupPhone] = useState<string>("");
  const [isLookingUp, setIsLookingUp] = useState<boolean>(false);
  const [lookupResult, setLookupResult] = useState<CustomerLookupResult | null | undefined>(undefined);

  // Archive / Delete Confirmation
  const [customerToDelete, setCustomerToDelete] = useState<CustomerSummary | null>(null);
  const [isDeleting, setIsDeleting] = useState<boolean>(false);

  // Forms State
  const [createForm, setCreateForm] = useState({
    full_name: "",
    phone_e164: "",
    email: "",
    gender: "female" as const,
    date_of_birth: "",
    source: "walk_in",
    referral_code: "",
    preferred_language: "en",
    preferred_branch_id: "",
    preferred_staff_id: "",
    marketing_opt_in: false,
    whatsapp_opt_in: true,
    is_sensitive: false,
    allergies_sensitivities: "",
    initial_note: "",
  });
  const [isSubmittingCreate, setIsSubmittingCreate] = useState<boolean>(false);

  // Edit Profile Form
  const [editProfileForm, setEditProfileForm] = useState({
    full_name: "",
    phone_e164: "",
    email: "",
    gender: "",
    date_of_birth: "",
    source: "",
    referral_code: "",
    preferred_language: "en",
    preferred_branch_id: "",
    preferred_staff_id: "",
    marketing_opt_in: false,
    whatsapp_opt_in: true,
  });
  const [isSubmittingEdit, setIsSubmittingEdit] = useState<boolean>(false);

  // Edit Preferences Form
  const [editPrefForm, setEditPrefForm] = useState<{
    allergies_sensitivities: string;
    is_sensitive: boolean;
    preferred_time_of_day: string;
    quiet_hours: boolean;
    communication_channel: "whatsapp" | "sms" | "email" | "phone";
  }>({
    allergies_sensitivities: "",
    is_sensitive: false,
    preferred_time_of_day: "afternoon",
    quiet_hours: false,
    communication_channel: "whatsapp",
  });
  const [isSubmittingPref, setIsSubmittingPref] = useState<boolean>(false);

  // Add Note Form
  const [newNoteForm, setNewNoteForm] = useState({
    note: "",
    visibility: "branch" as "branch" | "org",
    branch_id: "",
  });
  const [isSubmittingNote, setIsSubmittingNote] = useState<boolean>(false);

  // ============================================================================
  // DATA FETCHING
  // ============================================================================

  const loadCustomers = useCallback(
    async (silent: boolean = false) => {
      if (!token || !canRead) {
        setIsLoading(false);
        return;
      }

      if (!silent) setIsLoading(true);
      else setIsRefreshing(true);

      try {
        const queryParams = new URLSearchParams();
        if (searchQuery.trim()) queryParams.set("search", searchQuery.trim());
        if (branchFilter !== "all") queryParams.set("preferred_branch_id", branchFilter);
        if (marketingFilter === "opted_in") queryParams.set("marketing_opt_in", "true");
        if (marketingFilter === "opted_out") queryParams.set("marketing_opt_in", "false");
        if (genderFilter !== "all") queryParams.set("gender", genderFilter);
        queryParams.set("limit", "100");

        const res = await fetch(`${API_BASE_URL}/customers?${queryParams.toString()}`, {
          headers: {
            Authorization: `Bearer ${token}`,
            "Content-Type": "application/json",
          },
        });

        if (res.ok) {
          const data: CustomerSummary[] = await res.json();
          setCustomers(data);
        } else {
          showToast("Failed to fetch customer directory.", "error", "Directory Error");
        }
      } catch (err) {
        showToast("Network error while connecting to customer service.", "error", "Network Error");
      } finally {
        setIsLoading(false);
        setIsRefreshing(false);
      }
    },
    [token, canRead, searchQuery, branchFilter, marketingFilter, genderFilter, showToast]
  );

  const loadStaffOptions = useCallback(async () => {
    if (!token) return;
    try {
      const res = await fetch(`${API_BASE_URL}/staff?limit=100`, {
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
      });
      if (res.ok) {
        const data: StaffOption[] = await res.json();
        setStaffList(data);
      }
    } catch {
      // Non-blocking
    }
  }, [token]);

  useEffect(() => {
    loadCustomers();
    loadStaffOptions();
  }, [loadCustomers, loadStaffOptions]);

  // Load Customer Detail
  const openCustomerDetail = async (customerId: string, defaultTab: "profile" | "preferences" | "consent" | "notes" | "rewards" = "profile") => {
    if (!token) return;
    setIsLoadingDetail(true);
    setIsDetailOpen(true);
    setActiveDetailTab(defaultTab);
    setCustRewardsSummary(null);

    try {
      const [res, lRes, mRes, pRes, rRes] = await Promise.all([
        fetch(`${API_BASE_URL}/customers/${customerId}`, {
          headers: {
            Authorization: `Bearer ${token}`,
            "Content-Type": "application/json",
          },
        }),
        fetch(`${API_BASE_URL}/customers/${customerId}/loyalty`, { headers: { Authorization: `Bearer ${token}` } }),
        fetch(`${API_BASE_URL}/customers/${customerId}/memberships`, { headers: { Authorization: `Bearer ${token}` } }),
        fetch(`${API_BASE_URL}/customers/${customerId}/packages`, { headers: { Authorization: `Bearer ${token}` } }),
        fetch(`${API_BASE_URL}/customers/${customerId}/referrals`, { headers: { Authorization: `Bearer ${token}` } }),
      ]);

      setCustRewardsSummary({
        loyalty: lRes.ok ? await lRes.json() : null,
        memberships: mRes.ok ? await mRes.json() : [],
        packages: pRes.ok ? await pRes.json() : [],
        referrals: rRes.ok ? await rRes.json() : null,
      });

      if (res.ok) {
        const data: CustomerDetail = await res.json();
        setSelectedCustomer(data);

        // Populate edit forms
        setEditProfileForm({
          full_name: data.full_name || "",
          phone_e164: data.phone_e164 || "",
          email: data.email || "",
          gender: data.gender || "",
          date_of_birth: data.date_of_birth || "",
          source: data.source || "walk_in",
          referral_code: data.referral_code || "",
          preferred_language: data.preferred_language || "en",
          preferred_branch_id: data.preferred_branch_id || "",
          preferred_staff_id: data.preferred_staff_id || "",
          marketing_opt_in: data.marketing_opt_in,
          whatsapp_opt_in: data.whatsapp_opt_in,
        });

        setEditPrefForm({
          allergies_sensitivities: data.preferences?.allergies_sensitivities || "",
          is_sensitive: data.preferences?.is_sensitive || data.is_sensitive || false,
          preferred_time_of_day: data.preferences?.preferred_time_of_day || "afternoon",
          quiet_hours: data.preferences?.quiet_hours || false,
          communication_channel: data.preferences?.communication_channel || "whatsapp",
        });

        // Initialize note form branch to active branch or client preferred branch
        setNewNoteForm({
          note: "",
          visibility: "branch",
          branch_id: activeBranch?.id || data.preferred_branch_id || (branches.length > 0 ? branches[0].id : ""),
        });
      } else {
        showToast("Unable to load customer profile details.", "error", "Error");
        setIsDetailOpen(false);
      }
    } catch (err) {
      showToast("Network error fetching customer details.", "error", "Network Error");
      setIsDetailOpen(false);
    } finally {
      setIsLoadingDetail(false);
    }
  };

  // ============================================================================
  // FORM HANDLERS
  // ============================================================================

  const handleCreateCustomer = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token) return;

    if (!createForm.full_name.trim()) {
      showToast("Please provide the client's full name.", "warning", "Validation");
      return;
    }
    if (!createForm.phone_e164.trim()) {
      showToast("Please provide a valid contact phone number.", "warning", "Validation");
      return;
    }

    setIsSubmittingCreate(true);
    try {
      const payload: Record<string, unknown> = {
        full_name: createForm.full_name.trim(),
        phone_e164: createForm.phone_e164.trim(),
        email: createForm.email.trim() || null,
        gender: createForm.gender || null,
        date_of_birth: createForm.date_of_birth || null,
        source: createForm.source,
        referral_code: createForm.referral_code.trim() || null,
        preferred_language: createForm.preferred_language,
        preferred_branch_id: createForm.preferred_branch_id || null,
        preferred_staff_id: createForm.preferred_staff_id || null,
        marketing_opt_in: createForm.marketing_opt_in,
        whatsapp_opt_in: createForm.whatsapp_opt_in,
      };

      if (createForm.is_sensitive || createForm.allergies_sensitivities.trim()) {
        payload.preferences = {
          is_sensitive: createForm.is_sensitive,
          allergies_sensitivities: createForm.allergies_sensitivities.trim() || null,
          communication_channel: "whatsapp",
          quiet_hours: false,
        };
      }

      if (createForm.initial_note.trim()) {
        payload.initial_note = createForm.initial_note.trim();
      }

      const res = await fetch(`${API_BASE_URL}/customers`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify(payload),
      });

      if (res.status === 201) {
        showToast("Client profile successfully registered.", "success", "Client Enrolled");
        setIsCreateOpen(false);
        // Reset form
        setCreateForm({
          full_name: "",
          phone_e164: "",
          email: "",
          gender: "female",
          date_of_birth: "",
          source: "walk_in",
          referral_code: "",
          preferred_language: "en",
          preferred_branch_id: activeBranch?.id || "",
          preferred_staff_id: "",
          marketing_opt_in: false,
          whatsapp_opt_in: true,
          is_sensitive: false,
          allergies_sensitivities: "",
          initial_note: "",
        });
        loadCustomers(true);
      } else if (res.status === 409) {
        const errorData = await res.json().catch(() => null);
        showToast(
          errorData?.detail || "A client with this phone number already exists in your organization.",
          "error",
          "Duplicate Phone Number"
        );
      } else {
        const errorData = await res.json().catch(() => null);
        showToast(errorData?.detail || "Failed to create client record.", "error", "Registration Failed");
      }
    } catch {
      showToast("Network error during client registration.", "error", "Network Error");
    } finally {
      setIsSubmittingCreate(false);
    }
  };

  const handleUpdateProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !selectedCustomer) return;

    setIsSubmittingEdit(true);
    try {
      const payload: Record<string, unknown> = {
        full_name: editProfileForm.full_name.trim(),
        phone_e164: editProfileForm.phone_e164.trim() || null,
        email: editProfileForm.email.trim() || null,
        gender: editProfileForm.gender || null,
        date_of_birth: editProfileForm.date_of_birth || null,
        source: editProfileForm.source || null,
        referral_code: editProfileForm.referral_code.trim() || null,
        preferred_language: editProfileForm.preferred_language,
        preferred_branch_id: editProfileForm.preferred_branch_id || null,
        preferred_staff_id: editProfileForm.preferred_staff_id || null,
        marketing_opt_in: editProfileForm.marketing_opt_in,
        whatsapp_opt_in: editProfileForm.whatsapp_opt_in,
      };

      const res = await fetch(`${API_BASE_URL}/customers/${selectedCustomer.id}`, {
        method: "PATCH",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify(payload),
      });

      if (res.ok) {
        showToast("Client profile updated successfully.", "success", "Saved");
        // Reload details & customer list
        openCustomerDetail(selectedCustomer.id, "profile");
        loadCustomers(true);
      } else if (res.status === 409) {
        showToast("Phone number belongs to another client record.", "error", "Duplicate Phone");
      } else {
        const err = await res.json().catch(() => null);
        showToast(err?.detail || "Failed to update profile.", "error", "Update Error");
      }
    } catch {
      showToast("Network error updating client profile.", "error", "Network Error");
    } finally {
      setIsSubmittingEdit(false);
    }
  };

  const handleUpdatePreferences = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !selectedCustomer) return;

    setIsSubmittingPref(true);
    try {
      const payload = {
        allergies_sensitivities: editPrefForm.allergies_sensitivities.trim() || null,
        is_sensitive: editPrefForm.is_sensitive,
        preferred_time_of_day: editPrefForm.preferred_time_of_day || null,
        quiet_hours: editPrefForm.quiet_hours,
        communication_channel: editPrefForm.communication_channel,
      };

      const res = await fetch(`${API_BASE_URL}/customers/${selectedCustomer.id}/preferences`, {
        method: "PUT",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify(payload),
      });

      if (res.ok) {
        showToast("Treatment preferences and allergy alerts updated.", "success", "Preferences Saved");
        openCustomerDetail(selectedCustomer.id, "preferences");
        loadCustomers(true);
      } else {
        const err = await res.json().catch(() => null);
        showToast(err?.detail || "Failed to update preferences.", "error", "Error");
      }
    } catch {
      showToast("Network error updating preferences.", "error", "Network Error");
    } finally {
      setIsSubmittingPref(false);
    }
  };

  const handleAddNote = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !selectedCustomer) return;

    if (!newNoteForm.note.trim()) {
      showToast("Please enter consultation or formula notes.", "warning", "Note Empty");
      return;
    }
    if (!newNoteForm.branch_id) {
      showToast("Please select the recording salon branch.", "warning", "Branch Required");
      return;
    }

    setIsSubmittingNote(true);
    try {
      const res = await fetch(`${API_BASE_URL}/customers/${selectedCustomer.id}/notes`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          branch_id: newNoteForm.branch_id,
          note: newNoteForm.note.trim(),
          visibility: newNoteForm.visibility,
        }),
      });

      if (res.status === 201) {
        showToast("Staff consultation note recorded.", "success", "Note Added");
        setNewNoteForm({
          ...newNoteForm,
          note: "",
        });
        openCustomerDetail(selectedCustomer.id, "notes");
      } else {
        const err = await res.json().catch(() => null);
        showToast(err?.detail || "Failed to save note.", "error", "Note Error");
      }
    } catch {
      showToast("Network error saving note.", "error", "Network Error");
    } finally {
      setIsSubmittingNote(false);
    }
  };

  const handleDeleteCustomer = async () => {
    if (!token || !customerToDelete) return;
    setIsDeleting(true);

    try {
      const res = await fetch(`${API_BASE_URL}/customers/${customerToDelete.id}`, {
        method: "DELETE",
        headers: {
          Authorization: `Bearer ${token}`,
        },
      });

      if (res.status === 204) {
        showToast(`Client profile ${customerToDelete.full_name} has been archived.`, "info", "Archived");
        setCustomerToDelete(null);
        if (selectedCustomer?.id === customerToDelete.id) {
          setIsDetailOpen(false);
        }
        loadCustomers(true);
      } else {
        const err = await res.json().catch(() => null);
        showToast(err?.detail || "Failed to archive client.", "error", "Archive Error");
      }
    } catch {
      showToast("Network error while archiving client.", "error", "Network Error");
    } finally {
      setIsDeleting(false);
    }
  };

  const handlePhoneLookup = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !lookupPhone.trim()) return;

    setIsLookingUp(true);
    setLookupResult(undefined);

    try {
      const res = await fetch(`${API_BASE_URL}/customers/lookup?phone=${encodeURIComponent(lookupPhone.trim())}`, {
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
      });

      if (res.ok) {
        const data = await res.json();
        setLookupResult(data);
      } else {
        setLookupResult(null);
      }
    } catch {
      showToast("Lookup failed due to network error.", "error", "Error");
      setLookupResult(null);
    } finally {
      setIsLookingUp(false);
    }
  };

  const copyToClipboard = (text: string, id: string) => {
    navigator.clipboard.writeText(text);
    setCopiedPhoneId(id);
    showToast("Phone number copied to clipboard.", "info", "Copied");
    setTimeout(() => setCopiedPhoneId(null), 2000);
  };

  // ============================================================================
  // METRICS & COMPUTED STATS
  // ============================================================================

  const metrics = useMemo(() => {
    const total = customers.length;
    const whatsappActive = customers.filter((c) => c.whatsapp_opt_in).length;
    const marketingOptIn = customers.filter((c) => c.marketing_opt_in).length;
    const sensitiveCount = customers.filter((c) => c.is_sensitive).length;
    const marketingPercent = total > 0 ? Math.round((marketingOptIn / total) * 100) : 0;
    const whatsappPercent = total > 0 ? Math.round((whatsappActive / total) * 100) : 0;

    return {
      total,
      whatsappActive,
      whatsappPercent,
      marketingOptIn,
      marketingPercent,
      sensitiveCount,
    };
  }, [customers]);

  // Formatted date helper
  const formatDate = (isoString?: string | null) => {
    if (!isoString) return "Never";
    try {
      const d = new Date(isoString);
      return d.toLocaleDateString("en-IN", {
        day: "numeric",
        month: "short",
        year: "numeric",
      });
    } catch {
      return isoString;
    }
  };

  const formatDateTime = (isoString?: string | null) => {
    if (!isoString) return "Not recorded";
    try {
      const d = new Date(isoString);
      return d.toLocaleString("en-IN", {
        day: "numeric",
        month: "short",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      });
    } catch {
      return isoString;
    }
  };

  // ============================================================================
  // RENDER
  // ============================================================================

  if (!canRead) {
    return (
      <div className="p-8">
        <EmptyState
          icon={<ShieldAlert className="w-8 h-8 text-rose-500" />}
          title="Access Restricted"
          description="You do not have sufficient permissions (customers.read) to view the client directory. Contact your salon administrator."
        />
      </div>
    );
  }

  return (
    <div className="space-y-6 pb-12">
      {/* Page Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-2xl font-black tracking-tight text-foreground">
              Client Management & History
            </h1>
            <Badge variant="outline" className="text-[11px] font-bold border-primary/30 text-primary">
              Step 11 Live
            </Badge>
          </div>
          <p className="text-xs text-muted-foreground mt-1">
            Centralized client directory, E.164 phone uniqueness, scalp sensitivities, explicit marketing consent, and confidential consultation notes.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              setLookupPhone("");
              setLookupResult(undefined);
              setIsLookupOpen(true);
            }}
            className="gap-1.5 text-xs font-semibold"
          >
            <Phone className="w-3.5 h-3.5 text-primary" />
            Fast Phone Lookup
          </Button>

          <Button
            variant="outline"
            size="sm"
            onClick={() => loadCustomers(true)}
            disabled={isRefreshing}
            className="gap-1.5 text-xs"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isRefreshing ? "animate-spin" : ""}`} />
            Refresh
          </Button>

          {canWrite && (
            <Button
              size="sm"
              onClick={() => {
                setCreateForm({
                  full_name: "",
                  phone_e164: "",
                  email: "",
                  gender: "female",
                  date_of_birth: "",
                  source: "walk_in",
                  referral_code: "",
                  preferred_language: "en",
                  preferred_branch_id: activeBranch?.id || (branches.length > 0 ? branches[0].id : ""),
                  preferred_staff_id: "",
                  marketing_opt_in: false,
                  whatsapp_opt_in: true,
                  is_sensitive: false,
                  allergies_sensitivities: "",
                  initial_note: "",
                });
                setIsCreateOpen(true);
              }}
              className="gap-1.5 text-xs font-semibold shadow-elevation"
            >
              <Plus className="w-3.5 h-3.5" />
              New Client Profile
            </Button>
          )}
        </div>
      </div>

      {/* KPI Stat Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard
          title="Total Clients"
          value={isLoading ? "..." : metrics.total}
          change="Directory Database"
          trend="neutral"
          period="Across all branches"
          icon={<Users className="w-4 h-4" />}
        />
        <StatCard
          title="WhatsApp Active"
          value={isLoading ? "..." : metrics.whatsappActive}
          change={`${metrics.whatsappPercent}% coverage`}
          trend={metrics.whatsappPercent >= 80 ? "up" : "neutral"}
          period="Transactional messages"
          icon={<MessageCircle className="w-4 h-4 text-emerald-500" />}
        />
        <StatCard
          title="Marketing Consent"
          value={isLoading ? "..." : `${metrics.marketingPercent}%`}
          change={`${metrics.marketingOptIn} opted in`}
          trend={metrics.marketingPercent >= 50 ? "up" : "neutral"}
          period="Explicit regulatory consent"
          icon={<Sparkles className="w-4 h-4 text-amber-500" />}
        />
        <StatCard
          title="Sensitivity Alerts"
          value={isLoading ? "..." : metrics.sensitiveCount}
          change="Chemical & Scalp"
          trend={metrics.sensitiveCount > 0 ? "down" : "neutral"}
          period="Safety warnings flagged"
          icon={<Heart className="w-4 h-4 text-rose-500" />}
        />
      </div>

      {/* Search & Filter Toolbar */}
      <Card className="border-border shadow-subtle">
        <CardContent className="p-4 space-y-3">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            {/* Live Search */}
            <div className="relative">
              <Search className="w-4 h-4 text-muted-foreground absolute left-3 top-1/2 -translate-y-1/2" />
              <Input
                placeholder="Search by name, phone or email..."
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                className="pl-9 text-xs"
              />
            </div>

            {/* Branch Filter */}
            <select
              value={branchFilter}
              onChange={(e) => setBranchFilter(e.target.value)}
              className="h-9 px-3 rounded-xl border border-input bg-background text-foreground text-xs focus:ring-2 focus:ring-primary/20 outline-none"
            >
              <option value="all">All Preferred Branches</option>
              {branches.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name} ({b.code})
                </option>
              ))}
            </select>

            {/* Marketing Filter */}
            <select
              value={marketingFilter}
              onChange={(e) => setMarketingFilter(e.target.value)}
              className="h-9 px-3 rounded-xl border border-input bg-background text-foreground text-xs focus:ring-2 focus:ring-primary/20 outline-none"
            >
              <option value="all">All Marketing Statuses</option>
              <option value="opted_in">Opted In (Promotions Allowed)</option>
              <option value="opted_out">Opted Out (No Promo Campaigns)</option>
            </select>

            {/* Gender Filter */}
            <select
              value={genderFilter}
              onChange={(e) => setGenderFilter(e.target.value)}
              className="h-9 px-3 rounded-xl border border-input bg-background text-foreground text-xs focus:ring-2 focus:ring-primary/20 outline-none"
            >
              <option value="all">All Demographics</option>
              <option value="female">Female</option>
              <option value="male">Male</option>
              <option value="non_binary">Non-binary</option>
              <option value="prefer_not_to_say">Undisclosed</option>
            </select>
          </div>
        </CardContent>
      </Card>

      {/* Customer Directory Table */}
      <Card className="border-border shadow-subtle overflow-hidden">
        <CardHeader className="py-4 px-6 border-b border-border flex flex-row items-center justify-between">
          <div>
            <CardTitle className="text-base font-bold text-foreground">
              Customer Profiles ({customers.length})
            </CardTitle>
            <p className="text-xs text-muted-foreground mt-0.5">
              Natural primary key: E.164 phone per salon organization.
            </p>
          </div>
          <span className="text-xs text-muted-foreground">
            Active Scope: {activeBranch ? activeBranch.name : "Organization-wide"}
          </span>
        </CardHeader>

        <CardContent className="p-0">
          {isLoading ? (
            <div className="p-6 space-y-3">
              {[...Array(5)].map((_, i) => (
                <Skeleton key={i} className="h-14 w-full rounded-xl" />
              ))}
            </div>
          ) : customers.length === 0 ? (
            <div className="py-12">
              <EmptyState
                icon={<Users className="w-8 h-8 text-muted-foreground" />}
                title="No client profiles found"
                description={
                  searchQuery || branchFilter !== "all" || marketingFilter !== "all"
                    ? "Try adjusting your search criteria or resetting filters."
                    : "No clients registered yet in your organization database."
                }
                actionLabel={canWrite ? "Register First Client" : undefined}
                onAction={canWrite ? () => setIsCreateOpen(true) : undefined}
              />
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="bg-muted/40 text-muted-foreground border-b border-border font-semibold uppercase tracking-wider text-[11px]">
                    <th className="py-3 px-4">Client Identity</th>
                    <th className="py-3 px-4">Phone & WhatsApp</th>
                    <th className="py-3 px-4">Branch & Stylist</th>
                    <th className="py-3 px-4">Sensitivities</th>
                    <th className="py-3 px-4">Consent Status</th>
                    <th className="py-3 px-4">Last Visit</th>
                    <th className="py-3 px-4 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {customers.map((c) => {
                    const waNumber = c.phone_e164.replace("+", "");
                    return (
                      <tr
                        key={c.id}
                        className="hover:bg-muted/30 transition-colors group cursor-pointer"
                        onClick={() => openCustomerDetail(c.id, "profile")}
                      >
                        {/* Name & Source */}
                        <td className="py-3.5 px-4">
                          <div className="flex items-center gap-3">
                            <div className="w-9 h-9 rounded-full bg-primary/10 text-primary flex items-center justify-center font-bold text-xs uppercase shrink-0">
                              {c.full_name.slice(0, 2)}
                            </div>
                            <div>
                              <p className="font-bold text-foreground text-sm group-hover:text-primary transition-colors">
                                {c.full_name}
                              </p>
                              <div className="flex items-center gap-2 mt-0.5">
                                <span className="text-[11px] text-muted-foreground">
                                  {c.email || "No email on file"}
                                </span>
                                <span className="text-muted-foreground/40">•</span>
                                <Badge variant="outline" className="text-[10px] px-1.5 py-0 uppercase">
                                  {c.source.replace("_", " ")}
                                </Badge>
                              </div>
                            </div>
                          </div>
                        </td>

                        {/* Phone & WhatsApp */}
                        <td className="py-3.5 px-4" onClick={(e) => e.stopPropagation()}>
                          <div className="flex items-center gap-2">
                            <span className="font-mono text-xs font-semibold text-foreground">
                              {c.phone_e164}
                            </span>
                            <button
                              onClick={() => copyToClipboard(c.phone_e164, c.id)}
                              className="text-muted-foreground hover:text-foreground transition-colors p-1 rounded"
                              title="Copy E.164 phone"
                            >
                              {copiedPhoneId === c.id ? (
                                <Check className="w-3 h-3 text-emerald-500" />
                              ) : (
                                <Copy className="w-3 h-3" />
                              )}
                            </button>
                            <a
                              href={`https://wa.me/${waNumber}`}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="text-emerald-600 hover:text-emerald-700 dark:text-emerald-400 p-1 rounded"
                              title="Open WhatsApp chat"
                            >
                              <MessageCircle className="w-3.5 h-3.5" />
                            </a>
                          </div>
                          {c.whatsapp_opt_in ? (
                            <span className="text-[10px] text-emerald-600 dark:text-emerald-400 font-medium flex items-center gap-1 mt-0.5">
                              <CheckCircle2 className="w-2.5 h-2.5" /> WhatsApp Notifications On
                            </span>
                          ) : (
                            <span className="text-[10px] text-muted-foreground font-medium flex items-center gap-1 mt-0.5">
                              <XCircle className="w-2.5 h-2.5" /> WhatsApp Disabled
                            </span>
                          )}
                        </td>

                        {/* Preferred Branch & Stylist */}
                        <td className="py-3.5 px-4">
                          <div className="space-y-0.5">
                            <div className="flex items-center gap-1.5 text-xs text-foreground font-medium">
                              <Building2 className="w-3 h-3 text-muted-foreground shrink-0" />
                              {c.preferred_branch_name || "Any Branch"}
                            </div>
                            <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
                              <User className="w-3 h-3 text-muted-foreground shrink-0" />
                              {c.preferred_staff_name || "No preferred stylist"}
                            </div>
                          </div>
                        </td>

                        {/* Sensitivities */}
                        <td className="py-3.5 px-4">
                          {c.is_sensitive ? (
                            <div className="flex flex-col gap-1 items-start">
                              <Badge
                                variant="outline"
                                className="bg-rose-50 text-rose-700 border-rose-200 dark:bg-rose-950/50 dark:text-rose-300 dark:border-rose-900 gap-1 text-[10px] font-bold"
                              >
                                <AlertTriangle className="w-2.5 h-2.5" />
                                Scalp / Chemical Alert
                              </Badge>
                              {c.allergies_summary && (
                                <span className="text-[10px] text-muted-foreground line-clamp-1 max-w-[180px]">
                                  {c.allergies_summary}
                                </span>
                              )}
                            </div>
                          ) : (
                            <span className="text-[11px] text-muted-foreground/70">
                              No sensitivities
                            </span>
                          )}
                        </td>

                        {/* Regulatory Consent */}
                        <td className="py-3.5 px-4">
                          <div className="flex flex-col gap-1 items-start">
                            {c.marketing_opt_in ? (
                              <Badge className="bg-emerald-100 text-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300 border-emerald-300 text-[10px] font-bold">
                                Marketing Opted-In
                              </Badge>
                            ) : (
                              <Badge variant="outline" className="text-muted-foreground text-[10px]">
                                Promo Opt-Out
                              </Badge>
                            )}
                          </div>
                        </td>

                        {/* Visits */}
                        <td className="py-3.5 px-4 text-muted-foreground text-xs">
                          <div className="space-y-0.5">
                            <div>Last: {formatDate(c.last_visit_at)}</div>
                            <div className="text-[10px] text-muted-foreground/60">
                              Joined: {formatDate(c.created_at)}
                            </div>
                          </div>
                        </td>

                        {/* Actions */}
                        <td className="py-3.5 px-4 text-right" onClick={(e) => e.stopPropagation()}>
                          <div className="flex items-center justify-end gap-1.5">
                            <Button
                              variant="outline"
                              size="sm"
                              onClick={() => openCustomerDetail(c.id, "profile")}
                              className="h-7 px-2 text-xs"
                            >
                              <Edit3 className="w-3 h-3 mr-1" />
                              View & Edit
                            </Button>
                            <Button
                              variant="outline"
                              size="sm"
                              onClick={() => openCustomerDetail(c.id, "notes")}
                              className="h-7 px-2 text-xs"
                              title="Consultation notes"
                            >
                              <FileText className="w-3 h-3" />
                            </Button>
                            {canWrite && (
                              <Button
                                variant="outline"
                                size="sm"
                                onClick={() => setCustomerToDelete(c)}
                                className="h-7 px-2 text-rose-600 hover:text-rose-700 hover:bg-rose-50 dark:hover:bg-rose-950/50"
                                title="Archive client profile"
                              >
                                <Trash2 className="w-3 h-3" />
                              </Button>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      {/* ======================================================================== */}
      {/* FAST PHONE LOOKUP MODAL (RECEPTION DESK & BOT) */}
      {/* ======================================================================== */}
      <Dialog
        isOpen={isLookupOpen}
        onClose={() => setIsLookupOpen(false)}
        title="Quick Reception Desk Phone Lookup"
        description="Instantly lookup client by phone number to inspect scalp sensitivities and visit records before booking."
        className="max-w-md"
      >
        <form onSubmit={handlePhoneLookup} className="space-y-4">
          <div className="space-y-1.5">
            <label className="text-xs font-bold text-foreground">Phone Number</label>
            <div className="flex gap-2">
              <Input
                placeholder="e.g. 9830012345 or +919830012345"
                value={lookupPhone}
                onChange={(e) => setLookupPhone(e.target.value)}
                className="text-xs font-mono"
                autoFocus
              />
              <Button type="submit" size="sm" isLoading={isLookingUp} className="shrink-0 text-xs">
                Lookup
              </Button>
            </div>
            <p className="text-[11px] text-muted-foreground">
              Normalizes automatically to E.164.
            </p>
          </div>

          {/* Lookup Results Display */}
          {lookupResult !== undefined && (
            <div className="pt-2 border-t border-border">
              {lookupResult === null ? (
                <div className="p-4 rounded-xl border border-dashed border-border bg-muted/30 text-center space-y-2">
                  <p className="text-xs font-semibold text-foreground">No client found with this phone number</p>
                  <p className="text-[11px] text-muted-foreground">
                    Would you like to enroll this client as a new profile?
                  </p>
                  {canWrite && (
                    <Button
                      size="sm"
                      onClick={() => {
                        setIsLookupOpen(false);
                        setCreateForm({
                          ...createForm,
                          phone_e164: lookupPhone,
                        });
                        setIsCreateOpen(true);
                      }}
                      className="text-xs gap-1"
                    >
                      <Plus className="w-3 h-3" /> Register with this Phone
                    </Button>
                  )}
                </div>
              ) : (
                <div className="p-4 rounded-xl border border-border bg-card space-y-3">
                  <div className="flex items-start justify-between">
                    <div>
                      <h4 className="text-sm font-bold text-foreground">{lookupResult.full_name}</h4>
                      <p className="font-mono text-xs text-muted-foreground">{lookupResult.phone_e164}</p>
                    </div>
                    {lookupResult.is_sensitive && (
                      <Badge variant="outline" className="bg-rose-50 text-rose-700 border-rose-300 text-[10px]">
                        <AlertTriangle className="w-2.5 h-2.5 mr-1" /> Sensitive
                      </Badge>
                    )}
                  </div>

                  <div className="text-xs space-y-1 text-muted-foreground">
                    <p>Last visit: {formatDate(lookupResult.last_visit_at)}</p>
                  </div>

                  <div className="pt-2 flex justify-end gap-2">
                    <Button
                      size="sm"
                      onClick={() => {
                        setIsLookupOpen(false);
                        openCustomerDetail(lookupResult.id, "profile");
                      }}
                      className="text-xs w-full"
                    >
                      Open Full Profile & History
                    </Button>
                  </div>
                </div>
              )}
            </div>
          )}
        </form>
      </Dialog>

      {/* ======================================================================== */}
      {/* NEW CUSTOMER MODAL */}
      {/* ======================================================================== */}
      <Dialog
        isOpen={isCreateOpen}
        onClose={() => setIsCreateOpen(false)}
        title="Enroll New Salon Client"
        description="Creates an organization-level client profile with duplicate phone prevention and regulatory consent tracking."
        className="max-w-2xl"
      >
        <form onSubmit={handleCreateCustomer} className="space-y-4">
          {/* Section: Primary Identity */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="space-y-1">
              <label className="text-xs font-bold text-foreground">
                Full Name <span className="text-rose-500">*</span>
              </label>
              <Input
                placeholder="e.g. Devika Mukherjee"
                value={createForm.full_name}
                onChange={(e) => setCreateForm({ ...createForm, full_name: e.target.value })}
                required
                className="text-xs"
              />
            </div>

            <div className="space-y-1">
              <label className="text-xs font-bold text-foreground">
                Phone Number (E.164) <span className="text-rose-500">*</span>
              </label>
              <Input
                placeholder="e.g. +919830012345 or 10 digits"
                value={createForm.phone_e164}
                onChange={(e) => setCreateForm({ ...createForm, phone_e164: e.target.value })}
                required
                className="text-xs font-mono"
              />
              <p className="text-[10px] text-muted-foreground">
                10-digit Indian numbers auto-prefix with +91.
              </p>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div className="space-y-1">
              <label className="text-xs font-bold text-foreground">Email Address</label>
              <Input
                type="email"
                placeholder="client@example.com"
                value={createForm.email}
                onChange={(e) => setCreateForm({ ...createForm, email: e.target.value })}
                className="text-xs"
              />
            </div>

            <div className="space-y-1">
              <label className="text-xs font-bold text-foreground">Gender</label>
              <select
                value={createForm.gender}
                onChange={(e) => setCreateForm({ ...createForm, gender: e.target.value as any })}
                className="w-full h-9 px-3 rounded-xl border border-input bg-background text-foreground text-xs"
              >
                <option value="female">Female</option>
                <option value="male">Male</option>
                <option value="non_binary">Non-binary</option>
                <option value="prefer_not_to_say">Undisclosed</option>
              </select>
            </div>

            <div className="space-y-1">
              <label className="text-xs font-bold text-foreground">Date of Birth</label>
              <Input
                type="date"
                value={createForm.date_of_birth}
                onChange={(e) => setCreateForm({ ...createForm, date_of_birth: e.target.value })}
                className="text-xs"
              />
              <p className="text-[10px] text-muted-foreground">
                Exclusively for birthday greetings.
              </p>
            </div>
          </div>

          {/* Section: Salon Attribution */}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-2 border-t border-border">
            <div className="space-y-1">
              <label className="text-xs font-bold text-foreground">Acquisition Source</label>
              <select
                value={createForm.source}
                onChange={(e) => setCreateForm({ ...createForm, source: e.target.value })}
                className="w-full h-9 px-3 rounded-xl border border-input bg-background text-foreground text-xs"
              >
                <option value="walk_in">Walk-in</option>
                <option value="web">Online Website</option>
                <option value="whatsapp">WhatsApp Receptionist</option>
                <option value="referral">Client Referral</option>
                <option value="import">Imported Contact</option>
              </select>
            </div>

            <div className="space-y-1">
              <label className="text-xs font-bold text-foreground">Preferred Branch</label>
              <select
                value={createForm.preferred_branch_id}
                onChange={(e) => setCreateForm({ ...createForm, preferred_branch_id: e.target.value })}
                className="w-full h-9 px-3 rounded-xl border border-input bg-background text-foreground text-xs"
              >
                <option value="">No branch preference</option>
                {branches.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.name}
                  </option>
                ))}
              </select>
            </div>

            <div className="space-y-1">
              <label className="text-xs font-bold text-foreground">Preferred Stylist</label>
              <select
                value={createForm.preferred_staff_id}
                onChange={(e) => setCreateForm({ ...createForm, preferred_staff_id: e.target.value })}
                className="w-full h-9 px-3 rounded-xl border border-input bg-background text-foreground text-xs"
              >
                <option value="">No stylist preference</option>
                {staffList.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.display_name} ({s.designation})
                  </option>
                ))}
              </select>
            </div>
          </div>

          {/* Section: Regulatory Consents & WhatsApp */}
          <div className="p-3 rounded-xl border border-border bg-muted/20 space-y-2">
            <h4 className="text-xs font-bold text-foreground flex items-center gap-1.5">
              <ShieldCheck className="w-3.5 h-3.5 text-primary" />
              Communication & Privacy Consents
            </h4>
            <div className="space-y-2 pt-1">
              <label className="flex items-center gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={createForm.whatsapp_opt_in}
                  onChange={(e) => setCreateForm({ ...createForm, whatsapp_opt_in: e.target.checked })}
                  className="rounded text-primary focus:ring-primary h-4 w-4"
                />
                <span className="text-xs text-foreground font-medium">
                  Transactional WhatsApp Consent (Booking confirmations, reminders & receipts)
                </span>
              </label>

              <label className="flex items-center gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={createForm.marketing_opt_in}
                  onChange={(e) => setCreateForm({ ...createForm, marketing_opt_in: e.target.checked })}
                  className="rounded text-primary focus:ring-primary h-4 w-4"
                />
                <span className="text-xs text-foreground font-medium">
                  Promotional Campaigns & VIP Offers Consent (Timestamped audit log)
                </span>
              </label>
            </div>
          </div>

          {/* Section: Sensitivities & Allergies */}
          <div className="p-3 rounded-xl border border-rose-200/60 dark:border-rose-900/40 bg-rose-50/30 dark:bg-rose-950/20 space-y-2">
            <div className="flex items-center justify-between">
              <label className="flex items-center gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={createForm.is_sensitive}
                  onChange={(e) => setCreateForm({ ...createForm, is_sensitive: e.target.checked })}
                  className="rounded text-rose-600 focus:ring-rose-500 h-4 w-4"
                />
                <span className="text-xs text-rose-900 dark:text-rose-200 font-bold flex items-center gap-1">
                  <AlertTriangle className="w-3.5 h-3.5 text-rose-600" />
                  Flag Scalp, Chemical or Cosmetic Sensitivity
                </span>
              </label>
            </div>

            {createForm.is_sensitive && (
              <div className="space-y-1 pt-1">
                <textarea
                  placeholder="e.g. Ammonia bleach allergy, PPD sensitive, latex allergy..."
                  value={createForm.allergies_sensitivities}
                  onChange={(e) => setCreateForm({ ...createForm, allergies_sensitivities: e.target.value })}
                  className="w-full text-xs p-2 rounded-lg border border-rose-200 dark:border-rose-900 bg-background resize-none h-16"
                />
              </div>
            )}
          </div>

          {/* Initial Consultation Note */}
          <div className="space-y-1">
            <label className="text-xs font-bold text-foreground">
              Initial Consultation Note (Optional)
            </label>
            <textarea
              placeholder="Record initial hair texture, skin tone, or styling preferences..."
              value={createForm.initial_note}
              onChange={(e) => setCreateForm({ ...createForm, initial_note: e.target.value })}
              className="w-full text-xs p-2 rounded-lg border border-input bg-background resize-none h-14"
            />
          </div>

          <div className="flex items-center justify-end gap-2 pt-3 border-t border-border">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setIsCreateOpen(false)}
              disabled={isSubmittingCreate}
            >
              Cancel
            </Button>
            <Button type="submit" size="sm" isLoading={isSubmittingCreate}>
              Register Client
            </Button>
          </div>
        </form>
      </Dialog>

      {/* ======================================================================== */}
      {/* CUSTOMER PROFILE & DETAIL DRAWER / DIALOG */}
      {/* ======================================================================== */}
      <Dialog
        isOpen={isDetailOpen}
        onClose={() => setIsDetailOpen(false)}
        className="max-w-3xl"
        title={
          selectedCustomer ? (
            <div className="flex items-center gap-3">
              <div className="w-9 h-9 rounded-full bg-primary/10 text-primary flex items-center justify-center font-bold text-xs uppercase shrink-0">
                {selectedCustomer.full_name.slice(0, 2)}
              </div>
              <div>
                <h3 className="text-base font-bold text-foreground">{selectedCustomer.full_name}</h3>
                <p className="font-mono text-xs text-muted-foreground">{selectedCustomer.phone_e164}</p>
              </div>
            </div>
          ) : (
            "Client Profile"
          )
        }
      >
        {isLoadingDetail || !selectedCustomer ? (
          <div className="py-8 space-y-4">
            <Skeleton className="h-8 w-full" />
            <Skeleton className="h-40 w-full" />
          </div>
        ) : (
          <div className="space-y-4">
            {/* Sensitivity Banner Alert if active */}
            {selectedCustomer.is_sensitive && (
              <div className="p-3 rounded-xl border border-rose-300 dark:border-rose-900 bg-rose-50 dark:bg-rose-950/40 flex items-start gap-3">
                <AlertTriangle className="w-5 h-5 text-rose-600 dark:text-rose-400 shrink-0 mt-0.5" />
                <div className="text-xs space-y-0.5">
                  <h5 className="font-bold text-rose-900 dark:text-rose-200">
                    Stylist Safety Precaution: Chemical & Scalp Sensitivity
                  </h5>
                  <p className="text-rose-700 dark:text-rose-300">
                    {selectedCustomer.preferences?.allergies_sensitivities ||
                      selectedCustomer.allergies_summary ||
                      "Client has flagged chemical or skin allergies. Perform a patch test before color or chemical treatments."}
                  </p>
                </div>
              </div>
            )}

            {/* Tabs Header */}
            <div className="flex border-b border-border text-xs gap-1">
              <button
                onClick={() => setActiveDetailTab("profile")}
                className={`py-2 px-3 font-semibold border-b-2 transition-all flex items-center gap-1.5 ${
                  activeDetailTab === "profile"
                    ? "border-primary text-primary"
                    : "border-transparent text-muted-foreground hover:text-foreground"
                }`}
              >
                <User className="w-3.5 h-3.5" />
                Profile & Contact
              </button>
              <button
                onClick={() => setActiveDetailTab("preferences")}
                className={`py-2 px-3 font-semibold border-b-2 transition-all flex items-center gap-1.5 ${
                  activeDetailTab === "preferences"
                    ? "border-primary text-primary"
                    : "border-transparent text-muted-foreground hover:text-foreground"
                }`}
              >
                <Heart className="w-3.5 h-3.5" />
                Treatment Preferences
              </button>
              <button
                onClick={() => setActiveDetailTab("consent")}
                className={`py-2 px-3 font-semibold border-b-2 transition-all flex items-center gap-1.5 ${
                  activeDetailTab === "consent"
                    ? "border-primary text-primary"
                    : "border-transparent text-muted-foreground hover:text-foreground"
                }`}
              >
                <ShieldCheck className="w-3.5 h-3.5" />
                Consent & Privacy
              </button>
              <button
                onClick={() => setActiveDetailTab("notes")}
                className={`py-2 px-3 font-semibold border-b-2 transition-all flex items-center gap-1.5 ${
                  activeDetailTab === "notes"
                    ? "border-primary text-primary"
                    : "border-transparent text-muted-foreground hover:text-foreground"
                }`}
              >
                <FileText className="w-3.5 h-3.5" />
                Consultation Notes ({selectedCustomer.notes.length})
              </button>
              <button
                onClick={() => setActiveDetailTab("rewards")}
                className={`py-2 px-3 font-semibold border-b-2 transition-all flex items-center gap-1.5 ${
                  activeDetailTab === "rewards"
                    ? "border-primary text-primary"
                    : "border-transparent text-muted-foreground hover:text-foreground"
                }`}
              >
                <Award className="w-3.5 h-3.5" />
                Loyalty, Plans & Referrals
              </button>
            </div>

            {/* TAB 1: PROFILE & CONTACT */}
            {activeDetailTab === "profile" && (
              <form onSubmit={handleUpdateProfile} className="space-y-4">
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div className="space-y-1">
                    <label className="text-xs font-bold text-foreground">Full Name</label>
                    <Input
                      value={editProfileForm.full_name}
                      onChange={(e) => setEditProfileForm({ ...editProfileForm, full_name: e.target.value })}
                      required
                      className="text-xs"
                      disabled={!canWrite}
                    />
                  </div>
                  <div className="space-y-1">
                    <label className="text-xs font-bold text-foreground">Phone Number (E.164)</label>
                    <Input
                      value={editProfileForm.phone_e164}
                      onChange={(e) => setEditProfileForm({ ...editProfileForm, phone_e164: e.target.value })}
                      required
                      className="text-xs font-mono"
                      disabled={!canWrite}
                    />
                  </div>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                  <div className="space-y-1">
                    <label className="text-xs font-bold text-foreground">Email</label>
                    <Input
                      type="email"
                      value={editProfileForm.email}
                      onChange={(e) => setEditProfileForm({ ...editProfileForm, email: e.target.value })}
                      className="text-xs"
                      disabled={!canWrite}
                    />
                  </div>
                  <div className="space-y-1">
                    <label className="text-xs font-bold text-foreground">Gender</label>
                    <select
                      value={editProfileForm.gender}
                      onChange={(e) => setEditProfileForm({ ...editProfileForm, gender: e.target.value })}
                      className="w-full h-9 px-3 rounded-xl border border-input bg-background text-foreground text-xs"
                      disabled={!canWrite}
                    >
                      <option value="">Not Specified</option>
                      <option value="female">Female</option>
                      <option value="male">Male</option>
                      <option value="non_binary">Non-binary</option>
                      <option value="prefer_not_to_say">Undisclosed</option>
                    </select>
                  </div>
                  <div className="space-y-1">
                    <label className="text-xs font-bold text-foreground">Date of Birth</label>
                    <Input
                      type="date"
                      value={editProfileForm.date_of_birth}
                      onChange={(e) => setEditProfileForm({ ...editProfileForm, date_of_birth: e.target.value })}
                      className="text-xs"
                      disabled={!canWrite}
                    />
                  </div>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-2 border-t border-border">
                  <div className="space-y-1">
                    <label className="text-xs font-bold text-foreground">Preferred Branch</label>
                    <select
                      value={editProfileForm.preferred_branch_id}
                      onChange={(e) => setEditProfileForm({ ...editProfileForm, preferred_branch_id: e.target.value })}
                      className="w-full h-9 px-3 rounded-xl border border-input bg-background text-foreground text-xs"
                      disabled={!canWrite}
                    >
                      <option value="">Any Branch</option>
                      {branches.map((b) => (
                        <option key={b.id} value={b.id}>
                          {b.name}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="space-y-1">
                    <label className="text-xs font-bold text-foreground">Preferred Stylist</label>
                    <select
                      value={editProfileForm.preferred_staff_id}
                      onChange={(e) => setEditProfileForm({ ...editProfileForm, preferred_staff_id: e.target.value })}
                      className="w-full h-9 px-3 rounded-xl border border-input bg-background text-foreground text-xs"
                      disabled={!canWrite}
                    >
                      <option value="">No preference</option>
                      {staffList.map((s) => (
                        <option key={s.id} value={s.id}>
                          {s.display_name} ({s.designation})
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                {canWrite && (
                  <div className="flex items-center justify-end gap-2 pt-3 border-t border-border">
                    <Button type="submit" size="sm" isLoading={isSubmittingEdit}>
                      Save Changes
                    </Button>
                  </div>
                )}
              </form>
            )}

            {/* TAB 2: PREFERENCES & ALLERGIES */}
            {activeDetailTab === "preferences" && (
              <form onSubmit={handleUpdatePreferences} className="space-y-4">
                <div className="p-3 rounded-xl border border-rose-200 dark:border-rose-900 bg-rose-50/40 dark:bg-rose-950/20 space-y-3">
                  <label className="flex items-center gap-2 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={editPrefForm.is_sensitive}
                      onChange={(e) => setEditPrefForm({ ...editPrefForm, is_sensitive: e.target.checked })}
                      className="rounded text-rose-600 focus:ring-rose-500 h-4 w-4"
                      disabled={!canWrite}
                    />
                    <span className="text-xs font-bold text-rose-900 dark:text-rose-200">
                      Chemical or Scalp Sensitivity Warning Flag
                    </span>
                  </label>

                  <div className="space-y-1">
                    <label className="text-xs font-semibold text-foreground">
                      Allergies & Sensitivities Details
                    </label>
                    <textarea
                      placeholder="e.g. Ammonia bleach sensitivity, PPD allergy, gluten sensitive shampoo only..."
                      value={editPrefForm.allergies_sensitivities}
                      onChange={(e) =>
                        setEditPrefForm({ ...editPrefForm, allergies_sensitivities: e.target.value })
                      }
                      className="w-full text-xs p-2.5 rounded-lg border border-input bg-background resize-none h-20"
                      disabled={!canWrite}
                    />
                  </div>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div className="space-y-1">
                    <label className="text-xs font-bold text-foreground">Preferred Time of Day</label>
                    <select
                      value={editPrefForm.preferred_time_of_day}
                      onChange={(e) =>
                        setEditPrefForm({ ...editPrefForm, preferred_time_of_day: e.target.value })
                      }
                      className="w-full h-9 px-3 rounded-xl border border-input bg-background text-foreground text-xs"
                      disabled={!canWrite}
                    >
                      <option value="morning">Morning (10:00 AM - 1:00 PM)</option>
                      <option value="afternoon">Afternoon (1:00 PM - 5:00 PM)</option>
                      <option value="evening">Evening (5:00 PM - 8:30 PM)</option>
                      <option value="weekend">Weekends Only</option>
                    </select>
                  </div>

                  <div className="space-y-1">
                    <label className="text-xs font-bold text-foreground">Preferred Channel</label>
                    <select
                      value={editPrefForm.communication_channel}
                      onChange={(e) =>
                        setEditPrefForm({ ...editPrefForm, communication_channel: e.target.value as any })
                      }
                      className="w-full h-9 px-3 rounded-xl border border-input bg-background text-foreground text-xs"
                      disabled={!canWrite}
                    >
                      <option value="whatsapp">WhatsApp</option>
                      <option value="sms">SMS</option>
                      <option value="email">Email</option>
                      <option value="phone">Direct Phone Call</option>
                    </select>
                  </div>
                </div>

                <div className="p-3 rounded-xl border border-border bg-muted/20">
                  <label className="flex items-center gap-2 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={editPrefForm.quiet_hours}
                      onChange={(e) => setEditPrefForm({ ...editPrefForm, quiet_hours: e.target.checked })}
                      className="rounded text-primary focus:ring-primary h-4 w-4"
                      disabled={!canWrite}
                    />
                    <div>
                      <span className="text-xs font-bold text-foreground flex items-center gap-1.5">
                        <VolumeX className="w-3.5 h-3.5 text-primary" /> Silent / Relaxing Session Request
                      </span>
                      <p className="text-[11px] text-muted-foreground">
                        Stylists will keep conversation to essential consultation queries only.
                      </p>
                    </div>
                  </label>
                </div>

                {canWrite && (
                  <div className="flex items-center justify-end gap-2 pt-3 border-t border-border">
                    <Button type="submit" size="sm" isLoading={isSubmittingPref}>
                      Save Preferences
                    </Button>
                  </div>
                )}
              </form>
            )}

            {/* TAB 3: REGULATORY CONSENT & AUDIT */}
            {activeDetailTab === "consent" && (
              <div className="space-y-4 text-xs">
                <div className="p-4 rounded-xl border border-border bg-card space-y-3">
                  <h4 className="font-bold text-foreground text-sm flex items-center gap-2">
                    <ShieldCheck className="w-4 h-4 text-emerald-500" />
                    Regulatory Consent Audit Trail
                  </h4>
                  <p className="text-muted-foreground text-xs">
                    In compliance with telecommunication and consumer protection standards, consent transitions are timestamped and preserved.
                  </p>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-2">
                    <div className="p-3 rounded-lg border border-border bg-muted/20 space-y-1">
                      <span className="text-[11px] font-semibold text-muted-foreground uppercase">
                        Marketing Promotional Consent
                      </span>
                      <div className="flex items-center gap-2 mt-1">
                        {selectedCustomer.marketing_opt_in ? (
                          <Badge className="bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300">
                            Opted In
                          </Badge>
                        ) : (
                          <Badge variant="outline" className="text-muted-foreground">
                            Opted Out
                          </Badge>
                        )}
                      </div>
                      <p className="text-[11px] text-muted-foreground mt-1">
                        Opt-in timestamp: {formatDateTime(selectedCustomer.marketing_opt_in_at)}
                      </p>
                      {selectedCustomer.marketing_opt_out_at && (
                        <p className="text-[11px] text-rose-600 dark:text-rose-400">
                          Opt-out timestamp: {formatDateTime(selectedCustomer.marketing_opt_out_at)}
                        </p>
                      )}
                    </div>

                    <div className="p-3 rounded-lg border border-border bg-muted/20 space-y-1">
                      <span className="text-[11px] font-semibold text-muted-foreground uppercase">
                        Transactional WhatsApp Consent
                      </span>
                      <div className="flex items-center gap-2 mt-1">
                        {selectedCustomer.whatsapp_opt_in ? (
                          <Badge className="bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300">
                            Active
                          </Badge>
                        ) : (
                          <Badge variant="outline" className="text-muted-foreground">
                            Disabled
                          </Badge>
                        )}
                      </div>
                      <p className="text-[11px] text-muted-foreground mt-1">
                        Used for appointment confirmations, invoices, and stylist reminders.
                      </p>
                    </div>
                  </div>
                </div>

                <div className="p-3 rounded-xl border border-border bg-muted/20 text-muted-foreground space-y-1 text-[11px]">
                  <p className="font-semibold text-foreground">Data Minimization Policy:</p>
                  <p>
                    Salon360 strictly prohibits collecting Aadhaar, PAN, banking PINs, or national identity documents on client records. Only minimal contact and treatment history necessary for salon service delivery is retained.
                  </p>
                </div>
              </div>
            )}

            {/* TAB 4: CONSULTATION & STYLIST NOTES */}
            {activeDetailTab === "notes" && (
              <div className="space-y-4">
                {/* Add Note Form */}
                {canWrite && (
                  <form onSubmit={handleAddNote} className="p-3.5 rounded-xl border border-border bg-card space-y-3">
                    <h5 className="font-bold text-xs text-foreground flex items-center gap-1.5">
                      <FileText className="w-3.5 h-3.5 text-primary" />
                      Record Consultation or Color Formula Note
                    </h5>

                    <textarea
                      placeholder="e.g. Formula: L'Oréal Majirel 7.1 + 20 vol on roots. Client prefers warm water rinse only."
                      value={newNoteForm.note}
                      onChange={(e) => setNewNoteForm({ ...newNoteForm, note: e.target.value })}
                      required
                      className="w-full text-xs p-2.5 rounded-lg border border-input bg-background resize-none h-20"
                    />

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                      <div className="space-y-1">
                        <label className="text-[11px] font-semibold text-foreground">Recording Branch</label>
                        <select
                          value={newNoteForm.branch_id}
                          onChange={(e) => setNewNoteForm({ ...newNoteForm, branch_id: e.target.value })}
                          className="w-full h-8 px-2.5 rounded-lg border border-input bg-background text-foreground text-xs"
                        >
                          {branches.map((b) => (
                            <option key={b.id} value={b.id}>
                              {b.name}
                            </option>
                          ))}
                        </select>
                      </div>

                      <div className="space-y-1">
                        <label className="text-[11px] font-semibold text-foreground">Visibility Scope</label>
                        <select
                          value={newNoteForm.visibility}
                          onChange={(e) =>
                            setNewNoteForm({ ...newNoteForm, visibility: e.target.value as "branch" | "org" })
                          }
                          className="w-full h-8 px-2.5 rounded-lg border border-input bg-background text-foreground text-xs"
                        >
                          <option value="branch">Branch Only (Private to this salon)</option>
                          <option value="org">Organization-wide (Visible across all branches)</option>
                        </select>
                      </div>
                    </div>

                    <div className="flex justify-end pt-1">
                      <Button type="submit" size="sm" isLoading={isSubmittingNote} className="text-xs">
                        Save Note
                      </Button>
                    </div>
                  </form>
                )}

                {/* Notes History List */}
                <div className="space-y-2">
                  <h5 className="text-xs font-bold text-foreground">Past Consultation Notes</h5>
                  {selectedCustomer.notes.length === 0 ? (
                    <div className="p-6 text-center border border-dashed border-border rounded-xl bg-muted/20">
                      <p className="text-xs text-muted-foreground">
                        No treatment or consultation notes recorded yet for this client.
                      </p>
                    </div>
                  ) : (
                    selectedCustomer.notes.map((n) => (
                      <div key={n.id} className="p-3 rounded-xl border border-border bg-card space-y-1.5 text-xs">
                        <div className="flex items-center justify-between text-muted-foreground text-[11px]">
                          <span className="font-semibold text-foreground">
                            {n.author_name || "Salon Stylist"} • {n.branch_name || "Salon Branch"}
                          </span>
                          <div className="flex items-center gap-2">
                            <Badge
                              variant="outline"
                              className={
                                n.visibility === "org"
                                  ? "border-primary/40 text-primary text-[10px]"
                                  : "text-muted-foreground text-[10px]"
                              }
                            >
                              {n.visibility === "org" ? "Org-wide" : "Branch-only"}
                            </Badge>
                            <span>{formatDateTime(n.created_at)}</span>
                          </div>
                        </div>
                        <p className="text-foreground whitespace-pre-wrap leading-relaxed">{n.note}</p>
                      </div>
                    ))
                  )}
                </div>
              </div>
            )}

            {/* TAB 5: LOYALTY, MEMBERSHIPS, PACKAGES & REFERRALS */}
            {activeDetailTab === "rewards" && (
              <div className="space-y-4 text-xs">
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div className="p-3.5 rounded-xl border border-border bg-muted/30">
                    <p className="text-[11px] text-muted-foreground">Loyalty Balance & Tier</p>
                    <p className="text-lg font-bold text-foreground">
                      {custRewardsSummary?.loyalty?.points_balance ?? 0} pts{" "}
                      <span className="text-xs font-medium text-muted-foreground">
                        (₹{custRewardsSummary?.loyalty?.estimated_monetary_value ?? "0.00"})
                      </span>
                    </p>
                    <p className="text-[11px] text-primary font-semibold capitalize mt-0.5">
                      Tier: {custRewardsSummary?.loyalty?.tier ?? "standard"}
                    </p>
                  </div>
                  <div className="p-3.5 rounded-xl border border-border bg-muted/30">
                    <p className="text-[11px] text-muted-foreground">Referral Code & Wallet Rewards</p>
                    <p className="text-base font-bold tracking-wider text-primary">
                      {custRewardsSummary?.referrals?.referral_code || "Generating..."}
                    </p>
                    <p className="text-[11px] text-muted-foreground mt-0.5">
                      Rewarded: {custRewardsSummary?.referrals?.rewarded_count ?? 0} • Earned: ₹
                      {custRewardsSummary?.referrals?.total_wallet_rewards_earned ?? "0.00"}
                    </p>
                  </div>
                </div>

                <div className="p-3.5 rounded-xl border border-border space-y-2">
                  <p className="font-semibold text-foreground">Memberships ({custRewardsSummary?.memberships?.length ?? 0})</p>
                  {!custRewardsSummary?.memberships?.length ? (
                    <p className="text-muted-foreground">No active or past memberships.</p>
                  ) : (
                    custRewardsSummary.memberships.map((m: any) => (
                      <div key={m.id} className="flex items-center justify-between text-[11px] py-1 border-b last:border-0 border-border">
                        <span className="font-medium text-foreground">
                          {m.plan_name} ({m.discount_percent}% off)
                        </span>
                        <span className="text-muted-foreground">
                          {m.status} • ends {new Date(m.ends_at).toLocaleDateString()}
                        </span>
                      </div>
                    ))
                  )}
                </div>

                <div className="p-3.5 rounded-xl border border-border space-y-2">
                  <p className="font-semibold text-foreground">Prepaid Packages ({custRewardsSummary?.packages?.length ?? 0})</p>
                  {!custRewardsSummary?.packages?.length ? (
                    <p className="text-muted-foreground">No prepaid packages purchased.</p>
                  ) : (
                    custRewardsSummary.packages.map((p: any) => (
                      <div key={p.id} className="flex items-center justify-between text-[11px] py-1 border-b last:border-0 border-border">
                        <span className="font-medium text-foreground">
                          {p.plan_name} ({p.sessions_remaining}/{p.sessions_total} sessions left)
                        </span>
                        <span className="text-muted-foreground">
                          {p.status} • exp {new Date(p.expires_at).toLocaleDateString()}
                        </span>
                      </div>
                    ))
                  )}
                </div>
              </div>
            )}
          </div>
        )}
      </Dialog>

      {/* ======================================================================== */}
      {/* ARCHIVE / SOFT DELETE CONFIRMATION DIALOG */}
      {/* ======================================================================== */}
      <ConfirmDialog
        isOpen={!!customerToDelete}
        onClose={() => setCustomerToDelete(null)}
        onConfirm={handleDeleteCustomer}
        title="Archive Client Profile"
        description={`Are you sure you want to archive ${customerToDelete?.full_name}? Historic appointments, past invoices, and financial records will remain completely intact.`}
        confirmText="Archive Client"
        cancelText="Cancel"
        variant="destructive"
        isLoading={isDeleting}
      />
    </div>
  );
}
