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

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000/api/v1";

export default function ServicesPage() {
  const { token, hasPermission, isOwner } = useAuth();
  const { activeBranch, branches, fetchWithBranch } = useBranch();
  const { showToast } = useToast();

  const canManage = isOwner || hasPermission("services.manage");

  // State
  const [categories, setCategories] = useState<ServiceCategory[]>([]);
  const [services, setServices] = useState<ServiceItem[]>([]);
  const [branchServices, setBranchServices] = useState<Map<string, BranchServiceItem>>(new Map());
  const [isLoading, setIsLoading] = useState(true);
  const [searchQuery, setSearchQuery] = useState("");
  const [selectedCategoryId, setSelectedCategoryId] = useState<string>("all");
  const [statusFilter, setStatusFilter] = useState<"all" | "active" | "inactive">("all");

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
      // 1. Fetch Categories
      const catRes = await fetchWithBranch(`${API_BASE_URL}/service-categories`);
      if (catRes.ok) {
        const catData: ServiceCategory[] = await catRes.json();
        setCategories(catData);
      }

      // 2. Fetch Master Services
      const srvRes = await fetchWithBranch(`${API_BASE_URL}/services`);
      if (srvRes.ok) {
        const srvData: ServiceItem[] = await srvRes.json();
        setServices(srvData);
      }

      // 3. Fetch Branch Services if activeBranch exists
      if (activeBranch) {
        const bsRes = await fetchWithBranch(`${API_BASE_URL}/branches/${activeBranch.id}/services`);
        if (bsRes.ok) {
          const bsData: BranchServiceItem[] = await bsRes.json();
          const map = new Map<string, BranchServiceItem>();
          bsData.forEach((bs) => map.set(bs.service_id, bs));
          setBranchServices(map);
        }
      }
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

            {!editingService && (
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
    </div>
  );
}
