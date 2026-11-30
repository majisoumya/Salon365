"use client";

import { AuthProvider, useAuth } from "@/lib/auth-context";
import { BranchProvider } from "@/lib/branch-context";
import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { Loader2 } from "lucide-react";
import { DashboardSidebar } from "@/components/dashboard-navigation";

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

  return (
    <div className="min-h-screen flex bg-background">
      {/* Sidebar with permission-aware items and branch switcher */}
      <DashboardSidebar />

      {/* Main Content Area */}
      <main className="flex-1 p-6 md:p-8 max-w-7xl w-full overflow-y-auto">
        {children}
      </main>
    </div>
  );
}

export default function DashboardLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <AuthProvider>
      <BranchProvider>
        <ProtectedDashboardGuard>{children}</ProtectedDashboardGuard>
      </BranchProvider>
    </AuthProvider>
  );
}
