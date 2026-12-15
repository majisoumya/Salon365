"use client";

import React, { useEffect, useState, useMemo, useCallback } from "react";
import { useAuth } from "@/lib/auth-context";
import { useBranch } from "@/lib/branch-context";
import { useToast } from "@/components/ui/toast";
import {
  Scissors,
  Sparkles,
  Smile,
  Heart,
  Crown,
  Plus,
  Search,
  Clock,
  IndianRupee,
  AlertCircle,
  CheckCircle2,
  Trash2,
  Edit3,
  Layers,
  Settings2,
  ExternalLink,
  ShieldAlert,
  Eye,
  RefreshCw,
  SlidersHorizontal,
  Info,
  Calendar,
  Image as ImageIcon,
  Zap,
  Percent,
  Tag,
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
interface ServiceCategory {
  id: string;
  organization_id: string;
  name: string;
  description?: string | null;
  icon: string;
  sort_order: number;
  is_active: boolean;
  services_count: number;
}

interface ServiceItem {
  id: string;
  organization_id: string;
  category_id?: string | null;
  category_name?: string | null;
  name: string;
  description?: string | null;
  default_duration_min: number;
  default_price: string;
  image_urls: string[];
  is_active: boolean;
  requires_patch_test: boolean;
  repeat_interval_days?: number | null;
  sort_order: number;
  branches_count: number;
}

interface BranchServiceItem {
  id: string;
  branch_id: string;
  service_id: string;
  service_name: string;
  category_id?: string | null;
  category_name?: string | null;
  duration_min: number;
  buffer_before_min: number;
  buffer_after_min: number;
  base_price: string;
  advance_type: "none" | "percent" | "fixed";
  advance_value: string;
  is_active: boolean;
}

interface PricingRuleItem {
  id: string;
  organization_id: string;
  branch_id?: string | null;
  name: string;
  rule_type: "surge_urgent" | "off_peak_discount" | "promotional" | "custom";
  description?: string | null;
  conditions: Record<string, any>;
  adjustment_type: "percent" | "fixed";
  adjustment_value: string;
  max_adjustment?: string | null;
  priority: number;
  stackable: boolean;
  valid_from?: string | null;
  valid_to?: string | null;
  is_active: boolean;
  created_at: string;
}

const WEEKDAY_LABELS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

interface PublicCatalogCategory {
  category_id: string;
  name: string;
  icon: string;
  description?: string;
  services: {
    service_id: string;
    name: string;
    description?: string;
    duration_min: number;
    total_duration_min: number;
    base_price: string;
    advance_type: string;
    advance_value: string;
    requires_patch_test: boolean;
    image_urls: string[];
  }[];
}

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || "/api/v1";

export default function ServicesPage() {
  const { token, hasPermission, isOwner } = useAuth();
  const { activeBranch, branches, fetchWithBranch } = useBranch();
  const { showToast } = useToast();

  const canManage = isOwner || hasPermission("services.manage");

  // State
  const [activeTab, setActiveTab] = useState<"catalogue" | "pricing_rules">("catalogue");
  const [categories, setCategories] = useState<ServiceCategory[]>([]);
  const [services, setServices] = useState<ServiceItem[]>([]);
  const [branchServices, setBranchServices] = useState<Map<string, BranchServiceItem>>(new Map());
  const [pricingRules, setPricingRules] = useState<PricingRuleItem[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [searchQuery, setSearchQuery] = useState("");
  const [selectedCategoryId, setSelectedCategoryId] = useState<string>("all");
  const [statusFilter, setStatusFilter] = useState<"all" | "active" | "inactive">("all");

  // Pricing Rules Modal State
  const [ruleModalOpen, setRuleModalOpen] = useState(false);
  const [editingRule, setEditingRule] = useState<PricingRuleItem | null>(null);
  const [ruleForm, setRuleForm] = useState({
    name: "",
    rule_type: "off_peak_discount" as "off_peak_discount" | "surge_urgent" | "promotional" | "custom",
    description: "",
    scope: "branch" as "branch" | "org",
    adjustment_type: "percent" as "percent" | "fixed",
    adjustment_value: "15.00",
    max_adjustment: "",
    priority: 10,
    stackable: false,
    weekdays: [1, 2] as number[],
    window_start: "11:00",
    window_end: "15:00",
    use_time_window: true,
    max_notice_hours: "2.0",
    min_subtotal: "",
    valid_from: "",
    valid_to: "",
    is_active: true,
  });

  // Dialogs
  const [serviceModalOpen, setServiceModalOpen] = useState(false);
  const [editingService, setEditingService] = useState<ServiceItem | null>(null);
  const [branchModalOpen, setBranchModalOpen] = useState(false);
  const [configuringService, setConfiguringService] = useState<ServiceItem | null>(null);
  const [categoryModalOpen, setCategoryModalOpen] = useState(false);
  const [archiveModalOpen, setArchiveModalOpen] = useState(false);
  const [serviceToArchive, setServiceToArchive] = useState<ServiceItem | null>(null);
  const [previewModalOpen, setPreviewModalOpen] = useState(false);
  const [publicCatalog, setPublicCatalog] = useState<{
    branch_name: string;
    currency: string;
    categories: PublicCatalogCategory[];
  } | null>(null);
  const [isLoadingPreview, setIsLoadingPreview] = useState(false);

  // Form states
  const [serviceForm, setServiceForm] = useState({
    name: "",
    category_id: "",
    description: "",
    default_duration_min: 45,
    default_price: "1200.00",
    image_url: "",
    requires_patch_test: false,
    repeat_interval_days: 30,
    enable_in_all_branches: true,
    sync_branch_pricing: true,
    is_active: true,
  });

  const [branchForm, setBranchForm] = useState({
    duration_min: 45,
    buffer_before_min: 0,
    buffer_after_min: 10,
    base_price: "1200.00",
    advance_type: "none" as "none" | "percent" | "fixed",
    advance_value: "0.00",
    is_active: true,
  });

  const [categoryForm, setCategoryForm] = useState({
    name: "",
    description: "",
    icon: "Sparkles",
    sort_order: 0,
  });

  const [isSubmitting, setIsSubmitting] = useState(false);

  // Load Data
  const loadCatalogueData = useCallback(async () => {
    if (!token) return;
    setIsLoading(true);
    try {
      const rulesUrl = activeBranch
        ? `${API_BASE_URL}/pricing/rules?branch_id=${activeBranch.id}`
        : `${API_BASE_URL}/pricing/rules`;

      const [catRes, srvRes, bsRes, rulesRes] = await Promise.all([
        fetchWithBranch(`${API_BASE_URL}/service-categories`),
        fetchWithBranch(`${API_BASE_URL}/services`),
        activeBranch
          ? fetchWithBranch(`${API_BASE_URL}/branches/${activeBranch.id}/services`)
          : Promise.resolve(null),
        fetchWithBranch(rulesUrl),
      ]);

      const [catData, srvData, bsData, rulesData] = await Promise.all([
        catRes.ok ? (catRes.json() as Promise<ServiceCategory[]>) : Promise.resolve(null),
        srvRes.ok ? (srvRes.json() as Promise<ServiceItem[]>) : Promise.resolve(null),
        bsRes && bsRes.ok ? (bsRes.json() as Promise<BranchServiceItem[]>) : Promise.resolve(null),
        rulesRes.ok ? rulesRes.json() : Promise.resolve(null),
      ]);

      if (catData) setCategories(catData);
      if (srvData) setServices(srvData);
      if (bsData) {
        const map = new Map<string, BranchServiceItem>();
        bsData.forEach((bs) => map.set(bs.service_id, bs));
        setBranchServices(map);
      }
      if (rulesData) setPricingRules(rulesData);
    } catch (err) {
      showToast("Failed to load service catalogue data.", "error", "Network Error");
    } finally {
      setIsLoading(false);
    }
  }, [token, activeBranch, fetchWithBranch, showToast]);

  useEffect(() => {
    loadCatalogueData();
  }, [loadCatalogueData]);

  // Computed & Filtered
  const filteredServices = useMemo(() => {
    return services.filter((srv) => {
      // Category filter
      if (selectedCategoryId !== "all" && srv.category_id !== selectedCategoryId) {
        return false;
      }
      // Status filter
      if (statusFilter === "active" && !srv.is_active) return false;
      if (statusFilter === "inactive" && srv.is_active) return false;

      // Search query
      if (searchQuery.trim()) {
        const q = searchQuery.toLowerCase();
        const matchesName = srv.name.toLowerCase().includes(q);
        const matchesDesc = srv.description?.toLowerCase().includes(q) || false;
        const matchesCat = srv.category_name?.toLowerCase().includes(q) || false;
        if (!matchesName && !matchesDesc && !matchesCat) return false;
      }

      return true;
    });
  }, [services, selectedCategoryId, statusFilter, searchQuery]);

  // Summary Metrics
  const metrics = useMemo(() => {
    const total = services.length;
    const active = services.filter((s) => s.is_active).length;
    const branchEnrolled = activeBranch
      ? Array.from(branchServices.values()).filter((bs) => bs.is_active).length
      : 0;
    const avgDuration =
      total > 0
        ? Math.round(
            services.reduce((acc, curr) => acc + curr.default_duration_min, 0) / total
          )
        : 0;
    return { total, active, branchEnrolled, avgDuration };
  }, [services, activeBranch, branchServices]);

  // Handlers for Service Modal
  const openCreateServiceModal = () => {
    setEditingService(null);
    setServiceForm({
      name: "",
      category_id: categories.length > 0 ? categories[0].id : "",
      description: "",
      default_duration_min: 45,
      default_price: "1200.00",
      image_url: "",
      requires_patch_test: false,
      repeat_interval_days: 30,
      enable_in_all_branches: true,
      sync_branch_pricing: true,
      is_active: true,
    });
    setServiceModalOpen(true);
  };

  const openEditServiceModal = (service: ServiceItem) => {
    setEditingService(service);
    setServiceForm({
      name: service.name,
      category_id: service.category_id || "",
      description: service.description || "",
      default_duration_min: service.default_duration_min,
      default_price: service.default_price,
      image_url: service.image_urls[0] || "",
      requires_patch_test: service.requires_patch_test,
      repeat_interval_days: service.repeat_interval_days || 30,
      enable_in_all_branches: false,
      sync_branch_pricing: true,
      is_active: service.is_active,
    });
    setServiceModalOpen(true);
  };

  const handleSaveService = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!serviceForm.name.trim()) {
      showToast("Please enter a service name.", "warning", "Required Field");
      return;
    }
    const price = parseFloat(serviceForm.default_price);
    if (isNaN(price) || price < 0) {
      showToast("Price must be a valid non-negative number.", "warning", "Invalid Price");
      return;
    }
    const duration = parseInt(String(serviceForm.default_duration_min), 10);
    if (isNaN(duration) || duration <= 0) {
      showToast("Duration must be greater than 0 minutes.", "warning", "Invalid Duration");
      return;
    }

    setIsSubmitting(true);
    try {
      const payload: any = {
        name: serviceForm.name.trim(),
        category_id: serviceForm.category_id || null,
        description: serviceForm.description.trim() || null,
        default_duration_min: duration,
        default_price: price.toFixed(2),
        image_urls: serviceForm.image_url.trim() ? [serviceForm.image_url.trim()] : [],
        requires_patch_test: serviceForm.requires_patch_test,
        repeat_interval_days: serviceForm.repeat_interval_days ? Number(serviceForm.repeat_interval_days) : null,
        is_active: serviceForm.is_active,
      };

      if (!editingService) {
        payload.enable_in_all_branches = serviceForm.enable_in_all_branches;
      } else {
        payload.sync_branch_pricing = serviceForm.sync_branch_pricing;
      }

      const url = editingService
        ? `${API_BASE_URL}/services/${editingService.id}`
        : `${API_BASE_URL}/services`;
      const method = editingService ? "PATCH" : "POST";

      const res = await fetchWithBranch(url, {
        method,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });

      if (!res.ok) {
        const errorData = await res.json();
        const msg = errorData.error?.message || errorData.message || "Failed to save service.";
        showToast(msg, "error", "Error");
        return;
      }

      showToast(`'${payload.name}' has been saved to the catalogue.`, "success", editingService ? "Service Updated" : "Service Created");
      setServiceModalOpen(false);
      loadCatalogueData();
    } catch (err) {
      showToast("An unexpected network error occurred.", "error", "Save Failed");
    } finally {
      setIsSubmitting(false);
    }
  };

  // Branch Configuration Modal
  const openConfigureBranchModal = (service: ServiceItem) => {
    setConfiguringService(service);
    const existing = branchServices.get(service.id);
    if (existing) {
      setBranchForm({
        duration_min: existing.duration_min,
        buffer_before_min: existing.buffer_before_min,
        buffer_after_min: existing.buffer_after_min,
        base_price: existing.base_price,
        advance_type: existing.advance_type,
        advance_value: existing.advance_value,
        is_active: existing.is_active,
      });
    } else {
      setBranchForm({
        duration_min: service.default_duration_min,
        buffer_before_min: 0,
        buffer_after_min: 10,
        base_price: service.default_price,
        advance_type: "none",
        advance_value: "0.00",
        is_active: true,
      });
    }
    setBranchModalOpen(true);
  };

  const handleSaveBranchConfig = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!configuringService || !activeBranch) return;

    const price = parseFloat(branchForm.base_price);
    const advance = parseFloat(branchForm.advance_value);
    if (branchForm.advance_type === "percent" && (advance < 0 || advance > 100)) {
      showToast("Advance percentage must be between 0% and 100%.", "warning", "Invalid Deposit");
      return;
    }

    setIsSubmitting(true);
    try {
      const payload = {
        duration_min: Number(branchForm.duration_min),
        buffer_before_min: Number(branchForm.buffer_before_min),
        buffer_after_min: Number(branchForm.buffer_after_min),
        base_price: price.toFixed(2),
        advance_type: branchForm.advance_type,
        advance_value: advance.toFixed(2),
        is_active: branchForm.is_active,
      };

      const res = await fetchWithBranch(
        `${API_BASE_URL}/branches/${activeBranch.id}/services/${configuringService.id}`,
        {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        }
      );

      if (!res.ok) {
        const errorData = await res.json();
        showToast(errorData.error?.message || "Failed to configure branch.", "error", "Configuration Error");
        return;
      }

      showToast(`Configuration for '${configuringService.name}' applied to ${activeBranch.name}.`, "success", "Branch Settings Saved");
      setBranchModalOpen(false);
      loadCatalogueData();
    } catch (err) {
      showToast("Failed to update branch configuration.", "error", "Update Error");
    } finally {
      setIsSubmitting(false);
    }
  };

  // Archive / Soft Delete
  const handleArchiveConfirm = async () => {
    if (!serviceToArchive) return;
    setIsSubmitting(true);
    try {
      const res = await fetchWithBranch(`${API_BASE_URL}/services/${serviceToArchive.id}`, {
        method: "DELETE",
      });
      if (!res.ok) {
        showToast("Failed to archive service.", "error", "Archive Error");
        return;
      }
      showToast(`'${serviceToArchive.name}' has been safely archived. Historic bookings and invoices remain intact.`, "success", "Service Archived");
      setArchiveModalOpen(false);
      setServiceToArchive(null);
      loadCatalogueData();
    } catch (err) {
      showToast("Network error while archiving service.", "error", "Error");
    } finally {
      setIsSubmitting(false);
    }
  };

  // Create Category
  const handleCreateCategory = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!categoryForm.name.trim()) return;
    setIsSubmitting(true);
    try {
      const res = await fetchWithBranch(`${API_BASE_URL}/service-categories`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: categoryForm.name.trim(),
          description: categoryForm.description.trim() || null,
          icon: categoryForm.icon,
          sort_order: Number(categoryForm.sort_order),
          is_active: true,
        }),
      });
      if (!res.ok) {
        const err = await res.json();
        showToast(err.error?.message || "Failed to create category.", "error", "Category Error");
        return;
      }
      showToast(`Category '${categoryForm.name}' added.`, "success", "Category Created");
      setCategoryForm({ name: "", description: "", icon: "Sparkles", sort_order: 0 });
      loadCatalogueData();
    } catch (err) {
      showToast("Failed to create category.", "error", "Error");
    } finally {
      setIsSubmitting(false);
    }
  };

  // WhatsApp / Public Preview
  const openPublicPreview = async () => {
    if (!activeBranch) return;
    setIsLoadingPreview(true);
    setPreviewModalOpen(true);
    try {
      const res = await fetch(`${API_BASE_URL}/public/branches/${activeBranch.id}/catalog`);
      if (res.ok) {
        const data = await res.json();
        setPublicCatalog(data);
      }
    } catch (err) {
      showToast("Could not load public catalog preview.", "error", "Preview Error");
    } finally {
      setIsLoadingPreview(false);
    }
  };

  // =========================================================================
  // PRICING RULES HANDLERS
  // =========================================================================
  const openCreateRuleModal = () => {
    setEditingRule(null);
    setRuleForm({
      name: "",
      rule_type: "off_peak_discount",
      description: "",
      scope: activeBranch ? "branch" : "org",
      adjustment_type: "percent",
      adjustment_value: "15.00",
      max_adjustment: "",
      priority: 10,
      stackable: false,
      weekdays: [1, 2],
      window_start: "11:00",
      window_end: "15:00",
      use_time_window: true,
      max_notice_hours: "2.0",
      min_subtotal: "",
      valid_from: "",
      valid_to: "",
      is_active: true,
    });
    setRuleModalOpen(true);
  };

  const openEditRuleModal = (rule: PricingRuleItem) => {
    setEditingRule(rule);
    const cond = rule.conditions || {};
    const firstWindow =
      Array.isArray(cond.time_windows) && cond.time_windows.length > 0
        ? cond.time_windows[0]
        : null;
    setRuleForm({
      name: rule.name,
      rule_type: rule.rule_type,
      description: rule.description || "",
      scope: rule.branch_id ? "branch" : "org",
      adjustment_type: rule.adjustment_type,
      adjustment_value: String(rule.adjustment_value),
      max_adjustment: rule.max_adjustment ? String(rule.max_adjustment) : "",
      priority: rule.priority,
      stackable: rule.stackable,
      weekdays: Array.isArray(cond.weekdays) ? cond.weekdays : [],
      window_start: firstWindow?.start || "11:00",
      window_end: firstWindow?.end || "15:00",
      use_time_window: Boolean(firstWindow),
      max_notice_hours: cond.max_notice_hours ? String(cond.max_notice_hours) : "2.0",
      min_subtotal: cond.min_subtotal ? String(cond.min_subtotal) : "",
      valid_from: rule.valid_from || "",
      valid_to: rule.valid_to || "",
      is_active: rule.is_active,
    });
    setRuleModalOpen(true);
  };

  const handleSaveRule = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!ruleForm.name.trim()) {
      showToast("Please provide a pricing rule name.", "warning", "Missing Name");
      return;
    }

    const conditions: Record<string, any> = {};
    if (ruleForm.weekdays.length > 0) {
      conditions.weekdays = ruleForm.weekdays;
    }
    if (ruleForm.rule_type !== "surge_urgent" && ruleForm.use_time_window) {
      conditions.time_windows = [{ start: ruleForm.window_start, end: ruleForm.window_end }];
    }
    if (ruleForm.rule_type === "surge_urgent") {
      conditions.max_notice_hours = parseFloat(ruleForm.max_notice_hours || "2.0");
    }
    if (ruleForm.min_subtotal.trim()) {
      conditions.min_subtotal = parseFloat(ruleForm.min_subtotal);
    }

    const payload: Record<string, any> = {
      name: ruleForm.name.trim(),
      branch_id: ruleForm.scope === "branch" && activeBranch ? activeBranch.id : null,
      rule_type: ruleForm.rule_type,
      description: ruleForm.description.trim() || null,
      conditions,
      adjustment_type: ruleForm.adjustment_type,
      adjustment_value: parseFloat(ruleForm.adjustment_value || "0").toFixed(2),
      max_adjustment: ruleForm.max_adjustment.trim()
        ? parseFloat(ruleForm.max_adjustment).toFixed(2)
        : null,
      priority: Number(ruleForm.priority),
      stackable: ruleForm.stackable,
      valid_from: ruleForm.valid_from || null,
      valid_to: ruleForm.valid_to || null,
      is_active: ruleForm.is_active,
    };

    setIsSubmitting(true);
    try {
      const url = editingRule
        ? `${API_BASE_URL}/pricing/rules/${editingRule.id}`
        : `${API_BASE_URL}/pricing/rules`;
      const method = editingRule ? "PATCH" : "POST";
      const res = await fetchWithBranch(url, {
        method,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });

      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        showToast(err?.message || "Failed to save pricing rule.", "error", "Rule Error");
        return;
      }

      showToast(
        `'${payload.name}' saved. New bookings will automatically evaluate this rule.`,
        "success",
        editingRule ? "Pricing Rule Updated" : "Pricing Rule Created"
      );
      setRuleModalOpen(false);
      loadCatalogueData();
    } catch {
      showToast("Network error saving pricing rule.", "error", "Save Failed");
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleToggleRuleActive = async (rule: PricingRuleItem) => {
    try {
      const res = await fetchWithBranch(`${API_BASE_URL}/pricing/rules/${rule.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ is_active: !rule.is_active }),
      });
      if (res.ok) {
        showToast(
          `Rule '${rule.name}' ${!rule.is_active ? "activated" : "paused"}. Past bookings remain locked.`,
          "info",
          "Rule Updated"
        );
        loadCatalogueData();
      }
    } catch {
      showToast("Failed to update rule status.", "error", "Error");
    }
  };

  const handleDeleteRule = async (rule: PricingRuleItem) => {
    try {
      const res = await fetchWithBranch(`${API_BASE_URL}/pricing/rules/${rule.id}`, {
        method: "DELETE",
      });
      if (res.ok) {
        showToast(`Deleted rule '${rule.name}'.`, "info", "Rule Removed");
        loadCatalogueData();
      }
    } catch {
      showToast("Failed to delete rule.", "error", "Error");
    }
  };

  // Icon helper
  const renderCategoryIcon = (icon: string) => {
    switch (icon?.toLowerCase()) {
      case "scissors":
        return <Scissors className="w-4 h-4" />;
      case "smile":
        return <Smile className="w-4 h-4" />;
      case "heart":
        return <Heart className="w-4 h-4" />;
      case "crown":
        return <Crown className="w-4 h-4" />;
      default:
        return <Sparkles className="w-4 h-4" />;
    }
  };

  return (
    <div className="space-y-6 pb-12">
      {/* 1. Header Banner */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 border-b border-rose-100 pb-5">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-2xl font-serif font-bold text-slate-900 tracking-tight">
              Service Catalogue & Branch Pricing
            </h1>
            <Badge variant="outline" className="bg-rose-50 text-rose-700 border-rose-200">
              Live Module
            </Badge>
          </div>
          <p className="text-sm text-slate-500 mt-1">
            Master salon service definitions, durations, categories, and branch-specific rates.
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
            <>
              <Button
                variant="outline"
                size="sm"
                onClick={() => setCategoryModalOpen(true)}
                className="border-slate-200 text-slate-700 hover:bg-slate-50"
              >
                <Layers className="w-4 h-4 mr-1.5 text-slate-500" />
                Categories ({categories.length})
              </Button>

              <Button
                size="sm"
                onClick={openCreateServiceModal}
                className="bg-rose-600 hover:bg-rose-700 text-white shadow-sm"
              >
                <Plus className="w-4 h-4 mr-1.5" />
                New Service
              </Button>
            </>
          )}
        </div>
      </div>

      {/* 2. Stat Summary Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard
          title="Master Services"
          value={metrics.total}
          icon={<Scissors className="w-5 h-5 text-rose-600" />}
          change={`${metrics.active} active`}
          trend="neutral"
        />
        <StatCard
          title={`Enrolled at ${activeBranch?.name || "Branch"}`}
          value={metrics.branchEnrolled}
          icon={<Settings2 className="w-5 h-5 text-indigo-600" />}
          change="Available for booking"
          trend="up"
        />
        <StatCard
          title="Active Categories"
          value={categories.length}
          icon={<Layers className="w-5 h-5 text-emerald-600" />}
          change="Hair, Skin, Spa, Nails, Bridal"
          trend="neutral"
        />
        <StatCard
          title="Average Duration"
          value={`${metrics.avgDuration} min`}
          icon={<Clock className="w-5 h-5 text-amber-600" />}
          change="Across all master services"
          trend="neutral"
        />
      </div>

      {/* 3. Branch Notice Banner */}
      {activeBranch && (
        <div className="bg-rose-50/70 border border-rose-100 rounded-xl p-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-sm">
          <div className="flex items-center gap-2.5 text-rose-900 font-medium">
            <span className="flex h-2.5 w-2.5 rounded-full bg-emerald-500" />
            <span>Currently Managing Branch:</span>
            <span className="font-semibold text-rose-950 underline decoration-rose-300">
              {activeBranch.name} ({activeBranch.city})
            </span>
          </div>
          <span className="text-xs text-rose-700 bg-white/80 px-2.5 py-1 rounded-md border border-rose-200/50">
            Branch pricing and buffers override master catalogue settings
          </span>
        </div>
      )}

      {/* View Tabs: Catalogue vs Dynamic Pricing Rules */}
      <div className="flex items-center gap-2 border-b border-slate-200 pb-2">
        <button
          onClick={() => setActiveTab("catalogue")}
          className={`px-3.5 py-2 rounded-lg text-xs font-semibold flex items-center gap-2 transition-colors ${
            activeTab === "catalogue"
              ? "bg-rose-600 text-white shadow-sm"
              : "text-slate-600 hover:bg-slate-100"
          }`}
        >
          <Scissors className="w-3.5 h-3.5" />
          Catalogue & Branch Rates ({services.length})
        </button>
        <button
          onClick={() => setActiveTab("pricing_rules")}
          className={`px-3.5 py-2 rounded-lg text-xs font-semibold flex items-center gap-2 transition-colors ${
            activeTab === "pricing_rules"
              ? "bg-rose-600 text-white shadow-sm"
              : "text-slate-600 hover:bg-slate-100"
          }`}
        >
          <Percent className="w-3.5 h-3.5" />
          Dynamic Pricing Rules ({pricingRules.length})
        </button>
      </div>

      {activeTab === "pricing_rules" && (
        <div className="space-y-4">
          <div className="bg-white p-4 rounded-xl border border-slate-200/80 shadow-sm flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div>
              <h3 className="text-sm font-bold text-slate-900 flex items-center gap-1.5">
                <Zap className="w-4 h-4 text-rose-600" />
                Off-Peak Discounts & Urgent Surge Pricing
              </h3>
              <p className="text-xs text-slate-500 mt-0.5">
                Rules are evaluated by priority rank at booking quote time and sealed into an immutable pricing snapshot so existing bookings are never altered.
              </p>
            </div>
            {canManage && (
              <Button
                size="sm"
                onClick={openCreateRuleModal}
                className="bg-rose-600 hover:bg-rose-700 text-white shrink-0"
              >
                <Plus className="w-4 h-4 mr-1.5" />
                New Pricing Rule
              </Button>
            )}
          </div>

          {pricingRules.length === 0 ? (
            <EmptyState
              icon={<Tag className="w-8 h-8 text-slate-400" />}
              title="No dynamic pricing rules configured"
              description="Create off-peak afternoon discounts or short-notice urgent booking surges for your salon."
              actionLabel={canManage ? "Create First Pricing Rule" : undefined}
              onAction={canManage ? openCreateRuleModal : undefined}
            />
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {pricingRules.map((rule) => {
                const isDiscount = rule.rule_type === "off_peak_discount" || rule.rule_type === "promotional";
                const cond = rule.conditions || {};
                return (
                  <Card key={rule.id} className="border-slate-200 shadow-sm">
                    <CardContent className="p-4 space-y-3 text-xs">
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <div className="flex items-center gap-2">
                            <span className="font-bold text-sm text-slate-900">{rule.name}</span>
                            <Badge variant={rule.is_active ? "success" : "muted"}>
                              {rule.is_active ? "Active" : "Paused"}
                            </Badge>
                          </div>
                          <div className="flex flex-wrap items-center gap-1.5 mt-1">
                            <Badge variant={isDiscount ? "primary" : "warning"} className="text-[10px]">
                              {rule.rule_type}
                            </Badge>
                            <span className="text-[11px] font-mono bg-slate-100 px-1.5 py-0.5 rounded">
                              Priority: {rule.priority}
                            </span>
                            <span className="text-[11px] bg-slate-100 px-1.5 py-0.5 rounded">
                              {rule.stackable ? "Stackable" : "Exclusive (Top Priority Wins)"}
                            </span>
                            <span className="text-[11px] text-slate-500">
                              {rule.branch_id ? "Branch-Specific" : "Org-Wide"}
                            </span>
                          </div>
                        </div>

                        <div className="text-right font-mono font-black text-base">
                          <span className={isDiscount ? "text-emerald-600" : "text-amber-600"}>
                            {isDiscount ? "-" : "+"}
                            {rule.adjustment_type === "percent"
                              ? `${rule.adjustment_value}%`
                              : `₹${rule.adjustment_value}`}
                          </span>
                          {rule.max_adjustment && (
                            <div className="text-[10px] font-normal text-slate-500">
                              Cap: ₹{rule.max_adjustment}
                            </div>
                          )}
                        </div>
                      </div>

                      {rule.description && <p className="text-slate-600">{rule.description}</p>}

                      <div className="p-2.5 rounded-lg bg-slate-50 border border-slate-200/70 space-y-1 text-[11px] text-slate-600">
                        {Array.isArray(cond.weekdays) && cond.weekdays.length > 0 && (
                          <div>
                            <strong>Days:</strong>{" "}
                            {cond.weekdays.map((d: number) => WEEKDAY_LABELS[d] ?? d).join(", ")}
                          </div>
                        )}
                        {Array.isArray(cond.time_windows) && cond.time_windows.length > 0 && (
                          <div>
                            <strong>Window:</strong> {cond.time_windows[0].start} – {cond.time_windows[0].end}
                          </div>
                        )}
                        {cond.max_notice_hours !== undefined && (
                          <div>
                            <strong>Short-Notice Threshold:</strong> &le; {cond.max_notice_hours} hours before slot
                          </div>
                        )}
                        {cond.min_subtotal && (
                          <div>
                            <strong>Min Subtotal:</strong> ₹{cond.min_subtotal}
                          </div>
                        )}
                      </div>

                      {canManage && (
                        <div className="flex items-center justify-end gap-2 pt-2 border-t border-slate-100">
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => handleToggleRuleActive(rule)}
                            className="h-7 text-[11px]"
                          >
                            {rule.is_active ? "Pause" : "Activate"}
                          </Button>
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => openEditRuleModal(rule)}
                            className="h-7 text-[11px]"
                          >
                            <Edit3 className="w-3 h-3 mr-1" /> Edit
                          </Button>
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => handleDeleteRule(rule)}
                            className="h-7 text-[11px] text-rose-600 border-rose-200 hover:bg-rose-50"
                          >
                            <Trash2 className="w-3 h-3" />
                          </Button>
                        </div>
                      )}
                    </CardContent>
                  </Card>
                );
              })}
            </div>
          )}
        </div>
      )}

      {activeTab === "catalogue" && (
        <>
          {/* 4. Filter Toolbar */}
      <div className="bg-white p-4 rounded-xl border border-slate-200/80 shadow-sm space-y-3">
        {/* Category Pills Bar */}
        <div className="flex items-center gap-1.5 overflow-x-auto pb-2 scrollbar-thin">
          <button
            onClick={() => setSelectedCategoryId("all")}
            className={`px-3 py-1.5 rounded-lg text-xs font-medium whitespace-nowrap transition-colors ${
              selectedCategoryId === "all"
                ? "bg-rose-600 text-white shadow-xs"
                : "bg-slate-100 text-slate-600 hover:bg-slate-200/80"
            }`}
          >
            All Services ({services.length})
          </button>
          {categories.map((cat) => (
            <button
              key={cat.id}
              onClick={() => setSelectedCategoryId(cat.id)}
              className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium whitespace-nowrap transition-colors ${
                selectedCategoryId === cat.id
                  ? "bg-rose-600 text-white shadow-xs"
                  : "bg-slate-100 text-slate-600 hover:bg-slate-200/80"
              }`}
            >
              {renderCategoryIcon(cat.icon)}
              <span>{cat.name}</span>
              <span
                className={`ml-1 text-[10px] px-1.5 py-0.2 rounded-full ${
                  selectedCategoryId === cat.id
                    ? "bg-rose-700 text-rose-100"
                    : "bg-slate-200 text-slate-600"
                }`}
              >
                {cat.services_count}
              </span>
            </button>
          ))}
        </div>

        {/* Search & State Filter row */}
        <div className="flex flex-col sm:flex-row items-center justify-between gap-3 pt-1 border-t border-slate-100">
          <div className="relative w-full sm:w-72">
            <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
            <input
              type="text"
              placeholder="Search service, category or keywords..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="w-full pl-9 pr-3 py-1.5 text-xs rounded-lg border border-slate-200 focus:outline-none focus:ring-1 focus:ring-rose-500 bg-slate-50/50"
            />
          </div>

          <div className="flex items-center gap-2 w-full sm:w-auto justify-end">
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
              onClick={loadCatalogueData}
              disabled={isLoading}
              className="h-8 px-2.5 text-slate-600 border-slate-200"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
            </Button>
          </div>
        </div>
      </div>

      {/* 5. Services Table / Cards Display */}
      {isLoading ? (
        <div className="space-y-3">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="h-20 bg-white border border-slate-200 rounded-xl p-4 flex items-center justify-between">
              <div className="flex items-center gap-4">
                <Skeleton className="w-12 h-12 rounded-lg" />
                <div className="space-y-2">
                  <Skeleton className="w-48 h-4" />
                  <Skeleton className="w-32 h-3" />
                </div>
              </div>
              <Skeleton className="w-24 h-6 rounded-full" />
            </div>
          ))}
        </div>
      ) : filteredServices.length === 0 ? (
        <EmptyState
          title="No services match your filters"
          description={
            searchQuery || selectedCategoryId !== "all"
              ? "Try adjusting your search criteria or selecting a different category."
              : "Get started by creating your first service offering in the catalogue."
          }
          actionLabel={canManage && !searchQuery ? "Add First Service" : undefined}
          onAction={canManage && !searchQuery ? openCreateServiceModal : undefined}
        />
      ) : (
        <div className="bg-white rounded-xl border border-slate-200/80 shadow-xs overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs border-collapse">
              <thead>
                <tr className="bg-slate-50/80 text-slate-600 font-semibold border-b border-slate-200">
                  <th className="py-3 px-4">Service</th>
                  <th className="py-3 px-4">Category</th>
                  <th className="py-3 px-4">Master Specs</th>
                  <th className="py-3 px-4">Branch Rate ({activeBranch?.name || "Branch"})</th>
                  <th className="py-3 px-4">Attributes</th>
                  <th className="py-3 px-4">Status</th>
                  <th className="py-3 px-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {filteredServices.map((service) => {
                  const bs = branchServices.get(service.id);
                  const isBranchActive = bs ? bs.is_active : false;
                  const hasPriceOverride = bs && bs.base_price !== service.default_price;
                  const hasDurationOverride = bs && bs.duration_min !== service.default_duration_min;

                  return (
                    <tr key={service.id} className="hover:bg-slate-50/60 transition-colors">
                      {/* Name & Thumbnail */}
                      <td className="py-3.5 px-4">
                        <div className="flex items-center gap-3">
                          {service.image_urls.length > 0 ? (
                            <img
                              src={service.image_urls[0]}
                              alt={service.name}
                              className="w-10 h-10 rounded-lg object-cover border border-slate-200"
                            />
                          ) : (
                            <div className="w-10 h-10 rounded-lg bg-rose-50 border border-rose-100 flex items-center justify-center text-rose-500">
                              <Scissors className="w-5 h-5" />
                            </div>
                          )}
                          <div>
                            <div className="font-semibold text-slate-900 text-sm">{service.name}</div>
                            {service.description && (
                              <p className="text-[11px] text-slate-500 max-w-xs truncate line-clamp-1">
                                {service.description}
                              </p>
                            )}
                          </div>
                        </div>
                      </td>

                      {/* Category */}
                      <td className="py-3.5 px-4">
                        <Badge variant="outline" className="bg-slate-50 text-slate-700 border-slate-200">
                          {service.category_name || "Uncategorized"}
                        </Badge>
                      </td>

                      {/* Master Specs */}
                      <td className="py-3.5 px-4">
                        <div className="space-y-0.5">
                          <div className="font-medium text-slate-900">
                            ₹{parseFloat(service.default_price).toLocaleString("en-IN")}
                          </div>
                          <div className="text-[11px] text-slate-500 flex items-center gap-1">
                            <Clock className="w-3 h-3 text-slate-400" />
                            <span>{service.default_duration_min} mins</span>
                          </div>
                        </div>
                      </td>

                      {/* Branch Specific Rate */}
                      <td className="py-3.5 px-4">
                        {bs ? (
                          <div className="space-y-0.5">
                            <div className="flex items-center gap-1.5">
                              <span className="font-semibold text-slate-900">
                                ₹{parseFloat(bs.base_price).toLocaleString("en-IN")}
                              </span>
                              {hasPriceOverride && (
                                <Badge variant="outline" className="text-[10px] bg-amber-50 text-amber-700 border-amber-200 py-0 px-1">
                                  override
                                </Badge>
                              )}
                            </div>
                            <div className="text-[11px] text-slate-500 flex items-center gap-2">
                              <span>
                                {bs.duration_min}m
                                {bs.buffer_after_min > 0 && ` (+${bs.buffer_after_min}m buf)`}
                              </span>
                              {bs.advance_type !== "none" && (
                                <span className="text-[10px] text-rose-700 bg-rose-50 px-1 rounded">
                                  Dep: {bs.advance_type === "percent" ? `${bs.advance_value}%` : `₹${bs.advance_value}`}
                                </span>
                              )}
                            </div>
                          </div>
                        ) : (
                          <span className="text-[11px] text-slate-400 italic">Not configured</span>
                        )}
                      </td>

                      {/* Attributes */}
                      <td className="py-3.5 px-4">
                        <div className="flex flex-wrap gap-1">
                          {service.requires_patch_test && (
                            <Badge variant="outline" className="text-[10px] bg-amber-50 text-amber-800 border-amber-200 py-0">
                              Patch Test
                            </Badge>
                          )}
                          {service.repeat_interval_days && (
                            <Badge variant="outline" className="text-[10px] bg-blue-50 text-blue-700 border-blue-200 py-0">
                              ↻ {service.repeat_interval_days}d
                            </Badge>
                          )}
                        </div>
                      </td>

                      {/* Active Status */}
                      <td className="py-3.5 px-4">
                        {service.is_active ? (
                          <Badge variant="default" className="bg-emerald-50 text-emerald-700 border-emerald-200">
                            Active
                          </Badge>
                        ) : (
                          <Badge variant="outline" className="bg-slate-100 text-slate-500 border-slate-200">
                            Inactive
                          </Badge>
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
                                onClick={() => openConfigureBranchModal(service)}
                                title="Configure duration, buffer, and rates for active branch"
                                className="h-7 px-2 text-xs border-slate-200 hover:bg-rose-50 hover:text-rose-700"
                              >
                                <SlidersHorizontal className="w-3.5 h-3.5 mr-1" />
                                Branch
                              </Button>

                              <Button
                                variant="outline"
                                size="sm"
                                onClick={() => openEditServiceModal(service)}
                                title="Edit Master Service Details"
                                className="h-7 w-7 p-0 text-slate-600 border-slate-200 hover:bg-slate-100"
                              >
                                <Edit3 className="w-3.5 h-3.5" />
                              </Button>

                              <Button
                                variant="outline"
                                size="sm"
                                onClick={() => {
                                  setServiceToArchive(service);
                                  setArchiveModalOpen(true);
                                }}
                                title="Archive Service (Preserves past bookings)"
                                className="h-7 w-7 p-0 text-slate-400 hover:text-rose-600 border-slate-200 hover:bg-rose-50"
                              >
                                <Trash2 className="w-3.5 h-3.5" />
                              </Button>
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
        </div>
      )}
        </>
      )}

      {/* =========================================================================
          DIALOG 1: CREATE / EDIT MASTER SERVICE
         ========================================================================= */}
      <Dialog
        isOpen={serviceModalOpen}
        onClose={() => setServiceModalOpen(false)}
        title={editingService ? "Edit Master Service" : "Add Service to Catalogue"}
        description="Configure core service parameters, durations, pricing, and category grouping."
        className="max-w-xl"
      >
        <form onSubmit={handleSaveService} className="space-y-4 pt-2">
          {/* Name & Category */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Service Name <span className="text-rose-500">*</span>
              </label>
              <Input
                required
                placeholder="e.g. Signature Precision Cut"
                value={serviceForm.name}
                onChange={(e) => setServiceForm({ ...serviceForm, name: e.target.value })}
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Category
              </label>
              <select
                value={serviceForm.category_id}
                onChange={(e) => setServiceForm({ ...serviceForm, category_id: e.target.value })}
                className="w-full h-9 text-xs rounded-lg border border-slate-200 bg-white px-3 focus:outline-none focus:ring-1 focus:ring-rose-500"
              >
                <option value="">Select a category...</option>
                {categories.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {/* Description */}
          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1">
              Description (Used by WhatsApp AI & Online Booking)
            </label>
            <textarea
              rows={2}
              placeholder="Detailed treatment description, steps, and inclusions..."
              value={serviceForm.description}
              onChange={(e) => setServiceForm({ ...serviceForm, description: e.target.value })}
              className="w-full p-2.5 text-xs rounded-lg border border-slate-200 focus:outline-none focus:ring-1 focus:ring-rose-500 resize-none"
            />
          </div>

          {/* Duration & Price */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Base Duration (Minutes) <span className="text-rose-500">*</span>
              </label>
              <Input
                type="number"
                min="5"
                max="720"
                step="5"
                required
                value={serviceForm.default_duration_min}
                onChange={(e) =>
                  setServiceForm({ ...serviceForm, default_duration_min: Number(e.target.value) })
                }
              />
              <span className="text-[10px] text-slate-400">Duration required to perform service</span>
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Base Price (₹ INR) <span className="text-rose-500">*</span>
              </label>
              <Input
                type="number"
                min="0"
                step="0.01"
                required
                value={serviceForm.default_price}
                onChange={(e) => setServiceForm({ ...serviceForm, default_price: e.target.value })}
              />
              <span className="text-[10px] text-slate-400">Default rate across all branches</span>
            </div>
          </div>

          {/* Image URL & Repeat Interval */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Image URL (Optional)
              </label>
              <Input
                type="url"
                placeholder="https://images.unsplash.com/..."
                value={serviceForm.image_url}
                onChange={(e) => setServiceForm({ ...serviceForm, image_url: e.target.value })}
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Repeat Reminder (Days)
              </label>
              <Input
                type="number"
                min="1"
                max="365"
                placeholder="e.g. 30 (Haircut reminder)"
                value={serviceForm.repeat_interval_days || ""}
                onChange={(e) =>
                  setServiceForm({
                    ...serviceForm,
                    repeat_interval_days: e.target.value ? Number(e.target.value) : 30,
                  })
                }
              />
            </div>
          </div>

          {/* Toggles */}
          <div className="bg-slate-50 p-3 rounded-lg space-y-2 border border-slate-200/60">
            <label className="flex items-center gap-2.5 text-xs text-slate-800 cursor-pointer">
              <input
                type="checkbox"
                checked={serviceForm.requires_patch_test}
                onChange={(e) =>
                  setServiceForm({ ...serviceForm, requires_patch_test: e.target.checked })
                }
                className="rounded border-slate-300 text-rose-600 focus:ring-rose-500"
              />
              <span className="font-medium">Requires 48h Patch Test prior to first booking</span>
            </label>

            {!editingService ? (
              <label className="flex items-center gap-2.5 text-xs text-slate-800 cursor-pointer">
                <input
                  type="checkbox"
                  checked={serviceForm.enable_in_all_branches}
                  onChange={(e) =>
                    setServiceForm({ ...serviceForm, enable_in_all_branches: e.target.checked })
                  }
                  className="rounded border-slate-300 text-rose-600 focus:ring-rose-500"
                />
                <span className="font-medium">Automatically enable across all salon branches</span>
              </label>
            ) : (
              <label className="flex items-center gap-2.5 text-xs text-slate-800 cursor-pointer">
                <input
                  type="checkbox"
                  checked={serviceForm.sync_branch_pricing}
                  onChange={(e) =>
                    setServiceForm({ ...serviceForm, sync_branch_pricing: e.target.checked })
                  }
                  className="rounded border-slate-300 text-rose-600 focus:ring-rose-500"
                />
                <span className="font-medium">Apply Base Price &amp; Duration to all branches (sync overrides)</span>
              </label>
            )}

            <label className="flex items-center gap-2.5 text-xs text-slate-800 cursor-pointer">
              <input
                type="checkbox"
                checked={serviceForm.is_active}
                onChange={(e) => setServiceForm({ ...serviceForm, is_active: e.target.checked })}
                className="rounded border-slate-300 text-rose-600 focus:ring-rose-500"
              />
              <span className="font-medium">Active in catalogue</span>
            </label>
          </div>

          {/* Actions */}
          <div className="flex justify-end gap-2 pt-2 border-t border-slate-100">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setServiceModalOpen(false)}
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
              {isSubmitting ? "Saving..." : editingService ? "Update Service" : "Create Service"}
            </Button>
          </div>
        </form>
      </Dialog>

      {/* =========================================================================
          DIALOG 2: BRANCH SPECIFIC CONFIGURATION
         ========================================================================= */}
      <Dialog
        isOpen={branchModalOpen}
        onClose={() => setBranchModalOpen(false)}
        title={`Configure Branch Settings: ${configuringService?.name || ""}`}
        description={`Customize duration, buffer times, advance deposit, and pricing for ${
          activeBranch?.name || "this branch"
        }.`}
        className="max-w-lg"
      >
        <form onSubmit={handleSaveBranchConfig} className="space-y-4 pt-2">
          {/* Active switch */}
          <div className="flex items-center justify-between p-3 bg-rose-50/60 border border-rose-100 rounded-lg">
            <div>
              <div className="text-xs font-semibold text-rose-950">Offer at this location</div>
              <div className="text-[11px] text-rose-700">
                When enabled, clients can book this service at {activeBranch?.name}.
              </div>
            </div>
            <input
              type="checkbox"
              checked={branchForm.is_active}
              onChange={(e) => setBranchForm({ ...branchForm, is_active: e.target.checked })}
              className="h-4 w-4 rounded border-rose-300 text-rose-600 focus:ring-rose-500 cursor-pointer"
            />
          </div>

          {/* Price & Duration Overrides */}
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Branch Price (₹ INR)
              </label>
              <Input
                type="number"
                min="0"
                step="0.01"
                required
                value={branchForm.base_price}
                onChange={(e) => setBranchForm({ ...branchForm, base_price: e.target.value })}
              />
              <span className="text-[10px] text-slate-400">Master price: ₹{configuringService?.default_price}</span>
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Duration (Minutes)
              </label>
              <Input
                type="number"
                min="5"
                step="5"
                required
                value={branchForm.duration_min}
                onChange={(e) => setBranchForm({ ...branchForm, duration_min: Number(e.target.value) })}
              />
              <span className="text-[10px] text-slate-400">Master duration: {configuringService?.default_duration_min}m</span>
            </div>
          </div>

          {/* Buffers */}
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Prep Buffer Before (Min)
              </label>
              <Input
                type="number"
                min="0"
                max="60"
                value={branchForm.buffer_before_min}
                onChange={(e) => setBranchForm({ ...branchForm, buffer_before_min: Number(e.target.value) })}
              />
              <span className="text-[10px] text-slate-400">Sanitization or pre-treatment prep</span>
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Cleanup Buffer After (Min)
              </label>
              <Input
                type="number"
                min="0"
                max="60"
                value={branchForm.buffer_after_min}
                onChange={(e) => setBranchForm({ ...branchForm, buffer_after_min: Number(e.target.value) })}
              />
              <span className="text-[10px] text-slate-400">Turnaround time before next client</span>
            </div>
          </div>

          {/* Advance Deposit Policy */}
          <div className="p-3 bg-slate-50 border border-slate-200 rounded-lg space-y-3">
            <div className="text-xs font-semibold text-slate-800">Online Advance Deposit Policy</div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-[11px] font-medium text-slate-600 mb-1">Deposit Type</label>
                <select
                  value={branchForm.advance_type}
                  onChange={(e: any) => setBranchForm({ ...branchForm, advance_type: e.target.value })}
                  className="w-full h-8 text-xs rounded border border-slate-200 bg-white px-2 focus:outline-none focus:ring-1 focus:ring-rose-500"
                >
                  <option value="none">No Deposit Required</option>
                  <option value="percent">Percentage (%)</option>
                  <option value="fixed">Fixed Amount (₹)</option>
                </select>
              </div>

              <div>
                <label className="block text-[11px] font-medium text-slate-600 mb-1">
                  {branchForm.advance_type === "percent"
                    ? "Deposit Percent (%)"
                    : branchForm.advance_type === "fixed"
                    ? "Deposit Amount (₹)"
                    : "Value"}
                </label>
                <Input
                  type="number"
                  disabled={branchForm.advance_type === "none"}
                  value={branchForm.advance_value}
                  onChange={(e) => setBranchForm({ ...branchForm, advance_value: e.target.value })}
                />
              </div>
            </div>

            {/* Live calculation banner */}
            <div className="text-[11px] text-slate-600 bg-white p-2 rounded border border-slate-200 flex items-center gap-2">
              <Info className="w-4 h-4 text-rose-500 shrink-0" />
              <span>
                Total slot reserved:{" "}
                <strong>
                  {Number(branchForm.duration_min) + Number(branchForm.buffer_after_min)} mins
                </strong>
                {" · "}
                Client Deposit:{" "}
                <strong>
                  {branchForm.advance_type === "none"
                    ? "₹0.00"
                    : branchForm.advance_type === "fixed"
                    ? `₹${branchForm.advance_value}`
                    : `₹${(
                        (parseFloat(branchForm.base_price) * parseFloat(branchForm.advance_value)) /
                        100
                      ).toFixed(2)} (${branchForm.advance_value}%)`}
                </strong>
              </span>
            </div>
          </div>

          {/* Actions */}
          <div className="flex justify-end gap-2 pt-2 border-t border-slate-100">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setBranchModalOpen(false)}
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
              {isSubmitting ? "Saving..." : "Save Branch Configuration"}
            </Button>
          </div>
        </form>
      </Dialog>

      {/* =========================================================================
          DIALOG 3: CATEGORY MANAGEMENT
         ========================================================================= */}
      <Dialog
        isOpen={categoryModalOpen}
        onClose={() => setCategoryModalOpen(false)}
        title="Manage Service Categories"
        description="Organize your treatments into customer-friendly categories."
        className="max-w-lg"
      >
        <div className="space-y-4 pt-2">
          {/* Create category form */}
          <form onSubmit={handleCreateCategory} className="p-3 bg-slate-50 border border-slate-200 rounded-lg space-y-3">
            <div className="text-xs font-semibold text-slate-800">Add New Category</div>
            <div className="grid grid-cols-2 gap-2">
              <Input
                placeholder="Category Name (e.g. Haircuts)"
                required
                value={categoryForm.name}
                onChange={(e) => setCategoryForm({ ...categoryForm, name: e.target.value })}
              />
              <select
                value={categoryForm.icon}
                onChange={(e) => setCategoryForm({ ...categoryForm, icon: e.target.value })}
                className="h-9 text-xs rounded-lg border border-slate-200 bg-white px-2 focus:ring-1 focus:ring-rose-500"
              >
                <option value="Scissors">✂️ Scissors (Hair)</option>
                <option value="Sparkles">✨ Sparkles (Color/Chemical)</option>
                <option value="Smile">😊 Smile (Facial/Skin)</option>
                <option value="Heart">❤️ Heart (Nail/Spa)</option>
                <option value="Crown">👑 Crown (Bridal/Royal)</option>
              </select>
            </div>
            <Input
              placeholder="Short Description (Optional)"
              value={categoryForm.description}
              onChange={(e) => setCategoryForm({ ...categoryForm, description: e.target.value })}
            />
            <div className="flex justify-end">
              <Button type="submit" size="sm" disabled={isSubmitting} className="bg-rose-600 text-white text-xs">
                {isSubmitting ? "Adding..." : "Add Category"}
              </Button>
            </div>
          </form>

          {/* Existing Categories List */}
          <div className="space-y-2">
            <div className="text-xs font-semibold text-slate-700">Existing Categories</div>
            <div className="divide-y divide-slate-100 max-h-60 overflow-y-auto">
              {categories.map((c) => (
                <div key={c.id} className="py-2 flex items-center justify-between text-xs">
                  <div className="flex items-center gap-2">
                    <span className="p-1 rounded bg-rose-50 text-rose-600">
                      {renderCategoryIcon(c.icon)}
                    </span>
                    <div>
                      <div className="font-medium text-slate-800">{c.name}</div>
                      {c.description && <div className="text-[10px] text-slate-400">{c.description}</div>}
                    </div>
                  </div>
                  <Badge variant="outline" className="text-[10px]">
                    {c.services_count} services
                  </Badge>
                </div>
              ))}
            </div>
          </div>

          <div className="flex justify-end pt-2 border-t border-slate-100">
            <Button size="sm" variant="outline" onClick={() => setCategoryModalOpen(false)}>
              Close
            </Button>
          </div>
        </div>
      </Dialog>

      {/* =========================================================================
          DIALOG 4: CONFIRM SOFT DELETE / ARCHIVE
         ========================================================================= */}
      <ConfirmDialog
        isOpen={archiveModalOpen}
        onClose={() => setArchiveModalOpen(false)}
        onConfirm={handleArchiveConfirm}
        title={`Archive ${serviceToArchive?.name}?`}
        description="This will safely remove the service from the active booking catalogue while guaranteeing all existing appointments, receipts, and past client visit history remain 100% intact and uncorrupted."
        confirmText={isSubmitting ? "Archiving..." : "Archive Service"}
        variant="destructive"
      />

      {/* =========================================================================
          DIALOG 5: WHATSAPP & PUBLIC WEBVIEW PREVIEW
         ========================================================================= */}
      <Dialog
        isOpen={previewModalOpen}
        onClose={() => setPreviewModalOpen(false)}
        title="Public Booking & WhatsApp Bot Preview"
        description="This is the exact structured menu delivered by the WhatsApp receptionist bot and displayed to customers during self-service booking."
        className="max-w-2xl"
      >
        <div className="space-y-4 pt-2">
          {isLoadingPreview ? (
            <div className="space-y-3 py-6">
              <Skeleton className="w-full h-12" />
              <Skeleton className="w-full h-24" />
            </div>
          ) : publicCatalog ? (
            <div className="space-y-4 max-h-[70vh] overflow-y-auto pr-1">
              <div className="bg-emerald-50 border border-emerald-200 rounded-xl p-3 flex items-center gap-3">
                <div className="p-2 bg-emerald-600 text-white rounded-lg">
                  <ExternalLink className="w-5 h-5" />
                </div>
                <div>
                  <div className="font-semibold text-emerald-950 text-xs">
                    Live Public Endpoint: /api/v1/public/branches/{activeBranch?.id}/catalog
                  </div>
                  <div className="text-[11px] text-emerald-700">
                    Accessible by external bots, WhatsApp Cloud Webhook, and guest booking widget without staff login credentials.
                  </div>
                </div>
              </div>

              {publicCatalog.categories.map((cat) => (
                <div key={cat.category_id} className="border border-slate-200 rounded-xl p-3.5 space-y-2 bg-white">
                  <div className="flex items-center gap-2 border-b border-slate-100 pb-2">
                    <span className="p-1.5 rounded-lg bg-rose-50 text-rose-600">
                      {renderCategoryIcon(cat.icon)}
                    </span>
                    <div>
                      <div className="font-serif font-bold text-slate-900 text-sm">{cat.name}</div>
                      {cat.description && (
                        <div className="text-[11px] text-slate-500">{cat.description}</div>
                      )}
                    </div>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 pt-1">
                    {cat.services.map((srv) => (
                      <div
                        key={srv.service_id}
                        className="p-2.5 rounded-lg bg-slate-50 border border-slate-200/60 flex flex-col justify-between"
                      >
                        <div>
                          <div className="font-medium text-slate-900 text-xs">{srv.name}</div>
                          {srv.description && (
                            <p className="text-[10px] text-slate-500 line-clamp-2 mt-0.5">
                              {srv.description}
                            </p>
                          )}
                        </div>

                        <div className="flex items-center justify-between pt-2 mt-2 border-t border-slate-200/50 text-[11px]">
                          <span className="font-bold text-rose-600">
                            ₹{parseFloat(srv.base_price).toLocaleString("en-IN")}
                          </span>
                          <span className="text-slate-500 flex items-center gap-1">
                            <Clock className="w-3 h-3 text-slate-400" />
                            {srv.duration_min} min
                          </span>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <div className="py-8 text-center text-slate-400 text-xs">
              No catalog items loaded for preview.
            </div>
          )}

          <div className="flex justify-end pt-2 border-t border-slate-100">
            <Button size="sm" variant="outline" onClick={() => setPreviewModalOpen(false)}>
              Close Preview
            </Button>
          </div>
        </div>
      </Dialog>

      {/* =========================================================================
          DIALOG 6: CREATE / EDIT DYNAMIC PRICING RULE
         ========================================================================= */}
      <Dialog
        isOpen={ruleModalOpen}
        onClose={() => setRuleModalOpen(false)}
        title={editingRule ? "Edit Pricing Rule" : "Create Dynamic Pricing Rule"}
        description="Configure off-peak discounts or urgent short-notice surge rules evaluated in booking quotes."
        className="max-w-xl"
      >
        <form onSubmit={handleSaveRule} className="space-y-4 pt-2 text-xs">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block font-semibold text-slate-700 mb-1">Rule Name *</label>
              <Input
                placeholder="e.g., Weekday Afternoon Off-Peak 15%"
                value={ruleForm.name}
                onChange={(e) => setRuleForm({ ...ruleForm, name: e.target.value })}
                required
              />
            </div>
            <div>
              <label className="block font-semibold text-slate-700 mb-1">Rule Type *</label>
              <select
                value={ruleForm.rule_type}
                onChange={(e: any) => setRuleForm({ ...ruleForm, rule_type: e.target.value })}
                className="w-full rounded-md border border-slate-200 px-3 py-2 bg-white text-slate-800"
              >
                <option value="off_peak_discount">Off-Peak Discount</option>
                <option value="surge_urgent">Urgent Short-Notice Surge</option>
                <option value="promotional">Promotional Discount</option>
                <option value="custom">Custom Rule</option>
              </select>
            </div>
          </div>

          <div className="grid grid-cols-3 gap-3">
            <div>
              <label className="block font-semibold text-slate-700 mb-1">Adjustment Type</label>
              <select
                value={ruleForm.adjustment_type}
                onChange={(e: any) => setRuleForm({ ...ruleForm, adjustment_type: e.target.value })}
                className="w-full rounded-md border border-slate-200 px-3 py-2 bg-white text-slate-800"
              >
                <option value="percent">Percentage (%)</option>
                <option value="fixed">Fixed (₹)</option>
              </select>
            </div>
            <div>
              <label className="block font-semibold text-slate-700 mb-1">Value *</label>
              <Input
                type="number"
                step="0.01"
                min="0"
                value={ruleForm.adjustment_value}
                onChange={(e) => setRuleForm({ ...ruleForm, adjustment_value: e.target.value })}
                required
              />
            </div>
            <div>
              <label className="block font-semibold text-slate-700 mb-1">Max Cap (₹ optional)</label>
              <Input
                type="number"
                step="0.01"
                min="0"
                placeholder="No cap"
                value={ruleForm.max_adjustment}
                onChange={(e) => setRuleForm({ ...ruleForm, max_adjustment: e.target.value })}
              />
            </div>
          </div>

          <div className="grid grid-cols-3 gap-3">
            <div>
              <label className="block font-semibold text-slate-700 mb-1">Priority Rank</label>
              <Input
                type="number"
                value={ruleForm.priority}
                onChange={(e) => setRuleForm({ ...ruleForm, priority: Number(e.target.value) })}
              />
            </div>
            <div>
              <label className="block font-semibold text-slate-700 mb-1">Applies To</label>
              <select
                value={ruleForm.scope}
                onChange={(e: any) => setRuleForm({ ...ruleForm, scope: e.target.value })}
                className="w-full rounded-md border border-slate-200 px-3 py-2 bg-white text-slate-800"
              >
                {activeBranch && <option value="branch">Current Branch Only</option>}
                <option value="org">All Branches (Org-Wide)</option>
              </select>
            </div>
            <div className="flex items-end pb-2">
              <label className="flex items-center gap-2 cursor-pointer font-medium text-slate-700">
                <input
                  type="checkbox"
                  checked={ruleForm.stackable}
                  onChange={(e) => setRuleForm({ ...ruleForm, stackable: e.target.checked })}
                />
                Stackable with other rules
              </label>
            </div>
          </div>

          {/* Weekday Selector */}
          <div>
            <label className="block font-semibold text-slate-700 mb-1.5">
              Matching Weekdays (leave empty for all days)
            </label>
            <div className="flex flex-wrap gap-1.5">
              {WEEKDAY_LABELS.map((day, idx) => {
                const selected = ruleForm.weekdays.includes(idx);
                return (
                  <button
                    key={day}
                    type="button"
                    onClick={() => {
                      const next = selected
                        ? ruleForm.weekdays.filter((d) => d !== idx)
                        : [...ruleForm.weekdays, idx].sort();
                      setRuleForm({ ...ruleForm, weekdays: next });
                    }}
                    className={`px-2.5 py-1 rounded-md border text-[11px] font-semibold transition-colors ${
                      selected
                        ? "bg-rose-600 text-white border-rose-600"
                        : "bg-slate-50 text-slate-600 border-slate-200 hover:bg-slate-100"
                    }`}
                  >
                    {day}
                  </button>
                );
              })}
            </div>
          </div>

          {/* Condition Specifics */}
          {ruleForm.rule_type === "surge_urgent" ? (
            <div>
              <label className="block font-semibold text-slate-700 mb-1">
                Notice Threshold (Hours Before Appointment)
              </label>
              <Input
                type="number"
                step="0.5"
                min="0.5"
                value={ruleForm.max_notice_hours}
                onChange={(e) => setRuleForm({ ...ruleForm, max_notice_hours: e.target.value })}
              />
            </div>
          ) : (
            <div className="space-y-2 p-3 rounded-lg bg-slate-50 border border-slate-200/70">
              <label className="flex items-center gap-2 font-semibold text-slate-700 cursor-pointer">
                <input
                  type="checkbox"
                  checked={ruleForm.use_time_window}
                  onChange={(e) => setRuleForm({ ...ruleForm, use_time_window: e.target.checked })}
                />
                Restrict to off-peak time window
              </label>
              {ruleForm.use_time_window && (
                <div className="grid grid-cols-2 gap-3 pt-1">
                  <div>
                    <label className="block text-[11px] text-slate-500 mb-0.5">Start Time</label>
                    <Input
                      type="time"
                      value={ruleForm.window_start}
                      onChange={(e) => setRuleForm({ ...ruleForm, window_start: e.target.value })}
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] text-slate-500 mb-0.5">End Time</label>
                    <Input
                      type="time"
                      value={ruleForm.window_end}
                      onChange={(e) => setRuleForm({ ...ruleForm, window_end: e.target.value })}
                    />
                  </div>
                </div>
              )}
            </div>
          )}

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-semibold text-slate-700 mb-1">Valid From (Optional)</label>
              <Input
                type="date"
                value={ruleForm.valid_from}
                onChange={(e) => setRuleForm({ ...ruleForm, valid_from: e.target.value })}
              />
            </div>
            <div>
              <label className="block font-semibold text-slate-700 mb-1">Valid To (Optional)</label>
              <Input
                type="date"
                value={ruleForm.valid_to}
                onChange={(e) => setRuleForm({ ...ruleForm, valid_to: e.target.value })}
              />
            </div>
          </div>

          <div className="flex items-center justify-between pt-3 border-t border-slate-100">
            <label className="flex items-center gap-2 font-medium text-slate-700 cursor-pointer">
              <input
                type="checkbox"
                checked={ruleForm.is_active}
                onChange={(e) => setRuleForm({ ...ruleForm, is_active: e.target.checked })}
              />
              Rule is active immediately
            </label>
            <div className="flex gap-2">
              <Button type="button" variant="outline" size="sm" onClick={() => setRuleModalOpen(false)}>
                Cancel
              </Button>
              <Button
                type="submit"
                size="sm"
                isLoading={isSubmitting}
                className="bg-rose-600 hover:bg-rose-700 text-white"
              >
                {editingRule ? "Update Rule" : "Save Pricing Rule"}
              </Button>
            </div>
          </div>
        </form>
      </Dialog>
    </div>
  );
}
