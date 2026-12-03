"use client";

import React, { createContext, useContext, useEffect, useState, useCallback } from "react";
import { useAuth } from "./auth-context";

export interface BranchHoursItem {
  weekday: number;
  open_time: string;
  close_time: string;
  is_closed: boolean;
}

export interface BranchClosureItem {
  id: string;
  branch_id: string;
  start_date: string;
  end_date: string;
  reason: string;
  override_open_time?: string | null;
  override_close_time?: string | null;
}

export interface Branch {
  id: string;
  organization_id: string;
  name: string;
  code: string;
  address: string;
  city: string;
  phone: string;
  whatsapp_phone_number_id?: string | null;
  timezone: string;
  is_active: boolean;
  public_slug: string;
  hours: BranchHoursItem[];
  closures: BranchClosureItem[];
}

interface BranchContextType {
  branches: Branch[];
  activeBranch: Branch | null;
  isLoadingBranches: boolean;
  setActiveBranchId: (branchId: string) => void;
  refreshBranches: () => Promise<void>;
  fetchWithBranch: (url: string, init?: RequestInit) => Promise<Response>;
}

const BranchContext = createContext<BranchContextType | undefined>(undefined);

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || "/api/v1";

export function BranchProvider({ children }: { children: React.ReactNode }) {
  const { user, token } = useAuth();
  const [branches, setBranches] = useState<Branch[]>([]);
  const [activeBranchId, setActiveBranchIdState] = useState<string | null>(null);
  const [isLoadingBranches, setIsLoadingBranches] = useState<boolean>(true);

  const refreshBranches = useCallback(async () => {
    if (!token) return;
    setIsLoadingBranches(true);
    try {
      const res = await fetch(`${API_BASE_URL}/branches`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        const data: Branch[] = await res.json();
        setBranches(data);

        // Restore saved branch or pick first available branch
        const savedBranchId = typeof window !== "undefined" ? localStorage.getItem("salon360_active_branch_id") : null;
        if (savedBranchId && data.some((b) => b.id === savedBranchId)) {
          setActiveBranchIdState(savedBranchId);
        } else if (data.length > 0) {
          setActiveBranchIdState(data[0].id);
          if (typeof window !== "undefined") {
            localStorage.setItem("salon360_active_branch_id", data[0].id);
          }
        }
      }
    } catch {
      // Ignore network errors
    } finally {
      setIsLoadingBranches(false);
    }
  }, [token]);

  useEffect(() => {
    if (user && token) {
      refreshBranches();
    } else {
      setBranches([]);
      setActiveBranchIdState(null);
    }
  }, [user, token, refreshBranches]);

  const setActiveBranchId = (branchId: string) => {
    setActiveBranchIdState(branchId);
    if (typeof window !== "undefined") {
      localStorage.setItem("salon360_active_branch_id", branchId);
    }
  };

  const activeBranch = branches.find((b) => b.id === activeBranchId) || branches[0] || null;

  const fetchWithBranch = useCallback(
    async (url: string, init: RequestInit = {}): Promise<Response> => {
      const headers = new Headers(init.headers || {});
      if (token) {
        headers.set("Authorization", `Bearer ${token}`);
      }
      if (activeBranchId) {
        headers.set("X-Branch-ID", activeBranchId);
      }
      return fetch(url, { ...init, headers });
    },
    [token, activeBranchId]
  );

  return (
    <BranchContext.Provider
      value={{
        branches,
        activeBranch,
        isLoadingBranches,
        setActiveBranchId,
        refreshBranches,
        fetchWithBranch,
      }}
    >
      {children}
    </BranchContext.Provider>
  );
}

export function useBranch() {
  const context = useContext(BranchContext);
  if (!context) {
    throw new Error("useBranch must be used within a BranchProvider");
  }
  return context;
}
