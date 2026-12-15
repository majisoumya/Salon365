"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { ConfirmModal } from "@/components/confirm-modal";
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
  Boxes,
  Edit3,
  History,
  Lock,
  Package,
  Plus,
  RefreshCw,
  Save,
  Search,
} from "lucide-react";

interface ProductRow {
  id: string;
  sku: string;
  name: string;
  category?: string | null;
  unit: string;
  reorder_level: string | number;
  current_stock: string | number;
  supplier_name?: string | null;
  is_low_stock: boolean;
  is_active: boolean;
}

interface StockTransactionRow {
  id: string;
  product_id: string;
  product_name?: string | null;
  product_sku?: string | null;
  tx_type: string;
  quantity: string | number;
  balance_after: string | number;
  reason?: string | null;
  created_at: string;
}

export default function BranchInventoryPage() {
  const { activeBranch, hasPermission, apiFetch } = usePortalAuth();
  const branchId = activeBranch?.id;
  const canManage = hasPermission("inventory.manage", branchId);

  const [products, setProducts] = useState<ProductRow[]>([]);
  const [transactions, setTransactions] = useState<StockTransactionRow[]>([]);
  const [search, setSearch] = useState("");
  const [lowStockOnly, setLowStockOnly] = useState(false);
  const [selected, setSelected] = useState<ProductRow | null>(null);
  const [detailTab, setDetailTab] = useState<"movement" | "edit" | "history">("movement");

  // Stock movement form
  const [txType, setTxType] = useState<"purchase" | "consumption" | "adjustment" | "wastage">("purchase");
  const [txQty, setTxQty] = useState("1");
  const [txReason, setTxReason] = useState("");

  // Edit metadata form
  const [editName, setEditName] = useState("");
  const [editCategory, setEditCategory] = useState("");
  const [editReorder, setEditReorder] = useState("0");
  const [editSupplier, setEditSupplier] = useState("");

  // Add product form
  const [showAdd, setShowAdd] = useState(false);
  const [sku, setSku] = useState("");
  const [prodName, setProdName] = useState("");
  const [category, setCategory] = useState("");
  const [supplierName, setSupplierName] = useState("");
  const [unit, setUnit] = useState("bottles");
  const [openingStock, setOpeningStock] = useState("0");
  const [reorderLevel, setReorderLevel] = useState("2");

  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [msg, setMsg] = useState<{ type: "success" | "error"; text: string } | null>(null);
  const [deactivateTarget, setDeactivateTarget] = useState<ProductRow | null>(null);

  const syncSelectedForm = useCallback((p: ProductRow | null) => {
    setSelected(p);
    if (p) {
      setEditName(p.name || "");
      setEditCategory(p.category || "");
      setEditReorder(String(p.reorder_level ?? 0));
      setEditSupplier(p.supplier_name || "");
    }
  }, []);

  const loadProducts = useCallback(async () => {
    if (!branchId || !canManage) {
      setIsLoading(false);
      return;
    }
    setIsLoading(true);
    try {
      const params = new URLSearchParams();
      if (search.trim()) params.set("search", search.trim());
      if (lowStockOnly) params.set("low_stock_only", "true");
      const qs = params.toString() ? `?${params.toString()}` : "";

      const [prodRes, txRes] = await Promise.all([
        apiFetch(`/branches/${branchId}/products${qs}`),
        apiFetch(`/branches/${branchId}/inventory/transactions?limit=50`),
      ]);
      if (prodRes.ok) {
        const data: ProductRow[] = await prodRes.json();
        setProducts(data);
        setSelected((prev) => {
          if (!prev) {
            if (data.length > 0) {
              setEditName(data[0].name || "");
              setEditCategory(data[0].category || "");
              setEditReorder(String(data[0].reorder_level ?? 0));
              setEditSupplier(data[0].supplier_name || "");
              return data[0];
            }
            return null;
          }
          const updated = data.find((x) => x.id === prev.id) || data[0] || null;
          if (updated) {
            setEditName(updated.name || "");
            setEditCategory(updated.category || "");
            setEditReorder(String(updated.reorder_level ?? 0));
            setEditSupplier(updated.supplier_name || "");
          }
          return updated;
        });
      }
      if (txRes.ok) {
        setTransactions(await txRes.json());
      }
    } finally {
      setIsLoading(false);
    }
  }, [branchId, canManage, search, lowStockOnly, apiFetch]);

  useEffect(() => {
    loadProducts();
  }, [loadProducts]);

  const stats = useMemo(() => {
    const lowCount = products.filter((p) => p.is_low_stock).length;
    const totalUnits = products.reduce((sum, p) => sum + Number(p.current_stock || 0), 0);
    return { total: products.length, lowCount, totalUnits };
  }, [products]);

  const selectedTransactions = useMemo(
    () => (selected ? transactions.filter((t) => t.product_id === selected.id) : []),
    [transactions, selected]
  );

  if (!canManage) {
    return (
      <PortalCard className="p-8 text-center space-y-2 border-amber-200 bg-amber-50/40">
        <Lock className="w-8 h-8 text-amber-600 mx-auto" />
        <h1 className="text-base font-bold text-foreground">Access Denied</h1>
        <p className="text-xs text-muted-foreground">
          Missing <code>inventory.manage</code> permission for {activeBranch?.name || "this branch"}.
        </p>
      </PortalCard>
    );
  }

  const handleCreateProduct = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!branchId || !sku.trim() || !prodName.trim()) return;
    setIsSaving(true);
    setMsg(null);
    try {
      const res = await apiFetch(`/branches/${branchId}/products`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          sku: sku.trim().toUpperCase(),
          name: prodName.trim(),
          category: category.trim() || undefined,
          supplier_name: supplierName.trim() || undefined,
          unit,
          opening_stock: Number(openingStock || 0),
          reorder_level: Number(reorderLevel || 0),
        }),
      });
      if (res.ok) {
        const created: ProductRow = await res.json();
        setSku("");
        setProdName("");
        setCategory("");
        setSupplierName("");
        setShowAdd(false);
        syncSelectedForm(created);
        await loadProducts();
        setMsg({ type: "success", text: `Added "${created.name}" (${created.sku}) to branch inventory.` });
      } else {
        const err = await res.json().catch(() => ({}));
        setMsg({ type: "error", text: err?.error?.message || err?.detail || "Failed to add product." });
      }
    } finally {
      setIsSaving(false);
    }
  };

  const handleStockMove = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selected) return;
    const rawQty = Number(txQty || 0);
    if (!rawQty || Number.isNaN(rawQty)) {
      setMsg({ type: "error", text: "Enter a valid non-zero quantity." });
      return;
    }
    const signedQty =
      txType === "consumption" || txType === "wastage" ? -Math.abs(rawQty) : rawQty;
    if (Number(selected.current_stock) + signedQty < 0) {
      setMsg({ type: "error", text: "Stock cannot go below zero." });
      return;
    }
    setIsSaving(true);
    setMsg(null);
    try {
      const res = await apiFetch(`/products/${selected.id}/stock`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          tx_type: txType,
          quantity: signedQty,
          reason: txReason.trim() || "Branch Manager stock update",
        }),
      });
      if (res.ok) {
        setTxReason("");
        await loadProducts();
        setMsg({ type: "success", text: `Recorded ${txType} for ${selected.name}.` });
      } else {
        const err = await res.json().catch(() => ({}));
        setMsg({ type: "error", text: err?.error?.message || err?.detail || "Stock update failed." });
      }
    } finally {
      setIsSaving(false);
    }
  };

  const handleUpdateProduct = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selected || !editName.trim()) return;
    setIsSaving(true);
    setMsg(null);
    try {
      const res = await apiFetch(`/products/${selected.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: editName.trim(),
          category: editCategory.trim() || null,
          reorder_level: Number(editReorder || 0),
          supplier_name: editSupplier.trim() || null,
        }),
      });
      if (res.ok) {
        const updated: ProductRow = await res.json();
        syncSelectedForm(updated);
        await loadProducts();
        setMsg({ type: "success", text: `Updated "${updated.name}" metadata.` });
      } else {
        const err = await res.json().catch(() => ({}));
        setMsg({ type: "error", text: err?.error?.message || err?.detail || "Failed to update product." });
      }
    } finally {
      setIsSaving(false);
    }
  };

  const handleDeactivate = async () => {
    if (!deactivateTarget) return;
    setIsSaving(true);
    try {
      const res = await apiFetch(`/products/${deactivateTarget.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ is_active: false }),
      });
      if (res.ok) {
        setDeactivateTarget(null);
        setSelected(null);
        await loadProducts();
        setMsg({ type: "success", text: "Product deactivated while preserving transaction history." });
      }
    } finally {
      setIsSaving(false);
    }
  };

  return (
    <div className="space-y-6">
      <PortalPageHeader
        title="Branch Inventory & Stock"
        description="Track branch stock levels, restocks, consumption, supplier metadata, and low-stock alerts."
        badge={<PortalBadge variant="primary">{activeBranch?.name}</PortalBadge>}
        actions={
          <>
            <PortalButton variant="outline" onClick={loadProducts} disabled={isLoading}>
              <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
              Refresh
            </PortalButton>
            <PortalButton onClick={() => setShowAdd((p) => !p)}>
              <Plus className="w-3.5 h-3.5" />
              Add Product
            </PortalButton>
          </>
        }
      />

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

      {isLoading ? (
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          {[1, 2, 3].map((n) => (
            <PortalSkeletonCard key={n} />
          ))}
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <PortalStatCard
            title="Active Products"
            value={stats.total}
            period={activeBranch?.name || "Branch Scope"}
            icon={<Package className="w-4 h-4" />}
          />
          <PortalStatCard
            title="Low Stock Alerts"
            value={stats.lowCount}
            trend={stats.lowCount > 0 ? "down" : "up"}
            change={stats.lowCount > 0 ? "Needs restock" : "Healthy"}
            period="At or below reorder level"
            icon={<AlertTriangle className="w-4 h-4" />}
          />
          <PortalStatCard
            title="Total Units On Hand"
            value={stats.totalUnits.toLocaleString("en-IN")}
            period={`${transactions.length} recent movements`}
            icon={<Boxes className="w-4 h-4" />}
          />
        </div>
      )}

      {showAdd && (
        <PortalCard className="p-5">
          <form onSubmit={handleCreateProduct} className="grid grid-cols-1 sm:grid-cols-3 lg:grid-cols-6 gap-3 items-end">
            <div className="space-y-1">
              <label className="text-xs font-semibold text-foreground">SKU</label>
              <PortalInput required value={sku} onChange={(e) => setSku(e.target.value)} placeholder="SHMP-01" />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-semibold text-foreground">Product Name</label>
              <PortalInput required value={prodName} onChange={(e) => setProdName(e.target.value)} />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-semibold text-foreground">Category / Supplier</label>
              <div className="flex gap-1.5">
                <PortalInput value={category} onChange={(e) => setCategory(e.target.value)} placeholder="Haircare" />
                <PortalInput value={supplierName} onChange={(e) => setSupplierName(e.target.value)} placeholder="Supplier" />
              </div>
            </div>
            <div className="space-y-1">
              <label className="text-xs font-semibold text-foreground">Unit</label>
              <select
                value={unit}
                onChange={(e) => setUnit(e.target.value)}
                className="w-full rounded-xl border border-input bg-background px-3 py-2.5 text-xs text-foreground"
              >
                {["bottles", "pcs", "ml", "g", "L", "kg", "tubes", "kits"].map((u) => (
                  <option key={u} value={u}>
                    {u}
                  </option>
                ))}
              </select>
            </div>
            <div className="space-y-1">
              <label className="text-xs font-semibold text-foreground">Opening / Reorder</label>
              <div className="flex gap-1.5">
                <PortalInput type="number" min="0" value={openingStock} onChange={(e) => setOpeningStock(e.target.value)} />
                <PortalInput type="number" min="0" value={reorderLevel} onChange={(e) => setReorderLevel(e.target.value)} />
              </div>
            </div>
            <PortalButton type="submit" disabled={isSaving}>
              Create Product
            </PortalButton>
          </form>
        </PortalCard>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <PortalCard className="p-4 space-y-3">
          <div className="flex items-center gap-2">
            <div className="relative flex-1">
              <Search className="w-3.5 h-3.5 absolute left-3 top-3 text-muted-foreground" />
              <PortalInput
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search SKU or product..."
                className="pl-8 py-2 text-xs"
              />
            </div>
            <PortalButton
              variant={lowStockOnly ? "primary" : "outline"}
              onClick={() => setLowStockOnly((p) => !p)}
              className="px-3 py-2"
            >
              Low
            </PortalButton>
          </div>
          <div className="space-y-1.5 max-h-[500px] overflow-y-auto">
            {isLoading ? (
              <p className="text-xs text-muted-foreground py-6 text-center">Loading...</p>
            ) : products.length === 0 ? (
              <p className="text-xs text-muted-foreground py-6 text-center">No inventory products.</p>
            ) : (
              products.map((p) => (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => syncSelectedForm(p)}
                  className={`w-full text-left p-3 rounded-xl border text-xs transition-all space-y-1 cursor-pointer ${
                    selected?.id === p.id
                      ? "bg-primary/10 border-primary/40"
                      : "bg-card hover:bg-muted/60 border-border"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-bold text-foreground truncate">{p.name}</span>
                    {p.is_low_stock && (
                      <PortalBadge variant="warning">
                        <AlertTriangle className="w-3 h-3" /> Low
                      </PortalBadge>
                    )}
                  </div>
                  <p className="text-[11px] text-muted-foreground">
                    {p.sku} · Stock: {p.current_stock} {p.unit}
                    {p.category ? ` · ${p.category}` : ""}
                  </p>
                </button>
              ))
            )}
          </div>
        </PortalCard>

        <PortalCard className="lg:col-span-2 p-5 space-y-4">
          {!selected ? (
            <div className="py-12 text-center text-xs text-muted-foreground">
              Select a product to record stock movements, edit metadata, or view history.
            </div>
          ) : (
            <>
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-border pb-3">
                <div className="flex items-center gap-2">
                  <Package className="w-4 h-4 text-primary" />
                  <div>
                    <h2 className="text-sm font-bold text-foreground">{selected.name}</h2>
                    <p className="text-[11px] text-muted-foreground">
                      SKU: {selected.sku} · Stock: {selected.current_stock} {selected.unit} · Reorder:{" "}
                      {selected.reorder_level}
                      {selected.supplier_name ? ` · Supplier: ${selected.supplier_name}` : ""}
                    </p>
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <div className="inline-flex rounded-lg border border-border p-0.5 bg-muted/40">
                    {[
                      { id: "movement", label: "Stock", icon: Boxes },
                      { id: "edit", label: "Edit", icon: Edit3 },
                      { id: "history", label: "History", icon: History },
                    ].map((t) => (
                      <button
                        key={t.id}
                        type="button"
                        onClick={() => setDetailTab(t.id as any)}
                        className={`px-2.5 py-1 rounded-md text-[11px] font-semibold flex items-center gap-1 cursor-pointer ${
                          detailTab === t.id
                            ? "bg-card text-foreground shadow-sm"
                            : "text-muted-foreground"
                        }`}
                      >
                        <t.icon className="w-3 h-3" />
                        {t.label}
                      </button>
                    ))}
                  </div>
                  <PortalButton variant="outline" onClick={() => setDeactivateTarget(selected)}>
                    Deactivate
                  </PortalButton>
                </div>
              </div>

              {detailTab === "movement" && (
                <form onSubmit={handleStockMove} className="space-y-3 max-w-lg">
                  <h3 className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
                    Record Stock Movement
                  </h3>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <select
                      value={txType}
                      onChange={(e) => setTxType(e.target.value as any)}
                      className="rounded-xl border border-input bg-background px-3 py-2 text-xs text-foreground"
                    >
                      <option value="purchase">Restock / Purchase (+)</option>
                      <option value="consumption">Salon Usage (-)</option>
                      <option value="wastage">Damage / Wastage (-)</option>
                      <option value="adjustment">Audit Adjustment (+/-)</option>
                    </select>
                    <PortalInput
                      type="number"
                      step="0.01"
                      required
                      value={txQty}
                      onChange={(e) => setTxQty(e.target.value)}
                      placeholder="Quantity"
                    />
                  </div>
                  <PortalInput
                    value={txReason}
                    onChange={(e) => setTxReason(e.target.value)}
                    placeholder="Reason / Note"
                  />
                  <PortalButton type="submit" disabled={isSaving}>
                    {isSaving ? "Recording..." : "Submit Movement"}
                  </PortalButton>
                </form>
              )}

              {detailTab === "edit" && (
                <form onSubmit={handleUpdateProduct} className="space-y-3 max-w-lg">
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div className="space-y-1">
                      <label className="text-xs font-semibold text-foreground">Product Name</label>
                      <PortalInput required value={editName} onChange={(e) => setEditName(e.target.value)} />
                    </div>
                    <div className="space-y-1">
                      <label className="text-xs font-semibold text-foreground">Category</label>
                      <PortalInput value={editCategory} onChange={(e) => setEditCategory(e.target.value)} />
                    </div>
                    <div className="space-y-1">
                      <label className="text-xs font-semibold text-foreground">Reorder Level</label>
                      <PortalInput
                        type="number"
                        min="0"
                        value={editReorder}
                        onChange={(e) => setEditReorder(e.target.value)}
                      />
                    </div>
                    <div className="space-y-1">
                      <label className="text-xs font-semibold text-foreground">Supplier Name</label>
                      <PortalInput value={editSupplier} onChange={(e) => setEditSupplier(e.target.value)} />
                    </div>
                  </div>
                  <PortalButton type="submit" disabled={isSaving}>
                    <Save className="w-3.5 h-3.5" />
                    {isSaving ? "Saving..." : "Save Product Details"}
                  </PortalButton>
                </form>
              )}

              {detailTab === "history" && (
                <div className="space-y-2 max-h-[340px] overflow-y-auto">
                  {selectedTransactions.length === 0 ? (
                    <p className="text-xs text-muted-foreground py-6 text-center">
                      No stock transactions recorded for this item yet.
                    </p>
                  ) : (
                    selectedTransactions.map((tx) => (
                      <div
                        key={tx.id}
                        className="flex items-center justify-between p-3 rounded-xl border border-border bg-muted/40 text-xs"
                      >
                        <div>
                          <p className="font-semibold text-foreground capitalize">
                            {tx.tx_type.replace("_", " ")} ·{" "}
                            <span className="font-mono">
                              {Number(tx.quantity) > 0 ? `+${tx.quantity}` : tx.quantity}
                            </span>
                          </p>
                          <p className="text-[11px] text-muted-foreground">
                            {tx.reason || "Inventory log"} · Balance: {tx.balance_after}
                          </p>
                        </div>
                        <span className="text-[11px] text-muted-foreground">
                          {new Date(tx.created_at).toLocaleString()}
                        </span>
                      </div>
                    ))
                  )}
                </div>
              )}
            </>
          )}
        </PortalCard>
      </div>

      <ConfirmModal
        isOpen={Boolean(deactivateTarget)}
        title={`Deactivate "${deactivateTarget?.name}"?`}
        description="Deactivating hides this product from active branch stock while preserving transaction history."
        confirmText="Deactivate Product"
        variant="destructive"
        isLoading={isSaving}
        onClose={() => setDeactivateTarget(null)}
        onConfirm={handleDeactivate}
      />
    </div>
  );
}
