"use client";

import React, { createContext, useContext, useEffect, useState, useCallback } from "react";
import { useRouter } from "next/navigation";

export interface RoleBranchAssignment {
  role: string;
  branch_id?: string | null;
  permissions?: string[];
}

export interface UserSummary {
  id: string;
  email: string;
  full_name: string;
  organization_id: string;
  is_active: boolean;
  roles: RoleBranchAssignment[];
  permissions: string[];
}

interface AuthContextType {
  user: UserSummary | null;
  token: string | null;
  isLoading: boolean;
  isOwner: boolean;
  hasPermission: (permissionCode: string, branchId?: string | null) => boolean;
  hasRole: (roleName: string, branchId?: string | null) => boolean;
  login: (email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  refresh: () => Promise<void>;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

function getApiBaseUrl(): string {
  if (process.env.NEXT_PUBLIC_API_BASE_URL) {
    return process.env.NEXT_PUBLIC_API_BASE_URL;
  }
  if (typeof window !== "undefined" && window.location.hostname === "127.0.0.1") {
    return "http://127.0.0.1:8000/api/v1";
  }
  return "http://localhost:8000/api/v1";
}

interface RefreshResult {
  access_token: string;
  user: UserSummary;
}

// Preserves authenticated session across Next.js route-group transitions ((auth) -> (dashboard))
// and deduplicates concurrent React StrictMode /auth/refresh calls against single-use rotation.
let cachedAuthSession: { token: string; user: UserSummary } | null = null;
let inFlightRefreshPromise: Promise<RefreshResult | null> | null = null;

async function performDeduplicatedRefresh(): Promise<RefreshResult | null> {
  if (inFlightRefreshPromise) {
    return inFlightRefreshPromise;
  }

  inFlightRefreshPromise = (async () => {
    try {
      const res = await fetch(`${getApiBaseUrl()}/auth/refresh`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
      });
      if (!res.ok) {
        cachedAuthSession = null;
        return null;
      }
      const data = await res.json();
      cachedAuthSession = { token: data.access_token, user: data.user };
      return { access_token: data.access_token, user: data.user };
    } catch {
      return null;
    } finally {
      inFlightRefreshPromise = null;
    }
  })();

  return inFlightRefreshPromise;
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<UserSummary | null>(() => cachedAuthSession?.user ?? null);
  const [token, setToken] = useState<string | null>(() => cachedAuthSession?.token ?? null);
  const [isLoading, setIsLoading] = useState<boolean>(() => cachedAuthSession === null);
  const router = useRouter();

  // Restore session once on cold load via /auth/refresh cookie (deduplicated under StrictMode)
  useEffect(() => {
    if (cachedAuthSession) {
      setToken(cachedAuthSession.token);
      setUser(cachedAuthSession.user);
      setIsLoading(false);
      return;
    }

    let cancelled = false;
    async function restoreSession() {
      const result = await performDeduplicatedRefresh();
      if (cancelled) return;
      if (result) {
        setToken(result.access_token);
        setUser(result.user);
      } else {
        setUser(null);
        setToken(null);
      }
      setIsLoading(false);
    }

    restoreSession();
    return () => {
      cancelled = true;
    };
  }, []);

  const login = async (email: string, password: string) => {
    setIsLoading(true);
    try {
      const res = await fetch(`${getApiBaseUrl()}/auth/login`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, password }),
      });

      const data = await res.json().catch(() => null);
      if (!res.ok || !data) {
        const errorMsg =
          data?.error?.message ||
          data?.detail ||
          (res.status >= 500
            ? "Server is restarting or temporarily unavailable. Please try again in a moment."
            : "Failed to sign in. Please verify your credentials.");
        throw new Error(errorMsg);
      }

      cachedAuthSession = { token: data.access_token, user: data.user };
      setToken(data.access_token);
      setUser(data.user);
      router.push("/dashboard");
    } finally {
      setIsLoading(false);
    }
  };

  const logout = async () => {
    setIsLoading(true);
    cachedAuthSession = null;
    inFlightRefreshPromise = null;
    try {
      await fetch(`${getApiBaseUrl()}/auth/logout`, {
        method: "POST",
        credentials: "include",
      });
    } catch {
      // Ignore network errors on logout
    } finally {
      setUser(null);
      setToken(null);
      setIsLoading(false);
      router.push("/login");
    }
  };

  const refresh = async () => {
    const result = await performDeduplicatedRefresh();
    if (result) {
      setToken(result.access_token);
      setUser(result.user);
    } else {
      cachedAuthSession = null;
      setUser(null);
      setToken(null);
    }
  };

  const isOwner = Boolean(
    user && (user.permissions.includes("*") || user.roles.some((r) => r.role === "owner"))
  );

  const hasRole = useCallback(
    (roleName: string, branchId?: string | null): boolean => {
      if (!user) return false;
      return user.roles.some((r) => {
        if (r.role.toLowerCase() !== roleName.toLowerCase()) return false;
        if (!branchId || !r.branch_id) return true;
        return r.branch_id === branchId;
      });
    },
    [user]
  );

  const hasPermission = useCallback(
    (permissionCode: string, branchId?: string | null): boolean => {
      if (!user) return false;
      // Owner wildcard access
      if (user.permissions.includes("*")) return true;
      if (user.roles.some((r) => r.role === "owner" && (!r.branch_id || r.branch_id === branchId))) {
        return true;
      }

      if (branchId) {
        return user.roles.some((r) => {
          if (r.branch_id && r.branch_id !== branchId) return false;
          return r.permissions?.includes(permissionCode) || false;
        });
      }

      return user.permissions.includes(permissionCode);
    },
    [user]
  );

  return (
    <AuthContext.Provider
      value={{
        user,
        token,
        isLoading,
        isOwner,
        hasPermission,
        hasRole,
        login,
        logout,
        refresh,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (context === undefined) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return context;
}
