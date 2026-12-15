"use client";

import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { PortalThemeProvider } from "./portal-theme-provider";
import {
  clearPortalCache,
  createPortalApiClient,
  fetchAccessibleBranches,
  fetchCurrentUser,
  fetchPermissionVersion,
  loginStaff,
  logoutStaff,
  refreshStaffSession,
} from "../api/client";
import {
  hasPermission as checkPermission,
  hasPortalAccess,
  hasRole as checkRole,
  isOwnerUser,
} from "../auth/permissions";
import { BranchSummary, PortalRole, UserSummary } from "../types/auth";

interface PortalAuthContextValue {
  user: UserSummary | null;
  token: string | null;
  branches: BranchSummary[];
  activeBranch: BranchSummary | null;
  setActiveBranchId: (id: string) => void;
  isLoading: boolean;
  isOwner: boolean;
  hasAccess: boolean;
  hasRole: (roleName: string, branchId?: string | null) => boolean;
  hasPermission: (permissionCode: string, branchId?: string | null) => boolean;
  login: (email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  apiFetch: (path: string, init?: RequestInit) => Promise<Response>;
}

const PortalAuthContext = createContext<PortalAuthContextValue | undefined>(undefined);

function resolveExpiresAtMs(accessToken: string, expiresInSec?: number): number {
  const ttlSec = Number(expiresInSec) > 0 ? Number(expiresInSec) : 900;
  let expiresAt = Date.now() + ttlSec * 1000;
  try {
    const parts = accessToken.split(".");
    if (parts.length === 3) {
      const payload = JSON.parse(atob(parts[1].replace(/-/g, "+").replace(/_/g, "/")));
      if (typeof payload?.exp === "number" && payload.exp > 0) {
        expiresAt = Math.min(expiresAt, payload.exp * 1000);
      }
    }
  } catch {
    // Fallback to expires_in TTL
  }
  return expiresAt;
}

export function PortalAuthProvider({
  children,
  allowedRoles,
  defaultRedirectPath,
}: {
  children: React.ReactNode;
  allowedRoles: PortalRole[];
  defaultRedirectPath: string;
}) {
  const router = useRouter();
  const [user, setUser] = useState<UserSummary | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [expiresAt, setExpiresAt] = useState<number | null>(null);
  const [branches, setBranches] = useState<BranchSummary[]>([]);
  const [activeBranchId, setActiveBranchIdState] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  const tokenRef = useRef<string | null>(null);
  tokenRef.current = token;
  const activeBranchIdRef = useRef<string | null>(null);
  const expiringRef = useRef(false);

  const allowedRolesKey = allowedRoles.join(",");
  const stableAllowedRoles = useMemo(
    () => allowedRolesKey.split(",").filter(Boolean) as PortalRole[],
    [allowedRolesKey]
  );
  const targetPortal = stableAllowedRoles[0];

  const loadBranches = useCallback(async (accessToken: string) => {
    try {
      const list = await fetchAccessibleBranches(accessToken);
      setBranches(list);
      if (list.length > 0) {
        const saved =
          typeof window !== "undefined" ? localStorage.getItem("salon360_active_branch_id") : null;
        if (saved && list.some((b) => b.id === saved)) {
          setActiveBranchIdState(saved);
        } else {
          setActiveBranchIdState(list[0].id);
        }
      }
    } catch {
      // Keep existing branches on transient error
    }
  }, []);

  const expireSession = useCallback(() => {
    if (expiringRef.current) return;
    expiringRef.current = true;
    setUser(null);
    setToken(null);
    setExpiresAt(null);
    setBranches([]);
    router.replace("/login?expired=1");
    setTimeout(() => {
      expiringRef.current = false;
    }, 1000);
  }, [router]);

  const refreshAccessToken = useCallback(async (): Promise<string | null> => {
    const result = await refreshStaffSession(targetPortal);
    if (result.status === "ok") {
      const nextToken = result.data.access_token;
      const nextExp = resolveExpiresAtMs(nextToken, result.data.expires_in);
      let nextUser = result.data.user;
      try {
        nextUser = await fetchCurrentUser(nextToken);
      } catch {
        // Use user summary from refresh response if /me has transient blip
      }
      if (!nextUser.is_active || !hasPortalAccess(nextUser, stableAllowedRoles)) {
        await logoutStaff(targetPortal);
        expireSession();
        return null;
      }
      setToken(nextToken);
      setExpiresAt(nextExp);
      setUser(nextUser);
      return nextToken;
    }
    if (result.status === "unauthorized") {
      expireSession();
      return null;
    }
    // Temporary network error: keep current session state intact
    return null;
  }, [targetPortal, stableAllowedRoles, expireSession]);

  // Initial session restoration on startup/refresh using portal-scoped HttpOnly refresh cookie
  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const result = await refreshStaffSession(targetPortal);
        if (!active) return;
        if (result.status === "ok") {
          const nextToken = result.data.access_token;
          const nextExp = resolveExpiresAtMs(nextToken, result.data.expires_in);
          const verifiedUser = result.data.user || (await fetchCurrentUser(nextToken));
          if (!active) return;
          if (!verifiedUser.is_active) {
            await logoutStaff(targetPortal);
            return;
          }
          setToken(nextToken);
          setExpiresAt(nextExp);
          setUser(verifiedUser);
          if (hasPortalAccess(verifiedUser, stableAllowedRoles)) {
            await loadBranches(nextToken);
          }
        }
      } finally {
        if (active) setIsLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [targetPortal, stableAllowedRoles, loadBranches]);

  // Proactive silent access-token renewal before the short-lived JWT expires (prevents auto-logout)
  useEffect(() => {
    if (!token || !expiresAt) return;
    const refreshLeadMs = 60_000;
    const delayMs = Math.max(5_000, expiresAt - Date.now() - refreshLeadMs);

    const timerId = window.setTimeout(() => {
      refreshAccessToken();
    }, delayMs);

    const handleVisibilityOrFocus = () => {
      if (document.visibilityState === "visible" && Date.now() >= expiresAt - refreshLeadMs) {
        refreshAccessToken();
      }
    };
    window.addEventListener("focus", handleVisibilityOrFocus);
    document.addEventListener("visibilitychange", handleVisibilityOrFocus);

    return () => {
      window.clearTimeout(timerId);
      window.removeEventListener("focus", handleVisibilityOrFocus);
      document.removeEventListener("visibilitychange", handleVisibilityOrFocus);
    };
  }, [token, expiresAt, refreshAccessToken]);

  const setActiveBranchId = useCallback((id: string) => {
    clearPortalCache();
    setActiveBranchIdState(id);
    if (typeof window !== "undefined") {
      localStorage.setItem("salon360_active_branch_id", id);
    }
  }, []);

  const login = useCallback(
    async (email: string, password: string) => {
      const res = await loginStaff(email, password, targetPortal);
      const verifiedUser = await fetchCurrentUser(res.access_token);
      if (!verifiedUser.is_active) {
        await logoutStaff(targetPortal);
        throw new Error("Your account is deactivated. Please contact your administrator.");
      }
      if (verifiedUser.roles.length === 0) {
        await logoutStaff(targetPortal);
        throw new Error("Your account has no assigned role or branch access.");
      }
      if (!hasPortalAccess(verifiedUser, stableAllowedRoles)) {
        await logoutStaff(targetPortal);
        throw new Error("Access denied: your account is not authorized for this portal.");
      }
      const nextExp = resolveExpiresAtMs(res.access_token, res.expires_in);
      setToken(res.access_token);
      setExpiresAt(nextExp);
      setUser(verifiedUser);
      await loadBranches(res.access_token);
      router.push(defaultRedirectPath);
    },
    [targetPortal, stableAllowedRoles, defaultRedirectPath, loadBranches, router]
  );

  const syncCurrentUser = useCallback(async () => {
    const activeToken = tokenRef.current;
    if (!activeToken) return;
    try {
      const freshUser = await fetchCurrentUser(activeToken);
      if (!freshUser.is_active) {
        await logoutStaff(targetPortal);
        expireSession();
        return;
      }
      setUser(freshUser);
      await loadBranches(activeToken);
    } catch {
      // Access token may have just expired; try silent refresh before expiring session
      await refreshAccessToken();
    }
  }, [targetPortal, expireSession, loadBranches, refreshAccessToken]);

  // Prompt permission-version synchronization (without logging out on transient errors)
  useEffect(() => {
    if (!token || !user) return;
    let active = true;
    const checkVersion = async () => {
      if (!active || !tokenRef.current || document.visibilityState !== "visible") return;
      const status = await fetchPermissionVersion(tokenRef.current);
      if (!active) return;
      if (!status) {
        await refreshAccessToken();
        return;
      }
      if (!status.is_active) {
        await logoutStaff(targetPortal);
        expireSession();
        return;
      }
      if (status.permission_version && status.permission_version !== user.permission_version) {
        await syncCurrentUser();
      }
    };
    const onFocus = () => {
      checkVersion();
    };
    const onVisibility = () => {
      if (document.visibilityState === "visible") checkVersion();
    };
    window.addEventListener("focus", onFocus);
    document.addEventListener("visibilitychange", onVisibility);
    const interval = setInterval(checkVersion, 45_000);
    return () => {
      active = false;
      window.removeEventListener("focus", onFocus);
      document.removeEventListener("visibilitychange", onVisibility);
      clearInterval(interval);
    };
  }, [token, user, targetPortal, syncCurrentUser, refreshAccessToken, expireSession]);

  const logout = useCallback(async () => {
    clearPortalCache();
    await logoutStaff(targetPortal);
    setUser(null);
    setToken(null);
    setExpiresAt(null);
    setBranches([]);
    router.push("/login");
  }, [targetPortal, router]);

  const activeBranch = useMemo(
    () => branches.find((b) => b.id === activeBranchId) || branches[0] || null,
    [branches, activeBranchId]
  );
  activeBranchIdRef.current = activeBranch?.id || null;

  const apiFetch = useMemo(
    () =>
      createPortalApiClient(
        () => tokenRef.current,
        () => activeBranchIdRef.current,
        refreshAccessToken,
        (nextVer) => {
          if (user?.permission_version && nextVer !== user.permission_version) {
            syncCurrentUser();
          }
        }
      ),
    [refreshAccessToken, user?.permission_version, syncCurrentUser]
  );

  const value: PortalAuthContextValue = {
    user,
    token,
    branches,
    activeBranch,
    setActiveBranchId,
    isLoading,
    isOwner: isOwnerUser(user),
    hasAccess: hasPortalAccess(user, stableAllowedRoles),
    hasRole: (roleName, branchId) => checkRole(user, roleName, branchId),
    hasPermission: (code, branchId) => checkPermission(user, code, branchId),
    login,
    logout,
    apiFetch,
  };

  return (
    <PortalThemeProvider>
      <PortalAuthContext.Provider value={value}>{children}</PortalAuthContext.Provider>
    </PortalThemeProvider>
  );
}

export function usePortalAuth() {
  const ctx = useContext(PortalAuthContext);
  if (!ctx) throw new Error("usePortalAuth must be used inside PortalAuthProvider");
  return ctx;
}
