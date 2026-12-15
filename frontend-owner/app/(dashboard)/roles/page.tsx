"use client";

import React, { useEffect, useState, useMemo } from "react";
import { useAuth } from "@/lib/auth-context";
import { useBranch } from "@/lib/branch-context";
import { ConfirmDialog, Dialog } from "@/components/ui/dialog";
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
  Plus,
  Trash2,
  UserPlus,
  KeyRound,
  Building2,
  Ban,
  Check,
  X,
  Copy,
  Eye,
  EyeOff,
  Key,
  CornerDownRight,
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

interface UserBranchRole {
  id: string;
  role_name: string;
  branch_id?: string | null;
  branch_name?: string | null;
  created_at: string;
}

interface StaffUser {
  id: string;
  email: string;
  phone?: string | null;
  full_name: string;
  is_active: boolean;
  last_login_at?: string | null;
  roles: UserBranchRole[];
}

interface UserOverride {
  id: string;
  user_id: string;
  permission_code: string;
  branch_id?: string | null;
  branch_name?: string | null;
  effect: "allow" | "deny";
  reason?: string | null;
  created_at: string;
}

type ConfirmActionState = {
  title: string;
  description: string;
  confirmText: string;
  variant: "primary" | "destructive";
  onConfirm: () => Promise<void>;
} | null;

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || "/api/v1";

export default function RolesManagementPage() {
  const { user, token, isOwner } = useAuth();
  const { branches } = useBranch();
  const [roles, setRoles] = useState<Role[]>([]);
  const [permissions, setPermissions] = useState<Permission[]>([]);
  const [selectedRole, setSelectedRole] = useState<Role | null>(null);
  const [selectedPermCodes, setSelectedPermCodes] = useState<Set<string>>(new Set());
  const [auditLogs, setAuditLogs] = useState<AuditLog[]>([]);
  const [activeTab, setActiveTab] = useState<"matrix" | "users" | "audit">("matrix");
  const [searchQuery, setSearchQuery] = useState("");
  const [selectedModule, setSelectedModule] = useState<string>("all");
  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [statusMessage, setStatusMessage] = useState<{ type: "success" | "error"; text: string } | null>(null);
  const [confirmAction, setConfirmAction] = useState<ConfirmActionState>(null);

  // Custom Role modal state
  const [showCreateRoleModal, setShowCreateRoleModal] = useState(false);
  const [newRoleName, setNewRoleName] = useState("");
  const [newRoleDesc, setNewRoleDesc] = useState("");

  // Users & Access state
  const [staffUsers, setStaffUsers] = useState<StaffUser[]>([]);
  const [isLoadingUsers, setIsLoadingUsers] = useState(false);
  const [userSearchQuery, setUserSearchQuery] = useState("");
  const [selectedStaff, setSelectedStaff] = useState<StaffUser | null>(null);
  const [userOverrides, setUserOverrides] = useState<UserOverride[]>([]);
  const [isLoadingOverrides, setIsLoadingOverrides] = useState(false);

  // Create Staff modal state
  const [showCreateUserModal, setShowCreateUserModal] = useState(false);
  const [newUserEmail, setNewUserEmail] = useState("");
  const [newUserFullName, setNewUserFullName] = useState("");
  const [newUserPhone, setNewUserPhone] = useState("");
  const [newUserPassword, setNewUserPassword] = useState("");
  const [newUserRole, setNewUserRole] = useState("branch_manager");
  const [newUserBranchId, setNewUserBranchId] = useState("");

  // Assign branch-role state for selected user
  const [assignRoleName, setAssignRoleName] = useState("receptionist");
  const [assignBranchId, setAssignBranchId] = useState("");

  // Add override state for selected user
  const [overridePermCode, setOverridePermCode] = useState("");
  const [overrideBranchId, setOverrideBranchId] = useState("");
  const [overrideEffect, setOverrideEffect] = useState<"allow" | "deny">("allow");
  const [overrideReason, setOverrideReason] = useState("");

  // Session-only credential display & admin password reset state
  const [issuedPasswords, setIssuedPasswords] = useState<Record<string, string>>({});
  const [revealedPasswords, setRevealedPasswords] = useState<Record<string, boolean>>({});
  const [copiedUserId, setCopiedUserId] = useState<string | null>(null);
  const [showResetPasswordModal, setShowResetPasswordModal] = useState(false);
  const [resetPasswordValue, setResetPasswordValue] = useState("");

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

  const loadStaffUsers = async () => {
    if (!token) return;
    setIsLoadingUsers(true);
    try {
      const res = await fetch(`${API_BASE_URL}/users`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        const data: StaffUser[] = await res.json();
        setStaffUsers(data);
        setSelectedStaff((prev) =>
          prev ? data.find((u) => u.id === prev.id) || data[0] || null : data[0] || null
        );
      }
    } catch {
      setStatusMessage({ type: "error", text: "Failed to load staff accounts." });
    } finally {
      setIsLoadingUsers(false);
    }
  };

  const loadUserOverrides = async (userId: string) => {
    if (!token || !isOwner) return;
    setIsLoadingOverrides(true);
    try {
      const res = await fetch(`${API_BASE_URL}/users/${userId}/overrides`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        const data: UserOverride[] = await res.json();
        setUserOverrides(data);
      } else {
        setUserOverrides([]);
      }
    } catch {
      setUserOverrides([]);
    } finally {
      setIsLoadingOverrides(false);
    }
  };

  // Fetch audit logs when switching to audit tab, and staff users when switching to users tab
  useEffect(() => {
    if (activeTab === "audit" && token) {
      fetch(`${API_BASE_URL}/audit/logs?limit=50`, {
        headers: { Authorization: `Bearer ${token}` },
      })
        .then((res) => (res.ok ? res.json() : []))
        .then((data) => setAuditLogs(data))
        .catch(() => {});
    } else if (activeTab === "users" && token) {
      loadStaffUsers();
    }
  }, [activeTab, token]);

  useEffect(() => {
    if (activeTab === "users" && selectedStaff && token && isOwner) {
      loadUserOverrides(selectedStaff.id);
    }
  }, [activeTab, selectedStaff?.id, token, isOwner]);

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

  const executeSaveRolePermissions = async () => {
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
        const errorData = await res.json().catch(() => ({}));
        throw new Error(errorData?.error?.message || errorData?.detail || "Failed to update role permissions.");
      }

      const updatedRole: Role = await res.json();
      setRoles((prev) => prev.map((r) => (r.id === updatedRole.id ? updatedRole : r)));
      setSelectedRole(updatedRole);
      setStatusMessage({
        type: "success",
        text: `Permissions for role '${updatedRole.name}' updated, audited, and pushed to active portals.`,
      });
    } catch (err: any) {
      setStatusMessage({ type: "error", text: err.message || "An error occurred." });
    } finally {
      setIsSaving(false);
    }
  };

  const handleSaveChanges = () => {
    if (!selectedRole || !token || selectedRole.name === "owner") return;
    const prevCodes = new Set(selectedRole.permissions.map((p) => p.code));
    const added = Array.from(selectedPermCodes).filter((c) => !prevCodes.has(c));
    const removed = Array.from(prevCodes).filter((c) => !selectedPermCodes.has(c));

    setConfirmAction({
      title: `Confirm "${selectedRole.name.replace("_", " ")}" Permission Update`,
      description: `Apply ${selectedPermCodes.size} permissions (+${added.length} granted, -${removed.length} revoked)? Active staff portals with this role will refresh automatically.`,
      confirmText: "Apply & Notify Portals",
      variant: removed.length > 0 ? "destructive" : "primary",
      onConfirm: executeSaveRolePermissions,
    });
  };

  const handleCreateCustomRole = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !newRoleName.trim()) return;
    setIsSaving(true);
    setStatusMessage(null);
    try {
      const res = await fetch(`${API_BASE_URL}/roles`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          name: newRoleName.trim().toLowerCase().replace(/\s+/g, "_"),
          description: newRoleDesc.trim() || undefined,
          permission_codes: [],
        }),
      });
      if (res.ok) {
        const created: Role = await res.json();
        setRoles((prev) => [...prev, created]);
        setSelectedRole(created);
        setSelectedPermCodes(new Set());
        setShowCreateRoleModal(false);
        setNewRoleName("");
        setNewRoleDesc("");
        setStatusMessage({ type: "success", text: `Custom role "${created.name}" created.` });
      } else {
        const err = await res.json().catch(() => ({}));
        setStatusMessage({
          type: "error",
          text: err?.error?.message || err?.detail || "Failed to create custom role.",
        });
      }
    } catch {
      setStatusMessage({ type: "error", text: "Network error while creating custom role." });
    } finally {
      setIsSaving(false);
    }
  };

  const handleDeleteCustomRole = (role: Role) => {
    if (!token || role.is_system) return;
    setConfirmAction({
      title: `Delete Custom Role "${role.name}"?`,
      description: "This custom role will be permanently removed if no users are currently assigned to it.",
      confirmText: "Delete Role",
      variant: "destructive",
      onConfirm: async () => {
        setIsSaving(true);
        try {
          const res = await fetch(`${API_BASE_URL}/roles/${role.id}`, {
            method: "DELETE",
            headers: { Authorization: `Bearer ${token}` },
          });
          if (res.ok) {
            const remaining = roles.filter((r) => r.id !== role.id);
            setRoles(remaining);
            if (selectedRole?.id === role.id && remaining.length > 0) {
              handleSelectRole(remaining[0]);
            }
            setStatusMessage({ type: "success", text: `Custom role "${role.name}" deleted.` });
          } else {
            const err = await res.json().catch(() => ({}));
            setStatusMessage({
              type: "error",
              text: err?.error?.message || err?.detail || "Cannot delete role.",
            });
          }
        } finally {
          setIsSaving(false);
        }
      },
    });
  };

  const handleCreateStaffUser = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !newUserEmail.trim() || !newUserFullName.trim() || !newUserPassword) return;
    setIsSaving(true);
    setStatusMessage(null);
    try {
      const res = await fetch(`${API_BASE_URL}/users`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          email: newUserEmail.trim(),
          full_name: newUserFullName.trim(),
          phone: newUserPhone.trim() || undefined,
          password: newUserPassword,
          role_name: newUserRole,
          branch_id: newUserBranchId || null,
        }),
      });
      if (res.ok) {
        const createdUser: StaffUser = await res.json();
        const createdName = newUserFullName.trim();
        const issuedPass = newUserPassword;
        setIssuedPasswords((prev) => ({ ...prev, [createdUser.id]: issuedPass }));
        setRevealedPasswords((prev) => ({ ...prev, [createdUser.id]: true }));
        setShowCreateUserModal(false);
        setNewUserEmail("");
        setNewUserFullName("");
        setNewUserPhone("");
        setNewUserPassword("");
        await loadStaffUsers();
        setSelectedStaff(createdUser);
        setStatusMessage({
          type: "success",
          text: `Branch Manager account for ${createdName} created. Login ID: ${createdUser.email}`,
        });
      } else {
        const err = await res.json().catch(() => ({}));
        setStatusMessage({
          type: "error",
          text: err?.error?.message || err?.detail || "Failed to create staff user.",
        });
      }
    } catch {
      setStatusMessage({ type: "error", text: "Network error while creating staff user." });
    } finally {
      setIsSaving(false);
    }
  };

  const handleToggleUserStatus = (staff: StaffUser) => {
    if (!token) return;
    const nextActive = !staff.is_active;
    setConfirmAction({
      title: `${nextActive ? "Activate" : "Suspend"} ${staff.full_name}?`,
      description: nextActive
        ? "This account will be re-enabled and allowed to sign in to its assigned portal."
        : "Suspending immediately revokes refresh tokens and forces active portal sessions to sign out.",
      confirmText: nextActive ? "Activate Account" : "Suspend Account",
      variant: nextActive ? "primary" : "destructive",
      onConfirm: async () => {
        setIsSaving(true);
        try {
          const res = await fetch(`${API_BASE_URL}/users/${staff.id}/status`, {
            method: "PATCH",
            headers: {
              "Content-Type": "application/json",
              Authorization: `Bearer ${token}`,
            },
            body: JSON.stringify({
              is_active: nextActive,
              reason: nextActive ? "Re-activated by Owner" : "Suspended by Owner",
            }),
          });
          if (res.ok) {
            await loadStaffUsers();
            setStatusMessage({
              type: "success",
              text: `${staff.full_name} is now ${nextActive ? "active" : "suspended"}.`,
            });
          } else {
            const err = await res.json().catch(() => ({}));
            setStatusMessage({
              type: "error",
              text: err?.error?.message || err?.detail || "Failed to update user status.",
            });
          }
        } finally {
          setIsSaving(false);
        }
      },
    });
  };

  const handleAssignBranchRole = async () => {
    if (!token || !selectedStaff) return;
    setIsSaving(true);
    setStatusMessage(null);
    try {
      const res = await fetch(`${API_BASE_URL}/users/${selectedStaff.id}/branch-roles`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          role_name: assignRoleName,
          branch_id: assignBranchId || null,
        }),
      });
      if (res.ok) {
        await loadStaffUsers();
        setStatusMessage({
          type: "success",
          text: `Assigned ${assignRoleName.replace("_", " ")} to ${selectedStaff.full_name}.`,
        });
      } else {
        const err = await res.json().catch(() => ({}));
        setStatusMessage({
          type: "error",
          text: err?.error?.message || err?.detail || "Failed to assign role.",
        });
      }
    } finally {
      setIsSaving(false);
    }
  };

  const handleRemoveBranchRole = (assignmentId: string, roleLabel: string) => {
    if (!token || !selectedStaff) return;
    setConfirmAction({
      title: "Remove Role Assignment?",
      description: `Remove "${roleLabel}" from ${selectedStaff.full_name}? Their active session permissions will refresh immediately.`,
      confirmText: "Remove Assignment",
      variant: "destructive",
      onConfirm: async () => {
        setIsSaving(true);
        try {
          const res = await fetch(
            `${API_BASE_URL}/users/${selectedStaff.id}/branch-roles/${assignmentId}`,
            {
              method: "DELETE",
              headers: { Authorization: `Bearer ${token}` },
            }
          );
          if (res.ok) {
            await loadStaffUsers();
            setStatusMessage({ type: "success", text: "Role assignment removed." });
          } else {
            const err = await res.json().catch(() => ({}));
            setStatusMessage({
              type: "error",
              text: err?.error?.message || err?.detail || "Failed to remove assignment.",
            });
          }
        } finally {
          setIsSaving(false);
        }
      },
    });
  };

  const handleSaveUserOverride = () => {
    if (!token || !selectedStaff || !overridePermCode) return;
    setConfirmAction({
      title: `Confirm User Override (${overrideEffect.toUpperCase()})`,
      description: `${overrideEffect === "allow" ? "Grant" : "Explicitly deny"} "${overridePermCode}" for ${selectedStaff.full_name}${overrideBranchId ? " in selected branch" : " (Organization-wide)"}? Explicit denials take precedence over role permissions.`,
      confirmText: overrideEffect === "allow" ? "Grant Override" : "Apply Deny Override",
      variant: overrideEffect === "deny" ? "destructive" : "primary",
      onConfirm: async () => {
        setIsSaving(true);
        try {
          const res = await fetch(`${API_BASE_URL}/users/${selectedStaff.id}/overrides`, {
            method: "PUT",
            headers: {
              "Content-Type": "application/json",
              Authorization: `Bearer ${token}`,
            },
            body: JSON.stringify({
              permission_code: overridePermCode,
              branch_id: overrideBranchId || null,
              effect: overrideEffect,
              reason: overrideReason.trim() || undefined,
            }),
          });
          if (res.ok) {
            setOverrideReason("");
            await loadUserOverrides(selectedStaff.id);
            setStatusMessage({
              type: "success",
              text: `Override (${overrideEffect}: ${overridePermCode}) saved for ${selectedStaff.full_name}.`,
            });
          } else {
            const err = await res.json().catch(() => ({}));
            setStatusMessage({
              type: "error",
              text: err?.error?.message || err?.detail || "Failed to save user override.",
            });
          }
        } finally {
          setIsSaving(false);
        }
      },
    });
  };

  const handleDeleteUserOverride = (ov: UserOverride) => {
    if (!token || !selectedStaff) return;
    setConfirmAction({
      title: "Remove User Override?",
      description: `Remove ${ov.effect.toUpperCase()} override for "${ov.permission_code}" on ${selectedStaff.full_name}?`,
      confirmText: "Remove Override",
      variant: "destructive",
      onConfirm: async () => {
        setIsSaving(true);
        try {
          const res = await fetch(
            `${API_BASE_URL}/users/${selectedStaff.id}/overrides/${ov.id}`,
            {
              method: "DELETE",
              headers: { Authorization: `Bearer ${token}` },
            }
          );
          if (res.ok) {
            await loadUserOverrides(selectedStaff.id);
            setStatusMessage({ type: "success", text: `Override "${ov.permission_code}" removed.` });
          } else {
            const err = await res.json().catch(() => ({}));
            setStatusMessage({
              type: "error",
              text: err?.error?.message || err?.detail || "Failed to remove override.",
            });
          }
        } finally {
          setIsSaving(false);
        }
      },
    });
  };

  const handleResetStaffPassword = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !selectedStaff || resetPasswordValue.length < 8) return;
    setIsSaving(true);
    setStatusMessage(null);
    try {
      const res = await fetch(`${API_BASE_URL}/users/${selectedStaff.id}/password`, {
        method: "PATCH",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({ password: resetPasswordValue }),
      });
      if (res.ok) {
        const targetId = selectedStaff.id;
        const newPass = resetPasswordValue;
        setIssuedPasswords((prev) => ({ ...prev, [targetId]: newPass }));
        setRevealedPasswords((prev) => ({ ...prev, [targetId]: true }));
        setShowResetPasswordModal(false);
        setResetPasswordValue("");
        setStatusMessage({
          type: "success",
          text: `New password issued for ${selectedStaff.full_name} (${selectedStaff.email}).`,
        });
      } else {
        const err = await res.json().catch(() => ({}));
        setStatusMessage({
          type: "error",
          text: err?.error?.message || err?.detail || "Failed to update password.",
        });
      }
    } catch {
      setStatusMessage({ type: "error", text: "Network error while updating password." });
    } finally {
      setIsSaving(false);
    }
  };

  const handleCopyCredentials = (staff: StaffUser) => {
    const pass = issuedPasswords[staff.id];
    const text = pass
      ? `Login ID: ${staff.email}\nPassword: ${pass}`
      : `Login ID: ${staff.email}`;
    navigator.clipboard?.writeText(text);
    setCopiedUserId(staff.id);
    setTimeout(() => setCopiedUserId(null), 2000);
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
            onClick={() => setActiveTab("users")}
            className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-all flex items-center gap-1.5 ${
              activeTab === "users"
                ? "bg-card text-foreground shadow-sm"
                : "text-muted-foreground hover:text-foreground"
            }`}
          >
            <Users className="w-3.5 h-3.5" />
            Users & Access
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
            <div className="flex items-center justify-between px-1">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                Select Role
              </h3>
              {isOwner && (
                <button
                  onClick={() => setShowCreateRoleModal(true)}
                  className="text-[11px] font-semibold text-primary hover:underline flex items-center gap-1"
                >
                  <Plus className="w-3 h-3" />
                  Custom Role
                </button>
              )}
            </div>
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
                  <div className="space-y-2">
                    <div className="p-2 rounded bg-muted text-muted-foreground text-[11px]">
                      Non-system roles can be tailored to organizational workflows.
                    </div>
                    {!selectedRole.is_system && isOwner && (
                      <button
                        onClick={() => handleDeleteCustomRole(selectedRole)}
                        className="w-full py-1.5 px-2.5 rounded-lg border border-rose-500/30 text-rose-600 dark:text-rose-400 hover:bg-rose-500/10 text-[11px] font-semibold flex items-center justify-center gap-1.5 transition-all"
                      >
                        <Trash2 className="w-3 h-3" />
                        Delete Custom Role
                      </button>
                    )}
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

      {/* Users & Access Tab */}
      {activeTab === "users" && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          {/* Staff Directory List */}
          <div className="space-y-3">
            <div className="flex items-center justify-between gap-2">
              <div className="relative flex-1">
                <Search className="w-3.5 h-3.5 absolute left-3 top-2.5 text-muted-foreground" />
                <input
                  type="text"
                  value={userSearchQuery}
                  onChange={(e) => setUserSearchQuery(e.target.value)}
                  placeholder="Search staff by name or email..."
                  className="w-full pl-8 pr-3 py-1.5 text-xs rounded-lg border border-border bg-card focus:outline-none focus:ring-1 focus:ring-primary"
                />
              </div>
              {isOwner && (
                <button
                  onClick={() => setShowCreateUserModal(true)}
                  className="px-3 py-1.5 rounded-lg bg-primary text-primary-foreground text-xs font-semibold hover:bg-primary/90 flex items-center gap-1 shrink-0"
                >
                  <UserPlus className="w-3.5 h-3.5" />
                  Add Branch Manager
                </button>
              )}
            </div>

            <div className="space-y-2 max-h-[600px] overflow-y-auto pr-1">
              {isLoadingUsers ? (
                <div className="p-6 text-center text-xs text-muted-foreground bg-card rounded-xl border border-border">
                  Loading staff directory...
                </div>
              ) : (
                (() => {
                  const matchesSearch = (u: StaffUser) =>
                    !userSearchQuery.trim() ||
                    u.full_name.toLowerCase().includes(userSearchQuery.toLowerCase()) ||
                    u.email.toLowerCase().includes(userSearchQuery.toLowerCase());

                  const owners = staffUsers.filter(
                    (u) => u.roles.some((r) => r.role_name === "owner") && matchesSearch(u)
                  );
                  const branchManagers = staffUsers.filter((u) =>
                    u.roles.some((r) => r.role_name === "branch_manager")
                  );
                  const childStaff = staffUsers.filter(
                    (u) =>
                      !u.roles.some((r) => r.role_name === "owner" || r.role_name === "branch_manager")
                  );
                  const assignedChildIds = new Set<string>();

                  const renderStaffRow = (staff: StaffUser, isChild = false) => {
                    const isSelected = selectedStaff?.id === staff.id;
                    const sessionPass = issuedPasswords[staff.id];
                    return (
                      <button
                        key={staff.id}
                        onClick={() => setSelectedStaff(staff)}
                        className={`w-full text-left p-3 rounded-xl border text-xs transition-all space-y-1 ${
                          isChild ? "ml-4 w-[calc(100%-1rem)]" : ""
                        } ${
                          isSelected
                            ? "bg-primary/10 border-primary shadow-sm"
                            : "bg-card hover:bg-muted/50 border-border"
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-bold text-foreground truncate flex items-center gap-1.5">
                            {isChild && <CornerDownRight className="w-3 h-3 text-muted-foreground shrink-0" />}
                            {staff.full_name}
                          </span>
                          <span
                            className={`px-2 py-0.5 rounded-full text-[10px] font-semibold shrink-0 ${
                              staff.is_active
                                ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                                : "bg-rose-500/15 text-rose-700 dark:text-rose-300"
                            }`}
                          >
                            {staff.is_active ? "Active" : "Suspended"}
                          </span>
                        </div>
                        <p className="text-[11px] text-muted-foreground truncate">ID: {staff.email}</p>
                        {sessionPass && (
                          <p className="text-[10px] font-mono text-emerald-700 dark:text-emerald-300 truncate">
                            Password: {revealedPasswords[staff.id] ? sessionPass : "••••••••"}
                          </p>
                        )}
                        <div className="flex flex-wrap gap-1 pt-0.5">
                          {staff.roles.map((r) => (
                            <span
                              key={r.id}
                              className="px-1.5 py-0.5 rounded bg-muted text-[10px] font-medium capitalize text-foreground"
                            >
                              {r.role_name.replace("_", " ")}
                              {r.branch_name ? ` · ${r.branch_name}` : ""}
                            </span>
                          ))}
                        </div>
                      </button>
                    );
                  };

                  const orphanChildren = childStaff.filter((c) => {
                    const cBranches = new Set(c.roles.map((r) => r.branch_id).filter(Boolean));
                    const hasBmParent = branchManagers.some((bm) => {
                      const bmBranches = new Set(bm.roles.map((r) => r.branch_id).filter(Boolean));
                      return bmBranches.size === 0 || Array.from(cBranches).some((b) => bmBranches.has(b));
                    });
                    return !hasBmParent && matchesSearch(c);
                  });

                  return (
                    <>
                      {owners.map((o) => renderStaffRow(o, false))}
                      {branchManagers.map((bm) => {
                        const bmBranches = new Set(bm.roles.map((r) => r.branch_id).filter(Boolean));
                        const children = childStaff.filter((c) => {
                          if (assignedChildIds.has(c.id)) return false;
                          const cBranches = new Set(c.roles.map((r) => r.branch_id).filter(Boolean));
                          const belongs =
                            bmBranches.size === 0 || Array.from(cBranches).some((b) => bmBranches.has(b));
                          if (belongs) assignedChildIds.add(c.id);
                          return belongs && matchesSearch(c);
                        });
                        if (!matchesSearch(bm) && children.length === 0) return null;
                        return (
                          <div key={bm.id} className="space-y-1.5 pt-1">
                            {renderStaffRow(bm, false)}
                            {children.map((child) => renderStaffRow(child, true))}
                          </div>
                        );
                      })}
                      {orphanChildren.length > 0 && (
                        <div className="space-y-1.5 pt-2">
                          <p className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground px-1">
                            Unassigned Branch Staff
                          </p>
                          {orphanChildren.map((c) => renderStaffRow(c, true))}
                        </div>
                      )}
                    </>
                  );
                })()
              )}
            </div>
          </div>

          {/* Selected Staff Access Detail */}
          <div className="lg:col-span-2 space-y-4">
            {!selectedStaff ? (
              <div className="p-10 text-center bg-card rounded-2xl border border-border text-xs text-muted-foreground">
                Select a staff member to manage account status, branch roles, and permission overrides.
              </div>
            ) : (
              <>
                {/* Account Status & Credentials Card */}
                <div className="p-5 rounded-2xl bg-card border border-border space-y-4">
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                    <div className="space-y-1">
                      <div className="flex items-center gap-2">
                        <h3 className="font-bold text-sm text-foreground">{selectedStaff.full_name}</h3>
                        <span
                          className={`px-2 py-0.5 rounded-full text-[10px] font-semibold ${
                            selectedStaff.is_active
                              ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                              : "bg-rose-500/15 text-rose-700 dark:text-rose-300"
                          }`}
                        >
                          {selectedStaff.is_active ? "Active Account" : "Suspended"}
                        </span>
                      </div>
                      <p className="text-xs text-muted-foreground">
                        {selectedStaff.email}
                        {selectedStaff.phone ? ` · ${selectedStaff.phone}` : ""}
                      </p>
                    </div>

                    <div className="flex flex-wrap items-center gap-2">
                      {isOwner && selectedStaff.id !== user?.id && (
                        <>
                          <button
                            onClick={() => {
                              setResetPasswordValue("");
                              setShowResetPasswordModal(true);
                            }}
                            disabled={isSaving}
                            className="px-3 py-2 rounded-xl border border-border text-xs font-semibold hover:bg-muted flex items-center gap-1.5 transition-all"
                          >
                            <Key className="w-3.5 h-3.5" />
                            Set / Reset Password
                          </button>
                          <button
                            onClick={() => handleToggleUserStatus(selectedStaff)}
                            disabled={isSaving}
                            className={`px-3.5 py-2 rounded-xl text-xs font-semibold flex items-center gap-1.5 transition-all ${
                              selectedStaff.is_active
                                ? "border border-rose-500/40 text-rose-600 dark:text-rose-400 hover:bg-rose-500/10"
                                : "bg-emerald-600 text-white hover:bg-emerald-700"
                            }`}
                          >
                            {selectedStaff.is_active ? (
                              <>
                                <Ban className="w-3.5 h-3.5" />
                                Suspend Account
                              </>
                            ) : (
                              <>
                                <Check className="w-3.5 h-3.5" />
                                Activate Account
                              </>
                            )}
                          </button>
                        </>
                      )}
                    </div>
                  </div>

                  {/* Login Credentials Summary */}
                  <div className="p-3 rounded-xl bg-background border border-border flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs">
                    <div className="space-y-0.5">
                      <p className="text-[11px] font-semibold text-muted-foreground">
                        Portal Login Credentials
                      </p>
                      <p className="font-mono text-foreground">
                        ID: <span className="font-semibold">{selectedStaff.email}</span>
                      </p>
                      {issuedPasswords[selectedStaff.id] ? (
                        <p className="font-mono text-emerald-700 dark:text-emerald-300 flex items-center gap-2">
                          <span>
                            Password:{" "}
                            {revealedPasswords[selectedStaff.id]
                              ? issuedPasswords[selectedStaff.id]
                              : "••••••••••••"}
                          </span>
                          <button
                            type="button"
                            onClick={() =>
                              setRevealedPasswords((prev) => ({
                                ...prev,
                                [selectedStaff.id]: !prev[selectedStaff.id],
                              }))
                            }
                            className="text-muted-foreground hover:text-foreground"
                            title="Show or hide password"
                          >
                            {revealedPasswords[selectedStaff.id] ? (
                              <EyeOff className="w-3.5 h-3.5" />
                            ) : (
                              <Eye className="w-3.5 h-3.5" />
                            )}
                          </button>
                        </p>
                      ) : (
                        <p className="text-[11px] text-muted-foreground">
                          Password: Encrypted (Argon2id). Use &ldquo;Set / Reset Password&rdquo; to issue a new visible password.
                        </p>
                      )}
                    </div>
                    <button
                      type="button"
                      onClick={() => handleCopyCredentials(selectedStaff)}
                      className="px-3 py-1.5 rounded-lg border border-border text-xs font-semibold hover:bg-muted flex items-center gap-1.5 shrink-0"
                    >
                      <Copy className="w-3.5 h-3.5" />
                      {copiedUserId === selectedStaff.id ? "Copied!" : "Copy Credentials"}
                    </button>
                  </div>
                </div>

                {/* Branch & Role Assignments */}
                <div className="p-5 rounded-2xl bg-card border border-border space-y-4">
                  <div className="flex items-center gap-2 border-b border-border pb-2.5">
                    <Building2 className="w-4 h-4 text-primary" />
                    <h4 className="font-bold text-xs uppercase tracking-wider text-foreground">
                      Branch & Role Assignments
                    </h4>
                  </div>

                  <div className="space-y-2">
                    {selectedStaff.roles.length === 0 ? (
                      <p className="text-xs text-muted-foreground">No active role assignments.</p>
                    ) : (
                      selectedStaff.roles.map((r) => (
                        <div
                          key={r.id}
                          className="flex items-center justify-between p-2.5 rounded-xl bg-background border border-border text-xs"
                        >
                          <div className="flex items-center gap-2">
                            <span className="font-semibold capitalize text-foreground">
                              {r.role_name.replace("_", " ")}
                            </span>
                            <span className="text-muted-foreground">
                              · {r.branch_name || "Organization-wide"}
                            </span>
                          </div>
                          {isOwner && r.role_name !== "owner" && (
                            <button
                              onClick={() =>
                                handleRemoveBranchRole(
                                  r.id,
                                  `${r.role_name.replace("_", " ")} (${r.branch_name || "All Branches"})`
                                )
                              }
                              className="p-1 rounded-lg text-muted-foreground hover:text-rose-600 hover:bg-rose-500/10 transition-colors"
                              title="Remove role assignment"
                            >
                              <X className="w-3.5 h-3.5" />
                            </button>
                          )}
                        </div>
                      ))
                    )}
                  </div>

                  {isOwner && (
                    <div className="pt-2 border-t border-border/60 flex flex-col sm:flex-row gap-2">
                      <select
                        value={assignRoleName}
                        onChange={(e) => setAssignRoleName(e.target.value)}
                        className="px-3 py-1.5 text-xs rounded-lg border border-border bg-background capitalize flex-1"
                      >
                        {roles
                          .filter((r) => r.name !== "owner")
                          .map((r) => (
                            <option key={r.id} value={r.name}>
                              {r.name.replace("_", " ")}
                            </option>
                          ))}
                      </select>
                      <select
                        value={assignBranchId}
                        onChange={(e) => setAssignBranchId(e.target.value)}
                        className="px-3 py-1.5 text-xs rounded-lg border border-border bg-background flex-1"
                      >
                        <option value="">All Branches (Org-wide)</option>
                        {branches.map((b) => (
                          <option key={b.id} value={b.id}>
                            {b.name}
                          </option>
                        ))}
                      </select>
                      <button
                        onClick={handleAssignBranchRole}
                        disabled={isSaving}
                        className="px-4 py-1.5 rounded-lg bg-primary text-primary-foreground text-xs font-semibold hover:bg-primary/90 disabled:opacity-50"
                      >
                        Assign Role
                      </button>
                    </div>
                  )}
                </div>

                {/* Per-User Permission Overrides */}
                <div className="p-5 rounded-2xl bg-card border border-border space-y-4">
                  <div className="flex items-center justify-between border-b border-border pb-2.5">
                    <div className="flex items-center gap-2">
                      <KeyRound className="w-4 h-4 text-primary" />
                      <div>
                        <h4 className="font-bold text-xs uppercase tracking-wider text-foreground">
                          Individual Permission Overrides
                        </h4>
                        <p className="text-[11px] text-muted-foreground">
                          Grant or explicitly deny permissions for this user without altering their role. Deny always takes precedence.
                        </p>
                      </div>
                    </div>
                  </div>

                  {isLoadingOverrides ? (
                    <p className="text-xs text-muted-foreground">Loading overrides...</p>
                  ) : userOverrides.length === 0 ? (
                    <p className="text-xs text-muted-foreground">
                      No custom overrides configured. Effective permissions inherit solely from assigned roles.
                    </p>
                  ) : (
                    <div className="space-y-2">
                      {userOverrides.map((ov) => (
                        <div
                          key={ov.id}
                          className="flex items-center justify-between p-2.5 rounded-xl bg-background border border-border text-xs"
                        >
                          <div className="space-y-0.5">
                            <div className="flex items-center gap-2">
                              <span
                                className={`px-1.5 py-0.5 rounded text-[10px] font-bold uppercase ${
                                  ov.effect === "allow"
                                    ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                                    : "bg-rose-500/15 text-rose-700 dark:text-rose-300"
                                }`}
                              >
                                {ov.effect}
                              </span>
                              <span className="font-mono font-semibold text-foreground">
                                {ov.permission_code}
                              </span>
                              <span className="text-muted-foreground text-[11px]">
                                · {ov.branch_name || "Organization-wide"}
                              </span>
                            </div>
                            {ov.reason && (
                              <p className="text-[11px] text-muted-foreground">{ov.reason}</p>
                            )}
                          </div>
                          {isOwner && selectedStaff.id !== user?.id && (
                            <button
                              onClick={() => handleDeleteUserOverride(ov)}
                              className="p-1.5 rounded-lg text-muted-foreground hover:text-rose-600 hover:bg-rose-500/10 transition-colors"
                              title="Delete override"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </button>
                          )}
                        </div>
                      ))}
                    </div>
                  )}

                  {isOwner && selectedStaff.id !== user?.id && (
                    <div className="pt-3 border-t border-border/60 grid grid-cols-1 sm:grid-cols-2 gap-2">
                      <select
                        value={overridePermCode}
                        onChange={(e) => setOverridePermCode(e.target.value)}
                        className="px-3 py-1.5 text-xs rounded-lg border border-border bg-background font-mono"
                      >
                        <option value="">Select permission...</option>
                        {permissions.map((p) => (
                          <option key={p.id} value={p.code}>
                            {p.code}
                          </option>
                        ))}
                      </select>
                      <select
                        value={overrideEffect}
                        onChange={(e) => setOverrideEffect(e.target.value as "allow" | "deny")}
                        className="px-3 py-1.5 text-xs rounded-lg border border-border bg-background"
                      >
                        <option value="allow">Allow (Grant extra access)</option>
                        <option value="deny">Deny (Explicitly block)</option>
                      </select>
                      <select
                        value={overrideBranchId}
                        onChange={(e) => setOverrideBranchId(e.target.value)}
                        className="px-3 py-1.5 text-xs rounded-lg border border-border bg-background"
                      >
                        <option value="">Organization-wide</option>
                        {branches.map((b) => (
                          <option key={b.id} value={b.id}>
                            {b.name}
                          </option>
                        ))}
                      </select>
                      <div className="flex gap-2">
                        <input
                          type="text"
                          value={overrideReason}
                          onChange={(e) => setOverrideReason(e.target.value)}
                          placeholder="Reason (optional)"
                          className="flex-1 px-3 py-1.5 text-xs rounded-lg border border-border bg-background"
                        />
                        <button
                          onClick={handleSaveUserOverride}
                          disabled={!overridePermCode || isSaving}
                          className="px-3.5 py-1.5 rounded-lg bg-primary text-primary-foreground text-xs font-semibold hover:bg-primary/90 disabled:opacity-50 shrink-0"
                        >
                          Save
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              </>
            )}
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

      {/* Create Custom Role Dialog */}
      <Dialog
        isOpen={showCreateRoleModal}
        onClose={() => setShowCreateRoleModal(false)}
        title="Create Custom Non-System Role"
        description="Define a new role name and assign permissions from the Role Matrix."
      >
        <form onSubmit={handleCreateCustomRole} className="space-y-4">
          <div className="space-y-1.5">
            <label className="text-xs font-semibold text-foreground">Role Name</label>
            <input
              type="text"
              required
              value={newRoleName}
              onChange={(e) => setNewRoleName(e.target.value)}
              placeholder="e.g. senior_stylist"
              className="w-full px-3 py-2 text-xs rounded-xl border border-border bg-background"
            />
          </div>
          <div className="space-y-1.5">
            <label className="text-xs font-semibold text-foreground">Description</label>
            <input
              type="text"
              value={newRoleDesc}
              onChange={(e) => setNewRoleDesc(e.target.value)}
              placeholder="Optional description of scope"
              className="w-full px-3 py-2 text-xs rounded-xl border border-border bg-background"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={() => setShowCreateRoleModal(false)}
              className="px-4 py-2 rounded-xl border border-border text-xs font-semibold hover:bg-muted"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={isSaving}
              className="px-4 py-2 rounded-xl bg-primary text-primary-foreground text-xs font-semibold hover:bg-primary/90 disabled:opacity-50"
            >
              {isSaving ? "Creating..." : "Create Role"}
            </button>
          </div>
        </form>
      </Dialog>

      {/* Create Branch Manager Account Dialog */}
      <Dialog
        isOpen={showCreateUserModal}
        onClose={() => setShowCreateUserModal(false)}
        title="Create Branch Manager Account"
        description="Owner creates Branch Manager logins here. Receptionist & Stylist logins are created by the Branch Manager in the Branch Manager Portal."
      >
        <form onSubmit={handleCreateStaffUser} className="space-y-3">
          <div className="space-y-1">
            <label className="text-xs font-semibold text-foreground">Full Name</label>
            <input
              type="text"
              required
              value={newUserFullName}
              onChange={(e) => setNewUserFullName(e.target.value)}
              placeholder="e.g. Ananya Sen"
              className="w-full px-3 py-2 text-xs rounded-xl border border-border bg-background"
            />
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="space-y-1">
              <label className="text-xs font-semibold text-foreground">Email</label>
              <input
                type="email"
                required
                value={newUserEmail}
                onChange={(e) => setNewUserEmail(e.target.value)}
                placeholder="staff@salon360.com"
                className="w-full px-3 py-2 text-xs rounded-xl border border-border bg-background"
              />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-semibold text-foreground">Phone</label>
              <input
                type="text"
                value={newUserPhone}
                onChange={(e) => setNewUserPhone(e.target.value)}
                placeholder="+91..."
                className="w-full px-3 py-2 text-xs rounded-xl border border-border bg-background"
              />
            </div>
          </div>
          <div className="space-y-1">
            <label className="text-xs font-semibold text-foreground">Initial Password</label>
            <input
              type="password"
              required
              minLength={8}
              value={newUserPassword}
              onChange={(e) => setNewUserPassword(e.target.value)}
              placeholder="Minimum 8 characters"
              className="w-full px-3 py-2 text-xs rounded-xl border border-border bg-background"
            />
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="space-y-1">
              <label className="text-xs font-semibold text-foreground">Role</label>
              <div className="w-full px-3 py-2 text-xs rounded-xl border border-border bg-muted/50 text-foreground font-semibold">
                Branch Manager
              </div>
            </div>
            <div className="space-y-1">
              <label className="text-xs font-semibold text-foreground">Assigned Branch</label>
              <select
                value={newUserBranchId}
                onChange={(e) => setNewUserBranchId(e.target.value)}
                className="w-full px-3 py-2 text-xs rounded-xl border border-border bg-background"
              >
                <option value="">All Branches</option>
                {branches.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.name}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={() => setShowCreateUserModal(false)}
              className="px-4 py-2 rounded-xl border border-border text-xs font-semibold hover:bg-muted"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={isSaving}
              className="px-4 py-2 rounded-xl bg-primary text-primary-foreground text-xs font-semibold hover:bg-primary/90 disabled:opacity-50"
            >
              {isSaving ? "Creating..." : "Create Branch Manager"}
            </button>
          </div>
        </form>
      </Dialog>

      {/* Set / Reset Staff Password Dialog */}
      <Dialog
        isOpen={showResetPasswordModal}
        onClose={() => setShowResetPasswordModal(false)}
        title={`Set / Reset Password for ${selectedStaff?.full_name || "Staff"}`}
        description="Existing passwords are stored as one-way Argon2id hashes. Setting a new password immediately displays it for you to copy and revokes old sessions."
      >
        <form onSubmit={handleResetStaffPassword} className="space-y-4">
          <div className="space-y-1">
            <label className="text-xs font-semibold text-foreground">Login ID (Email)</label>
            <div className="w-full px-3 py-2 text-xs rounded-xl border border-border bg-muted/50 font-mono text-foreground">
              {selectedStaff?.email}
            </div>
          </div>
          <div className="space-y-1">
            <label className="text-xs font-semibold text-foreground">New Password</label>
            <input
              type="text"
              required
              minLength={8}
              value={resetPasswordValue}
              onChange={(e) => setResetPasswordValue(e.target.value)}
              placeholder="Minimum 8 characters"
              className="w-full px-3 py-2 text-xs rounded-xl border border-border bg-background font-mono"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={() => setShowResetPasswordModal(false)}
              className="px-4 py-2 rounded-xl border border-border text-xs font-semibold hover:bg-muted"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={isSaving || resetPasswordValue.length < 8}
              className="px-4 py-2 rounded-xl bg-primary text-primary-foreground text-xs font-semibold hover:bg-primary/90 disabled:opacity-50"
            >
              {isSaving ? "Saving..." : "Set New Password"}
            </button>
          </div>
        </form>
      </Dialog>

      {/* Sensitive Action Confirmation Dialog */}
      <ConfirmDialog
        isOpen={Boolean(confirmAction)}
        onClose={() => setConfirmAction(null)}
        onConfirm={async () => {
          if (!confirmAction) return;
          const action = confirmAction.onConfirm;
          setConfirmAction(null);
          await action();
        }}
        title={confirmAction?.title || "Confirm Action"}
        description={confirmAction?.description || ""}
        confirmText={confirmAction?.confirmText || "Confirm"}
        variant={confirmAction?.variant || "primary"}
        isLoading={isSaving}
      />
    </div>
  );
}
