"use client";

import React from "react";
import Link from "next/link";
import { useAuth } from "@/lib/auth-context";
import { Shield, Building2, CheckCircle2, ArrowRight } from "lucide-react";

export default function DashboardOverviewPage() {
  const { user, isOwner, hasPermission } = useAuth();

  if (!user) return null;

  return (
    <div className="space-y-6">
      {/* Welcome Banner */}
      <div className="p-6 rounded-2xl bg-card border border-border shadow-sm flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div className="space-y-1">
          <h2 className="text-xl font-bold tracking-tight">Welcome back, {user.full_name}!</h2>
          <p className="text-xs text-muted-foreground">
            Multi-branch salon operational session active. Server-side permissions enforced.
          </p>
        </div>
        <div className="inline-flex items-center px-3 py-1.5 rounded-full text-xs font-semibold bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300 w-fit">
          <CheckCircle2 className="w-3.5 h-3.5 mr-1.5" />
          Role Status: Active ({user.roles[0]?.role || "Staff"})
        </div>
      </div>

      {/* RBAC Quick Access Banner if user has permissions */}
      {(isOwner || hasPermission("roles.manage")) && (
        <div className="p-5 rounded-2xl bg-primary/5 border border-primary/20 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-xl bg-primary text-primary-foreground">
              <Shield className="w-5 h-5" />
            </div>
            <div>
              <h3 className="text-sm font-bold">Role & Permission Management</h3>
              <p className="text-xs text-muted-foreground">
                Configure permission matrices for staff roles, inspect security audit logs, and manage branch scopes.
              </p>
            </div>
          </div>
          <Link
            href="/dashboard/roles"
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl text-xs font-semibold bg-primary text-primary-foreground hover:bg-primary/90 transition-all shrink-0 w-fit shadow-sm"
          >
            <span>Manage Matrix</span>
            <ArrowRight className="w-3.5 h-3.5" />
          </Link>
        </div>
      )}

      {/* Roles & Permissions Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        {/* Assigned Roles Card */}
        <div className="p-6 rounded-2xl bg-card border border-border shadow-sm space-y-4">
          <div className="flex items-center space-x-2 pb-2 border-b border-border">
            <Shield className="w-4 h-4 text-primary" />
            <h3 className="font-semibold text-sm">Assigned Roles & Scopes</h3>
          </div>
          <div className="space-y-3">
            {user.roles.length === 0 ? (
              <p className="text-xs text-muted-foreground italic">No branch roles assigned yet.</p>
            ) : (
              user.roles.map((r, i) => (
                <div
                  key={i}
                  className="flex items-center justify-between p-3.5 rounded-xl bg-muted/50 border border-border/50 text-xs"
                >
                  <span className="font-bold uppercase tracking-wider text-primary">
                    {r.role}
                  </span>
                  <span className="text-muted-foreground">
                    {r.branch_id ? `Branch ID: ${r.branch_id.slice(0, 8)}...` : "Organization-wide (All Branches)"}
                  </span>
                </div>
              ))
            )}
          </div>
        </div>

        {/* Granular Permissions Card */}
        <div className="p-6 rounded-2xl bg-card border border-border shadow-sm space-y-4">
          <div className="flex items-center space-x-2 pb-2 border-b border-border">
            <Building2 className="w-4 h-4 text-primary" />
            <h3 className="font-semibold text-sm">
              Active Effective Permissions ({user.permissions.length})
            </h3>
          </div>
          <div className="flex flex-wrap gap-1.5 max-h-48 overflow-y-auto p-1">
            {user.permissions.map((perm) => (
              <span
                key={perm}
                className="px-2.5 py-1 rounded-md text-[11px] font-mono bg-accent text-accent-foreground border border-border"
              >
                {perm}
              </span>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
