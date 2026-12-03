"use client";

import React from "react";
import { useAuth } from "@/lib/auth-context";

interface PermissionGateProps {
  permission: string;
  branchId?: string | null;
  fallback?: React.ReactNode;
  children: React.ReactNode;
}

export function PermissionGate({
  permission,
  branchId,
  fallback = null,
  children,
}: PermissionGateProps) {
  const { hasPermission, isLoading } = useAuth();

  if (isLoading) {
    return null;
  }

  if (!hasPermission(permission, branchId)) {
    return <>{fallback}</>;
  }

  return <>{children}</>;
}
