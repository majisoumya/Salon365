"use client";

import React, { useEffect, useState, useMemo } from "react";
import { useAuth } from "@/lib/auth-context";
import {
  Shield,
  Lock,
  CheckCircle2,
  AlertCircle,
  Save,
  RotateCcw,
  History,
  Users,
  Search,
  Filter,
} from "lucide-react";

interface Permission {
  id: string;
  code: string;
  module: string;
  description?: string;
}

interface Role {
  id: string;
  name: string;
  description?: string;
  is_system: boolean;
  permissions: Permission[];
}

interface AuditLog {
  id: string;
  created_at: string;
  actor_type: string;
  actor_id?: string;
  action: string;
  entity_type: string;
  entity_id?: string;
  before_state?: any;
  after_state?: any;
  ip_address?: string;
}

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000/api/v1";

export default function RolesManagementPage() {
  const { user, token, isOwner, hasPermission } = useAuth();
  const [roles, setRoles] = useState<Role[]>([]);
  const [permissions, setPermissions] = useState<Permission[]>([]);
  const [selectedRole, setSelectedRole] = useState<Role | null>(null);
  const [selectedPermCodes, setSelectedPermCodes] = useState<Set<string>>(new Set());
  const [auditLogs, setAuditLogs] = useState<AuditLog[]>([]);
  const [activeTab, setActiveTab] = useState<"matrix" | "audit">("matrix");
  const [searchQuery, setSearchQuery] = useState("");
  const [selectedModule, setSelectedModule] = useState<string>("all");
  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [statusMessage, setStatusMessage] = useState<{ type: "success" | "error"; text: string } | null>(null);

  // Fetch roles & permissions
  useEffect(() => {
    async function fetchData() {
      if (!token) return;
      setIsLoading(true);
      try {
        const [rolesRes, permsRes] = await Promise.all([
          fetch(`${API_BASE_URL}/roles`, {
            headers: { Authorization: `Bearer ${token}` },
          }),
          fetch(`${API_BASE_URL}/permissions`, {
            headers: { Authorization: `Bearer ${token}` },
          }),
        ]);

        if (rolesRes.ok && permsRes.ok) {
          const rolesData: Role[] = await rolesRes.json();
          const permsData: Permission[] = await permsRes.json();
          setRoles(rolesData);
          setPermissions(permsData);

          if (rolesData.length > 0) {
            const initialRole = rolesData.find((r) => r.name === "branch_manager") || rolesData[0];
            setSelectedRole(initialRole);
            setSelectedPermCodes(new Set(initialRole.permissions.map((p) => p.code)));
          }
        }
      } catch (err: any) {
        setStatusMessage({ type: "error", text: "Failed to load roles and permissions." });
      } finally {
        setIsLoading(false);
      }
    }

    fetchData();
  }, [token]);

  // Fetch audit logs when switching to audit tab
  useEffect(() => {
    if (activeTab === "audit" && token) {
      fetch(`${API_BASE_URL}/audit/logs?limit=50`, {
        headers: { Authorization: `Bearer ${token}` },
      })
        .then((res) => (res.ok ? res.json() : []))
        .then((data) => setAuditLogs(data))
        .catch(() => {});
    }
  }, [activeTab, token]);

  const handleSelectRole = (role: Role) => {
    setSelectedRole(role);
    setSelectedPermCodes(new Set(role.permissions.map((p) => p.code)));
    setStatusMessage(null);
  };

  const togglePermission = (code: string) => {
    if (!selectedRole || selectedRole.name === "owner") return;
    const next = new Set(selectedPermCodes);
    if (next.has(code)) {
      next.delete(code);
    } else {
      next.add(code);
    }
    setSelectedPermCodes(next);
  };

  const handleSaveChanges = async () => {
    if (!selectedRole || !token || selectedRole.name === "owner") return;

    setIsSaving(true);
    setStatusMessage(null);
    try {
      const res = await fetch(`${API_BASE_URL}/roles/${selectedRole.id}/permissions`, {
        method: "PUT",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          permission_codes: Array.from(selectedPermCodes),
        }),
      });

      if (!res.ok) {
        const errorData = await res.json();
        throw new Error(errorData?.error?.message || "Failed to update role permissions.");
      }

      const updatedRole: Role = await res.json();
      setRoles((prev) => prev.map((r) => (r.id === updatedRole.id ? updatedRole : r)));
      setSelectedRole(updatedRole);
      setStatusMessage({
        type: "success",
        text: `Permissions for role '${updatedRole.name}' successfully updated and audited!`,
      });
    } catch (err: any) {
      setStatusMessage({ type: "error", text: err.message || "An error occurred." });
    } finally {
      setIsSaving(false);
    }
  };

  // Group permissions by module
  const modules = useMemo(() => {
    const mods = new Set<string>();
    permissions.forEach((p) => mods.add(p.module));
    return ["all", ...Array.from(mods).sort()];
  }, [permissions]);

  const filteredPermissions = useMemo(() => {
    return permissions.filter((p) => {
      const matchesModule = selectedModule === "all" || p.module === selectedModule;
      const matchesSearch =
        searchQuery === "" ||
        p.code.toLowerCase().includes(searchQuery.toLowerCase()) ||
        (p.description && p.description.toLowerCase().includes(searchQuery.toLowerCase()));
      return matchesModule && matchesSearch;
    });
  }, [permissions, selectedModule, searchQuery]);

  const permissionsByModule = useMemo(() => {
    const grouped: Record<string, Permission[]> = {};
    filteredPermissions.forEach((p) => {
      if (!grouped[p.module]) grouped[p.module] = [];
      grouped[p.module].push(p);
    });
    return grouped;
  }, [filteredPermissions]);

  if (isLoading) {
    return (
      <div className="flex h-64 items-center justify-center">
        <p className="text-xs text-muted-foreground animate-pulse">Loading RBAC matrices...</p>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 pb-4 border-b border-border">
        <div>
          <h2 className="text-xl font-bold tracking-tight flex items-center gap-2">
            <Shield className="w-5 h-5 text-primary" />
            Roles & Permission Matrix
          </h2>
          <p className="text-xs text-muted-foreground mt-0.5">
            Server-enforced role-based access control with branch scoping and audit logs.
          </p>
        </div>

        {/* Tab Switcher */}
        <div className="flex items-center gap-2 bg-muted p-1 rounded-xl w-fit">
          <button
            onClick={() => setActiveTab("matrix")}
            className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-all ${
              activeTab === "matrix"
                ? "bg-card text-foreground shadow-sm"
                : "text-muted-foreground hover:text-foreground"
            }`}
          >
            Role Matrix
          </button>
          <button
            onClick={() => setActiveTab("audit")}
            className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-all flex items-center gap-1.5 ${
              activeTab === "audit"
                ? "bg-card text-foreground shadow-sm"
                : "text-muted-foreground hover:text-foreground"
            }`}
          >
            <History className="w-3.5 h-3.5" />
            Audit Logs
          </button>
        </div>
      </div>

      {statusMessage && (
        <div
          className={`p-3.5 rounded-xl text-xs font-medium flex items-center gap-2 ${
            statusMessage.type === "success"
              ? "bg-emerald-50 text-emerald-800 border border-emerald-200 dark:bg-emerald-950 dark:text-emerald-300 dark:border-emerald-800"
              : "bg-rose-50 text-rose-800 border border-rose-200 dark:bg-rose-950 dark:text-rose-300 dark:border-rose-800"
          }`}
        >
          {statusMessage.type === "success" ? (
            <CheckCircle2 className="w-4 h-4 shrink-0" />
          ) : (
            <AlertCircle className="w-4 h-4 shrink-0" />
          )}
          <span>{statusMessage.text}</span>
        </div>
      )}

      {activeTab === "matrix" && (
        <div className="grid grid-cols-1 lg:grid-cols-4 gap-6">
          {/* Roles Selector Sidebar */}
          <div className="space-y-3">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground px-1">
              Select Role
            </h3>
            <div className="space-y-1.5">
              {roles.map((r) => {
                const isSelected = selectedRole?.id === r.id;
                return (
                  <button
                    key={r.id}
                    onClick={() => handleSelectRole(r)}
                    className={`w-full text-left p-3 rounded-xl border text-xs transition-all flex items-center justify-between ${
                      isSelected
                        ? "bg-primary text-primary-foreground border-primary shadow-sm font-semibold"
                        : "bg-card hover:bg-muted/70 text-foreground border-border"
                    }`}
                  >
                    <div>
                      <p className="capitalize font-bold">{r.name.replace("_", " ")}</p>
                      <p
                        className={`text-[11px] truncate max-w-[180px] mt-0.5 ${
                          isSelected ? "text-primary-foreground/80" : "text-muted-foreground"
                        }`}
                      >
                        {r.permissions.length} permissions
                      </p>
                    </div>
                    {r.name === "owner" ? (
                      <Lock className="w-3.5 h-3.5 shrink-0 opacity-70" />
                    ) : (
                      <Users className="w-3.5 h-3.5 shrink-0 opacity-70" />
                    )}
                  </button>
                );
              })}
            </div>

            {selectedRole && (
              <div className="p-4 rounded-xl bg-card border border-border space-y-2 mt-4 text-xs">
                <p className="font-semibold text-foreground">Role Scope Details</p>
                <p className="text-muted-foreground text-[11px]">
                  {selectedRole.description || "System assigned operational role."}
                </p>
                {selectedRole.name === "owner" ? (
                  <div className="p-2 rounded bg-amber-500/10 text-amber-700 dark:text-amber-300 text-[11px] font-medium flex items-center gap-1.5">
                    <Lock className="w-3 h-3 shrink-0" />
                    Owner permissions cannot be altered.
                  </div>
                ) : (
                  <div className="p-2 rounded bg-muted text-muted-foreground text-[11px]">
                    Non-system roles can be tailored to organizational workflows.
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Permissions Matrix Detail */}
          <div className="lg:col-span-3 space-y-4">
            {/* Filter and Action Bar */}
            <div className="p-4 rounded-2xl bg-card border border-border flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div className="flex items-center gap-2 flex-1">
                <div className="relative flex-1 max-w-sm">
                  <Search className="w-3.5 h-3.5 absolute left-3 top-2.5 text-muted-foreground" />
                  <input
                    type="text"
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    placeholder="Search permissions..."
                    className="w-full pl-8 pr-3 py-1.5 text-xs rounded-lg border border-border bg-background focus:outline-none focus:ring-1 focus:ring-primary"
                  />
                </div>

                <select
                  value={selectedModule}
                  onChange={(e) => setSelectedModule(e.target.value)}
                  className="px-2.5 py-1.5 text-xs rounded-lg border border-border bg-background capitalize"
                >
                  {modules.map((m) => (
                    <option key={m} value={m}>
                      {m === "all" ? "All Modules" : m}
                    </option>
                  ))}
                </select>
              </div>

              {selectedRole && selectedRole.name !== "owner" && isOwner && (
                <div className="flex items-center gap-2">
                  <button
                    onClick={() => {
                      if (selectedRole) {
                        setSelectedPermCodes(new Set(selectedRole.permissions.map((p) => p.code)));
                      }
                    }}
                    className="px-3 py-1.5 rounded-lg border border-border text-xs font-semibold hover:bg-muted flex items-center gap-1"
                  >
                    <RotateCcw className="w-3 h-3" />
                    Reset
                  </button>
                  <button
                    onClick={handleSaveChanges}
                    disabled={isSaving}
                    className="px-4 py-1.5 rounded-lg bg-primary text-primary-foreground text-xs font-semibold hover:bg-primary/90 transition-all flex items-center gap-1.5 disabled:opacity-50"
                  >
                    <Save className="w-3 h-3" />
                    {isSaving ? "Saving..." : "Save Changes"}
                  </button>
                </div>
              )}
            </div>

            {/* Grouped Permissions Grid */}
            <div className="space-y-4">
              {Object.keys(permissionsByModule).length === 0 ? (
                <div className="p-8 text-center bg-card rounded-2xl border border-border">
                  <p className="text-xs text-muted-foreground">No permissions match your filter.</p>
                </div>
              ) : (
                Object.entries(permissionsByModule).map(([moduleName, perms]) => (
                  <div key={moduleName} className="p-4 rounded-2xl bg-card border border-border space-y-3">
                    <div className="flex items-center justify-between pb-2 border-b border-border/60">
                      <h4 className="text-xs font-bold uppercase tracking-wider text-primary">
                        Module: {moduleName}
                      </h4>
                      <span className="text-[11px] text-muted-foreground font-mono">
                        {perms.filter((p) => selectedPermCodes.has(p.code)).length} / {perms.length} enabled
                      </span>
                    </div>

                    <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                      {perms.map((p) => {
                        const isChecked = selectedPermCodes.has(p.code);
                        const isOwnerRole = selectedRole?.name === "owner";
                        const isDisabled = isOwnerRole || !isOwner;

                        return (
                          <label
                            key={p.code}
                            className={`flex items-start gap-2.5 p-2.5 rounded-xl border text-xs cursor-pointer transition-all ${
                              isChecked
                                ? "bg-accent/40 border-primary/40 text-foreground"
                                : "bg-background/40 border-border text-muted-foreground hover:bg-muted/30"
                            } ${isDisabled ? "cursor-not-allowed opacity-90" : ""}`}
                          >
                            <input
                              type="checkbox"
                              checked={isChecked}
                              disabled={isDisabled}
                              onChange={() => togglePermission(p.code)}
                              className="mt-0.5 rounded border-border text-primary focus:ring-primary w-3.5 h-3.5"
                            />
                            <div className="flex-1 space-y-0.5">
                              <p className="font-mono font-semibold text-[11px] text-foreground">
                                {p.code}
                              </p>
                              {p.description && (
                                <p className="text-[10px] text-muted-foreground leading-snug">
                                  {p.description}
                                </p>
                              )}
                            </div>
                          </label>
                        );
                      })}
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}

      {/* Audit Logs Tab */}
      {activeTab === "audit" && (
        <div className="p-6 rounded-2xl bg-card border border-border shadow-sm space-y-4">
          <div className="flex items-center justify-between pb-3 border-b border-border">
            <div>
              <h3 className="font-bold text-sm">Security & Administrative Audit Trail</h3>
              <p className="text-xs text-muted-foreground">
                Append-only log of permission updates, user role assignments, and authentication activities.
              </p>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-border text-muted-foreground font-semibold">
                  <th className="py-2.5 px-3">Timestamp</th>
                  <th className="py-2.5 px-3">Actor</th>
                  <th className="py-2.5 px-3">Action</th>
                  <th className="py-2.5 px-3">Target Entity</th>
                  <th className="py-2.5 px-3">Changes / Details</th>
                  <th className="py-2.5 px-3">IP Address</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/50">
                {auditLogs.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="py-6 text-center text-muted-foreground italic">
                      No audit records found.
                    </td>
                  </tr>
                ) : (
                  auditLogs.map((log) => (
                    <tr key={log.id} className="hover:bg-muted/40 transition-colors">
                      <td className="py-2.5 px-3 whitespace-nowrap text-muted-foreground font-mono text-[11px]">
                        {new Date(log.created_at).toLocaleString()}
                      </td>
                      <td className="py-2.5 px-3 font-medium">
                        {log.actor_type}: {log.actor_id?.slice(0, 8) || "system"}
                      </td>
                      <td className="py-2.5 px-3 font-semibold text-primary">
                        {log.action}
                      </td>
                      <td className="py-2.5 px-3 text-muted-foreground">
                        {log.entity_type} {log.entity_id ? `(${log.entity_id.slice(0, 8)})` : ""}
                      </td>
                      <td className="py-2.5 px-3 max-w-xs truncate text-[11px] font-mono text-muted-foreground">
                        {log.after_state ? JSON.stringify(log.after_state) : "-"}
                      </td>
                      <td className="py-2.5 px-3 font-mono text-[11px] text-muted-foreground">
                        {log.ip_address || "127.0.0.1"}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
