"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  extractApiError,
  PortalBadge,
  PortalButton,
  PortalCard,
  PortalInput,
  usePortalAuth,
} from "@salon360/portal-shared";
import { Lock, Plus, RefreshCw, Save, Search, User } from "lucide-react";

interface CustomerRow {
  id: string;
  full_name: string;
  phone_e164?: string;
  phone?: string;
  email?: string;
  total_visits?: number;
}

export default function BranchCustomersPage() {
  const { activeBranch, hasPermission, apiFetch } = usePortalAuth();
  const branchId = activeBranch?.id;
  const canRead = hasPermission("customers.read", branchId);
  const canWrite = hasPermission("customers.write", branchId);

  const [customers, setCustomers] = useState<CustomerRow[]>([]);
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<CustomerRow | null>(null);
  const [editName, setEditName] = useState("");
  const [editPhone, setEditPhone] = useState("");
  const [editEmail, setEditEmail] = useState("");

  const [showAdd, setShowAdd] = useState(false);
  const [newName, setNewName] = useState("");
  const [newPhone, setNewPhone] = useState("");
  const [newEmail, setNewEmail] = useState("");

  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [msg, setMsg] = useState<{ type: "success" | "error"; text: string } | null>(null);

  const loadCustomers = useCallback(async () => {
    if (!canRead) {
      setIsLoading(false);
      return;
    }
    setIsLoading(true);
    try {
      const q = search.trim() ? `&search=${encodeURIComponent(search.trim())}` : "";
      const res = await apiFetch(`/customers?limit=50${q}`);
      if (res.ok) {
        const data: CustomerRow[] = await res.json();
        setCustomers(data);
      }
    } finally {
      setIsLoading(false);
    }
  }, [canRead, search, apiFetch]);

  useEffect(() => {
    loadCustomers();
  }, [loadCustomers]);

  if (!canRead) {
    return (
      <PortalCard className="p-8 text-center space-y-2 border-amber-200 bg-amber-50/40">
        <Lock className="w-8 h-8 text-amber-600 mx-auto" />
        <h1 className="text-base font-bold text-slate-900">Access Denied</h1>
        <p className="text-xs text-slate-600">
          Missing <code>customers.read</code> permission for {activeBranch?.name || "this branch"}.
        </p>
      </PortalCard>
    );
  }

  const handleSelect = (c: CustomerRow) => {
    setSelected(c);
    setEditName(c.full_name || "");
    setEditPhone(c.phone_e164 || c.phone || "");
    setEditEmail(c.email || "");
    setMsg(null);
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!canWrite || !newName.trim() || !newPhone.trim()) return;
    setIsSaving(true);
    setMsg(null);
    try {
      const res = await apiFetch("/customers", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          full_name: newName.trim(),
          phone_e164: newPhone.trim(),
          email: newEmail.trim() || undefined,
          source: "walk_in",
          preferred_branch_id: branchId || undefined,
        }),
      });
      if (res.ok) {
        setNewName("");
        setNewPhone("");
        setNewEmail("");
        setShowAdd(false);
        await loadCustomers();
        setMsg({ type: "success", text: "Customer record created." });
      } else {
        setMsg({ type: "error", text: await extractApiError(res, "Failed to create customer.") });
      }
    } finally {
      setIsSaving(false);
    }
  };

  const handleUpdate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!canWrite || !selected) return;
    setIsSaving(true);
    setMsg(null);
    try {
      const res = await apiFetch(`/customers/${selected.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          full_name: editName.trim(),
          phone_e164: editPhone.trim(),
          email: editEmail.trim() || undefined,
        }),
      });
      if (res.ok) {
        const updated: CustomerRow = await res.json();
        setSelected(updated);
        await loadCustomers();
        setMsg({ type: "success", text: "Customer profile updated." });
      } else {
        setMsg({ type: "error", text: await extractApiError(res, "Failed to update customer.") });
      }
    } finally {
      setIsSaving(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-4 border-b border-slate-200">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-xl font-bold text-slate-900">Customer Lookup &amp; Records</h1>
            <PortalBadge variant="primary">{activeBranch?.name}</PortalBadge>
          </div>
          <p className="text-xs text-slate-500 mt-0.5">
            Search client profiles, contact numbers, and visit history.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <PortalButton variant="outline" onClick={loadCustomers} disabled={isLoading}>
            <RefreshCw className="w-3.5 h-3.5 mr-1.5" />
            Refresh
          </PortalButton>
          {canWrite && (
            <PortalButton onClick={() => setShowAdd((p) => !p)}>
              <Plus className="w-3.5 h-3.5 mr-1.5" />
              New Customer
            </PortalButton>
          )}
        </div>
      </div>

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

      {showAdd && canWrite && (
        <PortalCard className="p-5">
          <form onSubmit={handleCreate} className="grid grid-cols-1 sm:grid-cols-4 gap-3 items-end">
            <div className="space-y-1">
              <label className="text-xs font-semibold text-slate-700">Full Name</label>
              <PortalInput required value={newName} onChange={(e) => setNewName(e.target.value)} />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-semibold text-slate-700">Phone</label>
              <PortalInput required value={newPhone} onChange={(e) => setNewPhone(e.target.value)} />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-semibold text-slate-700">Email</label>
              <PortalInput type="email" value={newEmail} onChange={(e) => setNewEmail(e.target.value)} />
            </div>
            <PortalButton type="submit" disabled={isSaving}>
              Save Customer
            </PortalButton>
          </form>
        </PortalCard>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <PortalCard className="p-4 space-y-3">
          <div className="relative">
            <Search className="w-3.5 h-3.5 absolute left-3 top-2.5 text-slate-400" />
            <PortalInput
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search name or phone..."
              className="pl-8"
            />
          </div>
          <div className="space-y-1.5 max-h-[500px] overflow-y-auto">
            {isLoading ? (
              <p className="text-xs text-slate-500 py-6 text-center">Loading...</p>
            ) : customers.length === 0 ? (
              <p className="text-xs text-slate-500 py-6 text-center">No customers found.</p>
            ) : (
              customers.map((c) => (
                <button
                  key={c.id}
                  type="button"
                  onClick={() => handleSelect(c)}
                  className={`w-full text-left p-3 rounded-xl border text-xs transition-all space-y-0.5 ${
                    selected?.id === c.id
                      ? "bg-rose-50 border-rose-300"
                      : "bg-white hover:bg-slate-50 border-slate-200"
                  }`}
                >
                  <p className="font-bold text-slate-900">{c.full_name}</p>
                  <p className="text-[11px] text-slate-500">{c.phone_e164 || c.phone}</p>
                </button>
              ))
            )}
          </div>
        </PortalCard>

        <PortalCard className="lg:col-span-2 p-5">
          {!selected ? (
            <div className="py-12 text-center text-xs text-slate-500">
              Select a customer to view or update details.
            </div>
          ) : (
            <form onSubmit={handleUpdate} className="space-y-4">
              <div className="flex items-center gap-2 border-b border-slate-100 pb-3">
                <User className="w-4 h-4 text-rose-600" />
                <h2 className="text-sm font-bold text-slate-900">{selected.full_name}</h2>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div className="space-y-1">
                  <label className="text-xs font-semibold text-slate-700">Full Name</label>
                  <PortalInput
                    disabled={!canWrite}
                    required
                    value={editName}
                    onChange={(e) => setEditName(e.target.value)}
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-xs font-semibold text-slate-700">Phone</label>
                  <PortalInput
                    disabled={!canWrite}
                    required
                    value={editPhone}
                    onChange={(e) => setEditPhone(e.target.value)}
                  />
                </div>
                <div className="space-y-1 sm:col-span-2">
                  <label className="text-xs font-semibold text-slate-700">Email</label>
                  <PortalInput
                    type="email"
                    disabled={!canWrite}
                    value={editEmail}
                    onChange={(e) => setEditEmail(e.target.value)}
                  />
                </div>
              </div>
              {canWrite && (
                <PortalButton type="submit" disabled={isSaving}>
                  <Save className="w-3.5 h-3.5 mr-1.5" />
                  {isSaving ? "Saving..." : "Save Changes"}
                </PortalButton>
              )}
            </form>
          )}
        </PortalCard>
      </div>
    </div>
  );
}
