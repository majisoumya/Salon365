"use client";

import { AuthProvider, useAuth } from "@/lib/auth-context";
import { BranchProvider } from "@/lib/branch-context";
import { ToastProvider } from "@/components/ui/toast";
import { DashboardShell } from "@/components/layout/dashboard-shell";
import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { Loader2 } from "lucide-react";
import { installAdminFetchCache } from "@/lib/admin-cache";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || "/api/v1";

function ProtectedDashboardGuard({ children }: { children: React.ReactNode }) {
  const { user, isLoading } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (!isLoading && !user) {
      router.push("/login");
    }
  }, [user, isLoading, router]);

  if (isLoading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-background">
        <div className="text-center space-y-3">
          <Loader2 className="w-8 h-8 animate-spin text-primary mx-auto" />
          <p className="text-xs text-muted-foreground font-medium">Verifying credentials & permissions...</p>
        </div>
      </div>
    );
  }

  if (!user) {
    return null;
  }

  return <DashboardShell>{children}</DashboardShell>;
}

export default function DashboardLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  useEffect(() => {
    return installAdminFetchCache(API_BASE_URL);
  }, []);

  return (
    <AuthProvider>
      <BranchProvider>
        <ToastProvider>
          <ProtectedDashboardGuard>{children}</ProtectedDashboardGuard>
        </ToastProvider>
      </BranchProvider>
    </AuthProvider>
  );
}
