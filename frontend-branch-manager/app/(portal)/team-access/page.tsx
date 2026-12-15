"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  PortalBadge,
  PortalButton,
  PortalCard,
  PortalInput,
  usePortalAuth,
} from "@salon360/portal-shared";
import { Ban, Check, Copy, Eye, EyeOff, Key, RefreshCw, Search, ShieldAlert, UserPlus, Users } from "lucide-react";

interface StaffBranchRole {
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
  roles: StaffBranchRole[];
}

export default function BranchTeamAccessPage() {
  const { user, branches, activeBranch, hasPermission, apiFetch } = usePortalAuth();
  const canManageUsers = hasPermission("users.manage", activeBranch?.id);

  const [staffUsers, setStaffUsers] = useState<StaffUser[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [statusMessage, setStatusMessage] = useState<{ type: "success" | "error"; text: string } | null>(null);

  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [password, setPassword] = useState("");
  const [roleName, setRoleName] = useState<"receptionist" | "stylist">("receptionist");
  const [branchId, setBranchId] = useState("");
  const [issuedPasswords, setIssuedPasswords] = useState<Record<string, string>>({});
  const [revealedPasswords, setRevealedPasswords] = useState<Record<string, boolean>>({});
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [resetTarget, setResetTarget] = useState<StaffUser | null>(null);
  const [resetPassValue, setResetPassValue] = useState("");

  useEffect(() => {
    if (!branchId && activeBranch?.id) {
      setBranchId(activeBranch.id);
    } else if (!branchId && branches.length > 0) {
      setBranchId(branches[0].id);
    }
  }, [activeBranch?.id, branches, branchId]);

  const loadUsers = useCallback(async () => {
    setIsLoading(true);
    try {
      const res = await apiFetch("/users");
      if (res.ok) {
        const data: StaffUser[] = await res.json();
        setStaffUsers(data);
      } else {
        setStatusMessage({ type: "error", text: "Unable to load branch staff logins." });
      }
    } catch {
      setStatusMessage({ type: "error", text: "Network error while loading staff logins." });
    } finally {
      setIsLoading(false);
    }
  }, [apiFetch]);

  useEffect(() => {
    if (canManageUsers) {
      loadUsers();
    } else {
      setIsLoading(false);
    }
  }, [canManageUsers, loadUsers]);

  const handleCreateAccount = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!fullName.trim() || !email.trim() || !password || !branchId) return;

    setIsSaving(true);
    setStatusMessage(null);
    try {
      const res = await apiFetch("/users", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          full_name: fullName.trim(),
          email: email.trim(),
          phone: phone.trim() || undefined,
          password,
          role_name: roleName,
          branch_id: branchId,
        }),
      });
      if (res.ok) {
        const createdUser: StaffUser = await res.json();
        const createdName = fullName.trim();
        const issuedPass = password;
        setIssuedPasswords((prev) => ({ ...prev, [createdUser.id]: issuedPass }));
        setRevealedPasswords((prev) => ({ ...prev, [createdUser.id]: true }));
        setFullName("");
        setEmail("");
        setPhone("");
        setPassword("");
        await loadUsers();
        setStatusMessage({
          type: "success",
          text: `${roleName === "receptionist" ? "Receptionist" : "Stylist"} login created for ${createdName} (${createdUser.email}).`,
        });
      } else {
        const err = await res.json().catch(() => ({}));
        setStatusMessage({
          type: "error",
          text: err?.error?.message || err?.detail || "Failed to create staff login.",
        });
      }
    } catch {
      setStatusMessage({ type: "error", text: "Network error while creating staff login." });
    } finally {
      setIsSaving(false);
    }
  };

  const handleToggleStatus = async (staff: StaffUser) => {
    setIsSaving(true);
    setStatusMessage(null);
    const nextActive = !staff.is_active;
    try {
      const res = await apiFetch(`/users/${staff.id}/status`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          is_active: nextActive,
          reason: nextActive ? "Activated by Branch Manager" : "Suspended by Branch Manager",
        }),
      });
      if (res.ok) {
        await loadUsers();
        setStatusMessage({
          type: "success",
          text: `${staff.full_name} is now ${nextActive ? "active" : "suspended"}.`,
        });
      } else {
        const err = await res.json().catch(() => ({}));
        setStatusMessage({
          type: "error",
          text: err?.error?.message || err?.detail || "Failed to update account status.",
        });
      }
    } catch {
      setStatusMessage({ type: "error", text: "Network error while updating account status." });
    } finally {
      setIsSaving(false);
    }
  };

  const handleResetPassword = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!resetTarget || resetPassValue.length < 8) return;
    setIsSaving(true);
    setStatusMessage(null);
    try {
      const res = await apiFetch(`/users/${resetTarget.id}/password`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ password: resetPassValue }),
      });
      if (res.ok) {
        const tid = resetTarget.id;
        const np = resetPassValue;
        setIssuedPasswords((prev) => ({ ...prev, [tid]: np }));
        setRevealedPasswords((prev) => ({ ...prev, [tid]: true }));
        setStatusMessage({
          type: "success",
          text: `New password set for ${resetTarget.full_name} (${resetTarget.email}).`,
        });
        setResetTarget(null);
        setResetPassValue("");
      } else {
        const err = await res.json().catch(() => ({}));
        setStatusMessage({
          type: "error",
          text: err?.error?.message || err?.detail || "Failed to reset password.",
        });
      }
    } catch {
      setStatusMessage({ type: "error", text: "Network error while resetting password." });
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
    setCopiedId(staff.id);
    setTimeout(() => setCopiedId(null), 2000);
  };

  if (!canManageUsers) {
    return (
      <PortalCard className="p-8 text-center space-y-2">
        <ShieldAlert className="w-8 h-8 text-amber-600 mx-auto" />
        <h2 className="text-base font-bold text-slate-900">Access Restricted</h2>
        <p className="text-xs text-slate-500">
          Your account does not currently have the <code>users.manage</code> permission for this branch.
        </p>
      </PortalCard>
    );
  }

  const filteredUsers = staffUsers.filter(
    (u) =>
      !searchQuery.trim() ||
      u.full_name.toLowerCase().includes(searchQuery.toLowerCase()) ||
      u.email.toLowerCase().includes(searchQuery.toLowerCase())
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-900 flex items-center gap-2">
            <Users className="w-5 h-5 text-rose-600" />
            Receptionist &amp; Stylist Logins
          </h1>
          <p className="text-xs text-slate-500 mt-0.5">
            Create and manage individual portal credentials for Receptionists and Stylists in your branch ({activeBranch?.name || user?.full_name}).
          </p>
        </div>
        <PortalButton variant="outline" onClick={loadUsers} disabled={isLoading}>
          <RefreshCw className="w-3.5 h-3.5 mr-1.5" />
          Refresh
        </PortalButton>
      </div>

      {statusMessage && (
        <div
          className={`p-3.5 rounded-xl text-xs font-medium border ${
            statusMessage.type === "success"
              ? "bg-emerald-50 text-emerald-800 border-emerald-200"
              : "bg-rose-50 text-rose-800 border-rose-200"
          }`}
        >
          {statusMessage.text}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Create Receptionist / Stylist Form */}
        <PortalCard className="p-5 space-y-4 h-fit">
          <div className="flex items-center gap-2 pb-2 border-b border-slate-100">
            <UserPlus className="w-4 h-4 text-rose-600" />
            <h2 className="text-sm font-bold text-slate-900">Create Team Login</h2>
          </div>

          <form onSubmit={handleCreateAccount} className="space-y-3">
            <div className="space-y-1">
              <label className="text-xs font-semibold text-slate-700">Role</label>
              <select
                value={roleName}
                onChange={(e) => setRoleName(e.target.value as "receptionist" | "stylist")}
                className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs text-slate-900 focus:border-rose-500 focus:outline-none"
              >
                <option value="receptionist">Receptionist (Receptionist Portal)</option>
                <option value="stylist">Stylist (Stylist Portal)</option>
              </select>
            </div>

            <div className="space-y-1">
              <label className="text-xs font-semibold text-slate-700">Branch</label>
              <select
                value={branchId}
                onChange={(e) => setBranchId(e.target.value)}
                required
                className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs text-slate-900 focus:border-rose-500 focus:outline-none"
              >
                {branches.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.name}
                  </option>
                ))}
              </select>
            </div>

            <div className="space-y-1">
              <label className="text-xs font-semibold text-slate-700">Full Name</label>
              <PortalInput
                required
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="e.g. Riya Chatterjee"
              />
            </div>

            <div className="space-y-1">
              <label className="text-xs font-semibold text-slate-700">Email (Login ID)</label>
              <PortalInput
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="riya@salon360.com"
              />
            </div>

            <div className="space-y-1">
              <label className="text-xs font-semibold text-slate-700">Phone</label>
              <PortalInput
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                placeholder="+91..."
              />
            </div>

            <div className="space-y-1">
              <label className="text-xs font-semibold text-slate-700">Initial Password</label>
              <PortalInput
                type="password"
                required
                minLength={8}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Minimum 8 characters"
              />
            </div>

            <PortalButton type="submit" disabled={isSaving} className="w-full justify-center">
              {isSaving ? "Creating..." : `Create ${roleName === "receptionist" ? "Receptionist" : "Stylist"} Login`}
            </PortalButton>
          </form>
        </PortalCard>

        {/* Branch Team Directory */}
        <PortalCard className="lg:col-span-2 p-5 space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-3 border-b border-slate-100">
            <div>
              <h2 className="text-sm font-bold text-slate-900">Branch Team Accounts</h2>
              <p className="text-[11px] text-slate-500">
                Showing Receptionist and Stylist logins assigned to your branch.
              </p>
            </div>
            <div className="relative w-full sm:w-64">
              <Search className="w-3.5 h-3.5 absolute left-3 top-2.5 text-slate-400" />
              <PortalInput
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search name or email..."
                className="pl-8"
              />
            </div>
          </div>

          {isLoading ? (
            <p className="text-xs text-slate-500 py-8 text-center">Loading team accounts...</p>
          ) : filteredUsers.length === 0 ? (
            <p className="text-xs text-slate-500 py-8 text-center">
              No Receptionist or Stylist accounts found for your branch yet.
            </p>
          ) : (
            <div className="space-y-2.5">
              {filteredUsers.map((staff) => (
                <div
                  key={staff.id}
                  className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-3.5 rounded-xl border border-slate-200 bg-slate-50/50"
                >
                  <div className="space-y-1">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="text-xs font-bold text-slate-900">{staff.full_name}</span>
                      <PortalBadge variant={staff.is_active ? "success" : "warning"}>
                        {staff.is_active ? "Active" : "Suspended"}
                      </PortalBadge>
                      {staff.roles.map((r) => (
                        <PortalBadge key={r.id} variant="primary">
                          {r.role_name}
                          {r.branch_name ? ` · ${r.branch_name}` : ""}
                        </PortalBadge>
                      ))}
                    </div>
                    <p className="text-[11px] text-slate-500 font-mono">
                      ID: {staff.email}
                      {staff.phone ? ` · ${staff.phone}` : ""}
                    </p>
                    {issuedPasswords[staff.id] ? (
                      <p className="text-[11px] font-mono text-emerald-700 flex items-center gap-2">
                        <span>
                          Password: {revealedPasswords[staff.id] ? issuedPasswords[staff.id] : "••••••••"}
                        </span>
                        <button
                          type="button"
                          onClick={() =>
                            setRevealedPasswords((prev) => ({
                              ...prev,
                              [staff.id]: !prev[staff.id],
                            }))
                          }
                          className="text-slate-500 hover:text-slate-800"
                        >
                          {revealedPasswords[staff.id] ? (
                            <EyeOff className="w-3.5 h-3.5" />
                          ) : (
                            <Eye className="w-3.5 h-3.5" />
                          )}
                        </button>
                      </p>
                    ) : (
                      <p className="text-[10px] text-slate-400">
                        Password: Encrypted (Argon2id). Use &ldquo;Reset Password&rdquo; to issue a visible password.
                      </p>
                    )}
                  </div>

                  <div className="flex items-center gap-2 shrink-0 flex-wrap">
                    <PortalButton
                      variant="outline"
                      onClick={() => handleCopyCredentials(staff)}
                    >
                      <Copy className="w-3.5 h-3.5 mr-1" />
                      {copiedId === staff.id ? "Copied" : "Copy"}
                    </PortalButton>
                    <PortalButton
                      variant="outline"
                      onClick={() => {
                        setResetTarget(staff);
                        setResetPassValue("");
                      }}
                    >
                      <Key className="w-3.5 h-3.5 mr-1" />
                      Reset Password
                    </PortalButton>
                    <PortalButton
                      variant="outline"
                      disabled={isSaving}
                      onClick={() => handleToggleStatus(staff)}
                    >
                      {staff.is_active ? (
                        <>
                          <Ban className="w-3.5 h-3.5 mr-1.5 text-rose-600" />
                          Suspend
                        </>
                      ) : (
                        <>
                          <Check className="w-3.5 h-3.5 mr-1.5 text-emerald-600" />
                          Activate
                        </>
                      )}
                    </PortalButton>
                  </div>
                </div>
              ))}
            </div>
          )}

          {resetTarget && (
            <form
              onSubmit={handleResetPassword}
              className="mt-4 p-4 rounded-xl border border-rose-200 bg-rose-50/40 space-y-3"
            >
              <div className="flex items-center justify-between">
                <p className="text-xs font-bold text-slate-900">
                  Set New Password for {resetTarget.full_name} ({resetTarget.email})
                </p>
                <button
                  type="button"
                  onClick={() => setResetTarget(null)}
                  className="text-xs text-slate-500 hover:text-slate-900"
                >
                  Cancel
                </button>
              </div>
              <div className="flex flex-col sm:flex-row gap-2">
                <PortalInput
                  type="text"
                  required
                  minLength={8}
                  value={resetPassValue}
                  onChange={(e) => setResetPassValue(e.target.value)}
                  placeholder="Enter new password (min 8 chars)"
                  className="flex-1 font-mono"
                />
                <PortalButton type="submit" disabled={isSaving || resetPassValue.length < 8}>
                  {isSaving ? "Saving..." : "Save Password"}
                </PortalButton>
              </div>
            </form>
          )}
        </PortalCard>
      </div>
    </div>
  );
}
