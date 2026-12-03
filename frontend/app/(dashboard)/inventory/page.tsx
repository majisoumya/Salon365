"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useAuth } from "@/lib/auth-context";
import { useBranch } from "@/lib/branch-context";
import {
  Package,
  Plus,
  AlertTriangle,
  History,
  CheckCircle2,
  AlertCircle,
  Edit3,
  ArrowUpDown,
  Search,
  ShieldCheck,
  RefreshCw,
  Sliders,
} from "lucide-react";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000/api/v1";

const UNITS = ["ml", "g", "L", "kg", "pcs", "bottles", "sachets", "tubes", "kits"] as const;
const DISCRETE_UNITS = new Set(["pcs", "bottles", "sachets", "tubes", "kits"]);

interface ProductItem {
  id: string;
  branch_id: string;
  sku: string;
  name: string;
  category?: string | null;
  unit: string;
  cost_price: string | number;
  retail_price?: string | number | null;
  reorder_level: string | number;
  current_stock: string | number;
  is_low_stock: boolean;
  supplier_name?: string | null;
  supplier_note?: string | null;
  is_retail: boolean;
  is_active: boolean;
}

interface TransactionItem {
  id: string;
  product_id: string;
  product_name?: string | null;
  product_sku?: string | null;
  unit?: string | null;
  tx_type: string;
  quantity: string | number;
  balance_after: string | number;
  unit_cost?: string | number | null;
  reason?: string | null;
  created_at: string;
}

interface AlertItem {
  id: string;
  product_id: string;
  product_name?: string | null;
  product_sku?: string | null;
  unit?: string | null;
  alert_date: string;
  current_stock: string | number;
  reorder_level: string | number;
  status: string;
  resolved_at?: string | null;
}

interface BranchServiceItem {
  id: string;
  service_id: string;
  service?: { name: string };
}

interface ServiceRuleItem {
  id: string;
  product_id: string;
  product_name?: string | null;
  product_sku?: string | null;
  default_quantity: string | number;
  unit: string;
  is_approved: boolean;
  approved_at?: string | null;
  is_active: boolean;
}

export default function InventoryManagementPage() {
  const { token, hasPermission } = useAuth();
  const { activeBranch } = useBranch();

  const canManage = hasPermission("inventory.manage", activeBranch?.id);

  const [activeTab, setActiveTab] = useState<"catalogue" | "history" | "alerts" | "consumption">("catalogue");
  const [statusMsg, setStatusMsg] = useState<{ type: "success" | "error"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  const [products, setProducts] = useState<ProductItem[]>([]);
  const [transactions, setTransactions] = useState<TransactionItem[]>([]);
  const [alerts, setAlerts] = useState<AlertItem[]>([]);
  const [search, setSearch] = useState("");
  const [lowStockOnly, setLowStockOnly] = useState(false);

  // New Product Form
  const [sku, setSku] = useState("");
  const [name, setName] = useState("");
  const [category, setCategory] = useState("hair_care");
  const [unit, setUnit] = useState<(typeof UNITS)[number]>("ml");
  const [costPrice, setCostPrice] = useState("250");
  const [retailPrice, setRetailPrice] = useState("");
  const [reorderLevel, setReorderLevel] = useState("100");
  const [openingStock, setOpeningStock] = useState("500");
  const [supplierName, setSupplierName] = useState("");
  const [isRetail, setIsRetail] = useState(false);

  // Edit Product Metadata Modal / Panel
  const [editingProd, setEditingProd] = useState<ProductItem | null>(null);
  const [editName, setEditName] = useState("");
  const [editReorder, setEditReorder] = useState("");
  const [editCost, setEditCost] = useState("");
  const [editSupplier, setEditSupplier] = useState("");

  // Stock Movement Panel
  const [moveProd, setMoveProd] = useState<ProductItem | null>(null);
  const [moveType, setMoveType] = useState<"purchase" | "adjustment" | "wastage" | "sale" | "consumption">("purchase");
  const [moveQty, setMoveQty] = useState("");
  const [moveReason, setMoveReason] = useState("");

  // History Product Filter
  const [historyProductId, setHistoryProductId] = useState<string>("");

  // Consumption Rules State
  const [branchServices, setBranchServices] = useState<BranchServiceItem[]>([]);
  const [selectedBsId, setSelectedBsId] = useState("");
  const [serviceRules, setServiceRules] = useState<ServiceRuleItem[]>([]);
  const [ruleProductId, setRuleProductId] = useState("");
  const [ruleDefaultQty, setRuleDefaultQty] = useState("20");

  const extractErr = async (res: Response, fallback: string) => {
    try {
      const body = await res.json();
      if (typeof body?.detail === "string") return body.detail;
      if (body?.detail?.message) return body.detail.message;
      if (Array.isArray(body?.detail)) return body.detail.map((d: any) => d.msg).join(", ");
    } catch {
      // ignore
    }
    return fallback;
  };

  const loadInventory = useCallback(async () => {
    if (!token || !activeBranch?.id || !canManage) return;
    try {
      const qs = new URLSearchParams();
      if (search.trim()) qs.set("search", search.trim());
      if (lowStockOnly) qs.set("low_stock_only", "true");

      const [pRes, tRes, aRes, bsRes] = await Promise.all([
        fetch(`${API_BASE_URL}/branches/${activeBranch.id}/products?${qs.toString()}`, {
          headers: { Authorization: `Bearer ${token}` },
        }),
        fetch(
          historyProductId
            ? `${API_BASE_URL}/products/${historyProductId}/transactions`
            : `${API_BASE_URL}/branches/${activeBranch.id}/inventory/transactions`,
          { headers: { Authorization: `Bearer ${token}` } }
        ),
        fetch(`${API_BASE_URL}/branches/${activeBranch.id}/inventory/alerts?include_resolved=true`, {
          headers: { Authorization: `Bearer ${token}` },
        }),
        fetch(`${API_BASE_URL}/branches/${activeBranch.id}/services`, {
          headers: { Authorization: `Bearer ${token}` },
        }),
      ]);

      if (pRes.ok) {
        const pData = await pRes.json();
        setProducts(pData);
        if (!ruleProductId && pData.length > 0) setRuleProductId(pData[0].id);
      }
      if (tRes.ok) setTransactions(await tRes.json());
      if (aRes.ok) setAlerts(await aRes.json());
      if (bsRes.ok) {
        const bsData = await bsRes.json();
        setBranchServices(bsData);
        if (!selectedBsId && bsData.length > 0) setSelectedBsId(bsData[0].id);
      }
    } catch {
      setStatusMsg({ type: "error", text: "Failed to load branch inventory data." });
    }
  }, [token, activeBranch?.id, canManage, search, lowStockOnly, historyProductId, ruleProductId, selectedBsId]);

  const loadServiceRules = useCallback(async (bsId: string) => {
    if (!token || !bsId || !canManage) return;
    try {
      const res = await fetch(`${API_BASE_URL}/branch-services/${bsId}/products`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) setServiceRules(await res.json());
    } catch {
      // ignore
    }
  }, [token, canManage]);

  useEffect(() => {
    loadInventory();
  }, [loadInventory]);

  useEffect(() => {
    if (selectedBsId) loadServiceRules(selectedBsId);
  }, [selectedBsId, loadServiceRules]);

  const handleCreateProduct = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !activeBranch?.id) return;
    setBusy(true);
    setStatusMsg(null);
    try {
      const res = await fetch(`${API_BASE_URL}/branches/${activeBranch.id}/products`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
        body: JSON.stringify({
          sku: sku.trim().toUpperCase(),
          name: name.trim(),
          category: category.trim() || null,
          unit,
          cost_price: Number(costPrice || 0),
          retail_price: retailPrice ? Number(retailPrice) : null,
          reorder_level: Number(reorderLevel || 0),
          opening_stock: Number(openingStock || 0),
          supplier_name: supplierName.trim() || null,
          is_retail: isRetail,
        }),
      });
      if (!res.ok) throw new Error(await extractErr(res, "Failed to create product."));
      setSku("");
      setName("");
      setStatusMsg({ type: "success", text: "Product added to branch inventory with auditable opening stock ledger." });
      await loadInventory();
    } catch (e: any) {
      setStatusMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  const handleSaveMetadata = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !editingProd) return;
    setBusy(true);
    setStatusMsg(null);
    try {
      const res = await fetch(`${API_BASE_URL}/products/${editingProd.id}`, {
        method: "PATCH",
        headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
        body: JSON.stringify({
          name: editName.trim(),
          reorder_level: Number(editReorder),
          cost_price: Number(editCost),
          supplier_name: editSupplier.trim() || null,
        }),
      });
      if (!res.ok) throw new Error(await extractErr(res, "Failed to update product metadata."));
      setEditingProd(null);
      setStatusMsg({ type: "success", text: "Updated product threshold & metadata (stock untouched)." });
      await loadInventory();
    } catch (e: any) {
      setStatusMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  const handleRecordStockMovement = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !moveProd) return;
    setBusy(true);
    setStatusMsg(null);
    try {
      let signedQty = Number(moveQty);
      if (["wastage", "sale", "consumption"].includes(moveType) && signedQty > 0) {
        signedQty = -signedQty;
      }
      const res = await fetch(`${API_BASE_URL}/products/${moveProd.id}/stock`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
        body: JSON.stringify({
          tx_type: moveType,
          quantity: signedQty,
          reason: moveReason.trim() || null,
        }),
      });
      if (!res.ok) throw new Error(await extractErr(res, "Stock movement failed."));
      setMoveProd(null);
      setMoveQty("");
      setMoveReason("");
      setStatusMsg({ type: "success", text: "Recorded auditable stock transaction and updated balance." });
      await loadInventory();
    } catch (e: any) {
      setStatusMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  const handleAddRuleAndSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !selectedBsId || !ruleProductId) return;
    setBusy(true);
    setStatusMsg(null);
    try {
      const merged = [
        ...serviceRules
          .filter((r) => r.is_active && r.product_id !== ruleProductId)
          .map((r) => ({ product_id: r.product_id, default_quantity: Number(r.default_quantity), is_active: true })),
        { product_id: ruleProductId, default_quantity: Number(ruleDefaultQty), is_active: true },
      ];
      const res = await fetch(`${API_BASE_URL}/branch-services/${selectedBsId}/products`, {
        method: "PUT",
        headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
        body: JSON.stringify({ rules: merged }),
      });
      if (!res.ok) throw new Error(await extractErr(res, "Failed to save consumption rule."));
      setServiceRules(await res.json());
      setStatusMsg({ type: "success", text: "Saved consumption rule (Pending Approval before auto-deduction)." });
    } catch (e: any) {
      setStatusMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  const handleApproveServiceRules = async () => {
    if (!token || !selectedBsId) return;
    setBusy(true);
    setStatusMsg(null);
    try {
      const res = await fetch(`${API_BASE_URL}/branch-services/${selectedBsId}/products/approve`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) throw new Error(await extractErr(res, "Failed to approve consumption rules."));
      setServiceRules(await res.json());
      setStatusMsg({ type: "success", text: "Approved consumption rules! Completed treatments will now auto-deduct." });
    } catch (e: any) {
      setStatusMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  if (!activeBranch) {
    return (
      <div className="p-6 rounded-2xl border border-border bg-card text-sm text-muted-foreground">
        Select an active branch in the top bar to manage branch-scoped inventory.
      </div>
    );
  }

  if (!canManage) {
    return (
      <div className="p-6 rounded-2xl border border-border bg-card text-sm text-muted-foreground">
        You need <code>inventory.manage</code> permission for <strong>{activeBranch.name}</strong> to manage inventory.
      </div>
    );
  }

  const openAlerts = alerts.filter((a) => a.status === "open");

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-foreground">
            Inventory & Stock Control ({activeBranch.name})
          </h1>
          <p className="text-sm text-muted-foreground">
            Branch-scoped catalogue, append-only stock ledger, mandatory adjustment reasons, low-stock alerts, and approved consumption rules.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <div className="relative">
            <Search className="w-3.5 h-3.5 absolute left-2.5 top-2.5 text-muted-foreground" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search SKU or name..."
              className="pl-8 pr-3 py-1.5 rounded-lg border border-border bg-card text-xs"
            />
          </div>
          <button
            type="button"
            onClick={() => setLowStockOnly(!lowStockOnly)}
            className={`px-3 py-1.5 rounded-lg border text-xs font-semibold flex items-center gap-1.5 ${
              lowStockOnly
                ? "bg-amber-100 border-amber-300 text-amber-900"
                : "bg-card border-border text-muted-foreground"
            }`}
          >
            <AlertTriangle className="w-3.5 h-3.5" />
            <span>Low Stock ({openAlerts.length})</span>
          </button>
          <button
            type="button"
            onClick={loadInventory}
            className="p-2 rounded-lg border border-border bg-card hover:bg-muted"
            title="Refresh"
          >
            <RefreshCw className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {statusMsg && (
        <div
          className={`flex items-center gap-2.5 px-4 py-3 rounded-xl text-xs font-medium border ${
            statusMsg.type === "success"
              ? "bg-emerald-50 border-emerald-200 text-emerald-800"
              : "bg-red-50 border-red-200 text-red-800"
          }`}
        >
          {statusMsg.type === "success" ? <CheckCircle2 className="w-4 h-4 shrink-0" /> : <AlertCircle className="w-4 h-4 shrink-0" />}
          <span>{statusMsg.text}</span>
        </div>
      )}

      {openAlerts.length > 0 && (
        <div className="p-3.5 rounded-xl border border-amber-300 bg-amber-50/70 flex flex-wrap items-center justify-between gap-2 text-xs text-amber-900">
          <div className="flex items-center gap-2 font-semibold">
            <AlertTriangle className="w-4 h-4 text-amber-700" />
            <span>{openAlerts.length} product(s) at or below reorder threshold in {activeBranch.name}</span>
          </div>
          <button type="button" onClick={() => setActiveTab("alerts")} className="underline font-semibold">
            View Alerts
          </button>
        </div>
      )}

      <div className="flex flex-wrap gap-2 border-b border-border pb-2">
        {[
          { key: "catalogue", label: "Stock Catalogue", icon: Package },
          { key: "history", label: "Transaction History", icon: History },
          { key: "alerts", label: `Low-Stock Alerts (${openAlerts.length})`, icon: AlertTriangle },
          { key: "consumption", label: "Approved Service Consumption", icon: Sliders },
        ].map((t) => {
          const Icon = t.icon;
          const active = activeTab === t.key;
          return (
            <button
              key={t.key}
              type="button"
              onClick={() => setActiveTab(t.key as any)}
              className={`flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-semibold transition-all ${
                active
                  ? "bg-primary text-primary-foreground shadow-sm"
                  : "bg-card text-muted-foreground hover:text-foreground border border-border"
              }`}
            >
              <Icon className="w-4 h-4" />
              <span>{t.label}</span>
            </button>
          );
        })}
      </div>

      {activeTab === "catalogue" && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 text-xs">
          <form onSubmit={handleCreateProduct} className="p-5 rounded-2xl border border-border bg-card space-y-3 h-fit">
            <h3 className="font-semibold text-sm text-foreground">Add Branch Product</h3>
            <div className="grid grid-cols-2 gap-2">
              <input
                type="text"
                value={sku}
                onChange={(e) => setSku(e.target.value)}
                placeholder="SKU (e.g. KER-500)"
                required
                className="px-3 py-2 rounded-lg border border-border bg-background uppercase"
              />
              <select
                value={unit}
                onChange={(e) => setUnit(e.target.value as any)}
                className="px-3 py-2 rounded-lg border border-border bg-background"
              >
                {UNITS.map((u) => (
                  <option key={u} value={u}>
                    Unit: {u} {DISCRETE_UNITS.has(u) ? "(int)" : ""}
                  </option>
                ))}
              </select>
            </div>
            <input
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Product Name (e.g. Moroccan Keratin Serum)"
              required
              className="w-full px-3 py-2 rounded-lg border border-border bg-background"
            />
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="block text-[10px] text-muted-foreground mb-0.5">Cost Price (₹)</label>
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  value={costPrice}
                  onChange={(e) => setCostPrice(e.target.value)}
                  className="w-full px-2.5 py-1.5 rounded-lg border border-border bg-background"
                />
              </div>
              <div>
                <label className="block text-[10px] text-muted-foreground mb-0.5">Retail Price (Optional)</label>
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  value={retailPrice}
                  onChange={(e) => setRetailPrice(e.target.value)}
                  placeholder="Optional"
                  className="w-full px-2.5 py-1.5 rounded-lg border border-border bg-background"
                />
              </div>
              <div>
                <label className="block text-[10px] text-muted-foreground mb-0.5">Opening Stock</label>
                <input
                  type="number"
                  step={DISCRETE_UNITS.has(unit) ? "1" : "0.001"}
                  min="0"
                  value={openingStock}
                  onChange={(e) => setOpeningStock(e.target.value)}
                  className="w-full px-2.5 py-1.5 rounded-lg border border-border bg-background"
                />
              </div>
              <div>
                <label className="block text-[10px] text-muted-foreground mb-0.5">Low-Stock Threshold</label>
                <input
                  type="number"
                  step={DISCRETE_UNITS.has(unit) ? "1" : "0.001"}
                  min="0"
                  value={reorderLevel}
                  onChange={(e) => setReorderLevel(e.target.value)}
                  className="w-full px-2.5 py-1.5 rounded-lg border border-border bg-background"
                />
              </div>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <input
                type="text"
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                placeholder="Category"
                className="px-2.5 py-1.5 rounded-lg border border-border bg-background"
              />
              <input
                type="text"
                value={supplierName}
                onChange={(e) => setSupplierName(e.target.value)}
                placeholder="Supplier name"
                className="px-2.5 py-1.5 rounded-lg border border-border bg-background"
              />
            </div>
            <label className="flex items-center gap-2 text-[11px] cursor-pointer">
              <input type="checkbox" checked={isRetail} onChange={(e) => setIsRetail(e.target.checked)} />
              <span>Available for retail sale</span>
            </label>
            <button type="submit" disabled={busy} className="w-full py-2.5 rounded-xl bg-primary text-primary-foreground font-semibold flex items-center justify-center gap-1.5 disabled:opacity-50">
              <Plus className="w-3.5 h-3.5" /> Add Product
            </button>
          </form>

          <div className="lg:col-span-2 space-y-4">
            {moveProd && (
              <form onSubmit={handleRecordStockMovement} className="p-4 rounded-2xl border border-primary/40 bg-card space-y-3">
                <div className="flex items-center justify-between">
                  <h4 className="font-semibold text-sm text-foreground">
                    Record Stock Movement: {moveProd.name} ({moveProd.current_stock} {moveProd.unit})
                  </h4>
                  <button type="button" onClick={() => setMoveProd(null)} className="text-muted-foreground hover:text-foreground">
                    Close
                  </button>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                  <select
                    value={moveType}
                    onChange={(e) => setMoveType(e.target.value as any)}
                    className="px-3 py-2 rounded-lg border border-border bg-background"
                  >
                    <option value="purchase">Purchase / Restock (+)</option>
                    <option value="adjustment">Manual Adjustment (+/-)</option>
                    <option value="wastage">Wastage / Damage (-)</option>
                    <option value="sale">Retail Sale (-)</option>
                    <option value="consumption">Manual Consumption (-)</option>
                  </select>
                  <input
                    type="number"
                    step={DISCRETE_UNITS.has(moveProd.unit) ? "1" : "0.001"}
                    value={moveQty}
                    onChange={(e) => setMoveQty(e.target.value)}
                    placeholder={moveType === "adjustment" ? "Signed qty (e.g. -5 or 10)" : "Quantity"}
                    required
                    className="px-3 py-2 rounded-lg border border-border bg-background"
                  />
                  <input
                    type="text"
                    value={moveReason}
                    onChange={(e) => setMoveReason(e.target.value)}
                    placeholder={moveType === "adjustment" || moveType === "wastage" ? "Reason (Mandatory)" : "Reason / Reference"}
                    required={moveType === "adjustment" || moveType === "wastage"}
                    className="px-3 py-2 rounded-lg border border-border bg-background"
                  />
                </div>
                <button type="submit" disabled={busy} className="px-4 py-2 rounded-lg bg-primary text-primary-foreground font-semibold">
                  Commit Ledger Movement
                </button>
              </form>
            )}

            {editingProd && (
              <form onSubmit={handleSaveMetadata} className="p-4 rounded-2xl border border-border bg-card space-y-3">
                <div className="flex items-center justify-between">
                  <h4 className="font-semibold text-sm text-foreground">
                    Edit Metadata & Threshold: {editingProd.sku} (Stock edits via Ledger only)
                  </h4>
                  <button type="button" onClick={() => setEditingProd(null)} className="text-muted-foreground hover:text-foreground">
                    Cancel
                  </button>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-4 gap-2">
                  <input type="text" value={editName} onChange={(e) => setEditName(e.target.value)} required className="px-2.5 py-1.5 rounded-lg border border-border bg-background" />
                  <input type="number" step="0.001" min="0" value={editReorder} onChange={(e) => setEditReorder(e.target.value)} required placeholder="Reorder threshold" className="px-2.5 py-1.5 rounded-lg border border-border bg-background" />
                  <input type="number" step="0.01" min="0" value={editCost} onChange={(e) => setEditCost(e.target.value)} required placeholder="Cost price" className="px-2.5 py-1.5 rounded-lg border border-border bg-background" />
                  <input type="text" value={editSupplier} onChange={(e) => setEditSupplier(e.target.value)} placeholder="Supplier" className="px-2.5 py-1.5 rounded-lg border border-border bg-background" />
                </div>
                <button type="submit" disabled={busy} className="px-4 py-1.5 rounded-lg bg-primary text-primary-foreground font-semibold">
                  Save Metadata
                </button>
              </form>
            )}

            <div className="space-y-2.5">
              {products.length === 0 ? (
                <div className="p-6 rounded-2xl border border-border bg-card text-center text-muted-foreground">
                  No inventory products in {activeBranch.name} yet.
                </div>
              ) : (
                products.map((p) => (
                  <div
                    key={p.id}
                    className={`p-4 rounded-2xl border bg-card flex flex-col sm:flex-row sm:items-center justify-between gap-3 ${
                      p.is_low_stock ? "border-amber-300 bg-amber-50/20" : "border-border"
                    }`}
                  >
                    <div className="space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-semibold text-sm text-foreground">{p.name}</span>
                        <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-muted">{p.sku}</span>
                        {p.is_low_stock && (
                          <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-amber-100 text-amber-900 border border-amber-300 flex items-center gap-1">
                            <AlertTriangle className="w-2.5 h-2.5" /> LOW STOCK
                          </span>
                        )}
                      </div>
                      <p className="text-[11px] text-muted-foreground">
                        Stock: <strong className="text-foreground">{p.current_stock} {p.unit}</strong> • Threshold: {p.reorder_level} {p.unit} • Cost: ₹{p.cost_price}
                        {p.supplier_name ? ` • Supplier: ${p.supplier_name}` : ""}
                      </p>
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => {
                          setMoveProd(p);
                          setMoveType("purchase");
                          setMoveQty("");
                          setMoveReason("");
                        }}
                        className="px-2.5 py-1.5 rounded-lg bg-primary text-primary-foreground font-semibold flex items-center gap-1"
                      >
                        <ArrowUpDown className="w-3 h-3" /> Stock Move
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setEditingProd(p);
                          setEditName(p.name);
                          setEditReorder(String(p.reorder_level));
                          setEditCost(String(p.cost_price));
                          setEditSupplier(p.supplier_name || "");
                        }}
                        className="px-2.5 py-1.5 rounded-lg border border-border hover:bg-muted flex items-center gap-1"
                      >
                        <Edit3 className="w-3 h-3" /> Edit
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setHistoryProductId(p.id);
                          setActiveTab("history");
                        }}
                        className="px-2.5 py-1.5 rounded-lg border border-border hover:bg-muted flex items-center gap-1"
                      >
                        <History className="w-3 h-3" /> Ledger
                      </button>
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}

      {activeTab === "history" && (
        <div className="p-5 rounded-2xl border border-border bg-card space-y-4 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="font-semibold text-sm text-foreground">Append-Only Inventory Ledger</h3>
            <select
              value={historyProductId}
              onChange={(e) => setHistoryProductId(e.target.value)}
              className="px-3 py-1.5 rounded-lg border border-border bg-background"
            >
              <option value="">All Branch Products</option>
              {products.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} ({p.sku})
                </option>
              ))}
            </select>
          </div>
          {transactions.length === 0 ? (
            <p className="text-muted-foreground">No inventory movements recorded yet.</p>
          ) : (
            <div className="divide-y divide-border border border-border rounded-xl overflow-hidden">
              {transactions.map((t) => (
                <div key={t.id} className="p-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                  <div>
                    <p className="font-semibold text-foreground">
                      <span className="uppercase mr-2 px-1.5 py-0.5 rounded bg-muted text-[10px]">{t.tx_type}</span>
                      {t.product_name} ({t.product_sku})
                    </p>
                    <p className="text-[11px] text-muted-foreground">
                      {t.reason || "No reason"} • {new Date(t.created_at).toLocaleString()}
                    </p>
                  </div>
                  <div className="text-right">
                    <p className={`font-bold ${Number(t.quantity) > 0 ? "text-emerald-700" : "text-red-700"}`}>
                      {Number(t.quantity) > 0 ? `+${t.quantity}` : t.quantity} {t.unit}
                    </p>
                    <p className="text-[11px] text-muted-foreground">Balance after: {t.balance_after} {t.unit}</p>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {activeTab === "alerts" && (
        <div className="p-5 rounded-2xl border border-border bg-card space-y-3 text-xs">
          <h3 className="font-semibold text-sm text-foreground">Low-Stock Threshold Alerts</h3>
          {alerts.length === 0 ? (
            <p className="text-muted-foreground">No low-stock alerts recorded for {activeBranch.name}.</p>
          ) : (
            <div className="divide-y divide-border border border-border rounded-xl overflow-hidden">
              {alerts.map((a) => (
                <div key={a.id} className="p-3 flex items-center justify-between">
                  <div>
                    <p className="font-semibold text-foreground">
                      {a.product_name} ({a.product_sku})
                    </p>
                    <p className="text-[11px] text-muted-foreground">
                      Alert date: {a.alert_date} • Stock: {a.current_stock} {a.unit} (Threshold: {a.reorder_level} {a.unit})
                    </p>
                  </div>
                  <span
                    className={`px-2.5 py-1 rounded-full text-[10px] font-semibold uppercase ${
                      a.status === "open"
                        ? "bg-amber-100 text-amber-900 border border-amber-300"
                        : "bg-emerald-50 text-emerald-800 border border-emerald-200"
                    }`}
                  >
                    {a.status}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {activeTab === "consumption" && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 text-xs">
          <form onSubmit={handleAddRuleAndSave} className="p-5 rounded-2xl border border-border bg-card space-y-3 h-fit">
            <h3 className="font-semibold text-sm text-foreground">Define Service Consumption Rule</h3>
            <div>
              <label className="block text-[11px] text-muted-foreground mb-1">Branch Service</label>
              <select
                value={selectedBsId}
                onChange={(e) => setSelectedBsId(e.target.value)}
                className="w-full px-3 py-2 rounded-lg border border-border bg-background"
              >
                {branchServices.map((bs) => (
                  <option key={bs.id} value={bs.id}>
                    {bs.service?.name || bs.service_id}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-[11px] text-muted-foreground mb-1">Product</label>
              <select
                value={ruleProductId}
                onChange={(e) => setRuleProductId(e.target.value)}
                className="w-full px-3 py-2 rounded-lg border border-border bg-background"
              >
                {products.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} ({p.unit})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-[11px] text-muted-foreground mb-1">Default Quantity Consumed / Service</label>
              <input
                type="number"
                step="0.001"
                min="0.001"
                value={ruleDefaultQty}
                onChange={(e) => setRuleDefaultQty(e.target.value)}
                required
                className="w-full px-3 py-2 rounded-lg border border-border bg-background"
              />
            </div>
            <button type="submit" disabled={busy || !selectedBsId || !ruleProductId} className="w-full py-2 rounded-xl bg-primary text-primary-foreground font-semibold disabled:opacity-50">
              Save Rule (Pending Approval)
            </button>
          </form>

          <div className="lg:col-span-2 p-5 rounded-2xl border border-border bg-card space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="font-semibold text-sm text-foreground">Configured Rules for Selected Service</h3>
                <p className="text-[11px] text-muted-foreground">
                  Automatic deduction on appointment completion ONLY fires for explicitly <strong>Approved</strong> rules.
                </p>
              </div>
              {serviceRules.length > 0 && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={handleApproveServiceRules}
                  className="px-3.5 py-2 rounded-lg bg-emerald-600 text-white hover:bg-emerald-700 font-semibold flex items-center gap-1.5"
                >
                  <ShieldCheck className="w-3.5 h-3.5" /> Approve Rules
                </button>
              )}
            </div>
            {serviceRules.length === 0 ? (
              <p className="text-muted-foreground">No consumption rules defined for this service.</p>
            ) : (
              <div className="divide-y divide-border border border-border rounded-xl overflow-hidden">
                {serviceRules.map((r) => (
                  <div key={r.id} className="p-3 flex items-center justify-between">
                    <div>
                      <p className="font-semibold text-foreground">
                        {r.product_name} ({r.product_sku})
                      </p>
                      <p className="text-[11px] text-muted-foreground">
                        Default consumption: {r.default_quantity} {r.unit} per treatment
                      </p>
                    </div>
                    <span
                      className={`px-2.5 py-1 rounded-full text-[10px] font-semibold border ${
                        r.is_approved
                          ? "bg-emerald-50 text-emerald-800 border-emerald-200"
                          : "bg-amber-50 text-amber-800 border-amber-200"
                      }`}
                    >
                      {r.is_approved ? "Approved" : "Pending Approval"}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
