"use client";

import React from "react";
import { useAuth } from "@/lib/auth-context";
import { LogOut, User as UserIcon, Shield, Building2, CheckCircle2 } from "lucide-react";

export default function DashboardOverviewPage() {
  const { user, logout } = useAuth();

  if (!user) return null;

  return (
    <div className="min-h-screen bg-background flex flex-col">
      {/* Top Navigation Bar */}
      <header className="border-b border-border bg-card px-6 py-4 flex items-center justify-between">
        <div className="flex items-center space-x-3">
          <div className="w-9 h-9 rounded-xl bg-primary text-primary-foreground font-bold flex items-center justify-center">
            S360
          </div>
          <div>
            <h1 className="text-base font-bold leading-tight">Salon360 Operations</h1>
            <p className="text-xs text-muted-foreground">Staff & Branch Management</p>
          </div>
        </div>

        <div className="flex items-center space-x-4">
          <div className="hidden sm:flex items-center space-x-2 text-right">
            <div>
              <p className="text-sm font-semibold">{user.full_name}</p>
              <p className="text-xs text-muted-foreground">{user.email}</p>
            </div>
          </div>
          <button
            onClick={() => logout()}
            className="inline-flex items-center px-3 py-1.5 text-xs font-semibold rounded-lg border border-border bg-background hover:bg-muted text-foreground transition-all gap-1.5 cursor-pointer"
          >
            <LogOut className="w-3.5 h-3.5 text-muted-foreground" />
            <span>Sign Out</span>
          </button>
        </div>
      </header>

      {/* Main Content Area */}
      <main className="flex-1 p-6 max-w-6xl mx-auto w-full space-y-6">
        {/* Welcome Banner */}
        <div className="p-6 rounded-2xl bg-card border border-border shadow-sm flex flex-col md:flex-row md:items-center justify-between gap-4">
          <div className="space-y-1">
            <h2 className="text-xl font-bold tracking-tight">Welcome, {user.full_name}!</h2>
            <p className="text-xs text-muted-foreground">
              Your staff credentials have been verified with multi-branch role scoping.
            </p>
          </div>
          <div className="inline-flex items-center px-3 py-1.5 rounded-full text-xs font-medium bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300 w-fit">
            <CheckCircle2 className="w-3.5 h-3.5 mr-1.5" />
            Account Status: Active
          </div>
        </div>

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
                    className="flex items-center justify-between p-3 rounded-xl bg-muted/50 border border-border/50 text-xs"
                  >
                    <span className="font-semibold uppercase tracking-wider text-primary">
                      {r.role}
                    </span>
                    <span className="text-muted-foreground">
                      {r.branch_id ? `Branch: ${r.branch_id}` : "Organization-wide (All Branches)"}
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
                Active Permissions ({user.permissions.length})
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
      </main>
    </div>
  );
}
