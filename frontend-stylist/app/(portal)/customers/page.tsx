"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  PortalButton,
  PortalCard,
  PortalInput,
  PortalPageHeader,
  PortalSkeletonCard,
  usePortalAuth,
} from "@salon360/portal-shared";
import { Lock, RefreshCw, Search, Users } from "lucide-react";

interface CustomerRow {
  id: string;
  full_name: string;
  phone: string;
  email?: string | null;
}

export default function StylistCustomersPage() {
  const { activeBranch, hasPermission, apiFetch } = usePortalAuth();
  const branchId = activeBranch?.id;
  const canRead = hasPermission("customers.read", branchId);

  const [customers, setCustomers] = useState<CustomerRow[]>([]);
  const [search, setSearch] = useState("");
  const [isLoading, setIsLoading] = useState(true);

  const loadCustomers = useCallback(async () => {
    if (!canRead) {
      setIsLoading(false);
      return;
    }
    setIsLoading(true);
    try {
      const q = search.trim() ? `&search=${encodeURIComponent(search.trim())}` : "";
      const res = await apiFetch(`/customers?limit=40${q}`);
      if (res.ok) setCustomers(await res.json());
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
        <h1 className="text-base font-bold text-foreground">Access Denied</h1>
        <p className="text-xs text-muted-foreground">
          Customer directory access requires <code>customers.read</code> permission.
        </p>
      </PortalCard>
    );
  }

  return (
    <div className="space-y-6">
      <PortalPageHeader
        title="Customers"
        description="Authorized customer lookup."
        actions={
          <PortalButton variant="outline" onClick={loadCustomers} disabled={isLoading}>
            <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
            Refresh
          </PortalButton>
        }
      />
      <PortalCard className="p-4 space-y-4">
        <div className="relative">
          <Search className="w-4 h-4 text-muted-foreground absolute left-3 top-2.5" />
          <PortalInput
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search customers..."
            className="pl-9 text-xs"
          />
        </div>
        {isLoading ? (
          <PortalSkeletonCard />
        ) : customers.length === 0 ? (
          <div className="py-8 text-center text-xs text-muted-foreground">
            <Users className="w-7 h-7 mx-auto mb-2 opacity-60" />
            No customers found.
          </div>
        ) : (
          <div className="divide-y divide-border rounded-xl border border-border">
            {customers.map((c) => (
              <div key={c.id} className="p-3 flex items-center justify-between text-xs">
                <span className="font-semibold text-foreground">{c.full_name}</span>
                <span className="font-mono text-muted-foreground">{c.phone}</span>
              </div>
            ))}
          </div>
        )}
      </PortalCard>
    </div>
  );
}
