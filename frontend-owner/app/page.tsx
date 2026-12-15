"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { AuthProvider, useAuth } from "@/lib/auth-context";
import { Loader2 } from "lucide-react";

function AdminEntryRedirect() {
  const { user, isLoading } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (!isLoading) {
      router.replace(user ? "/dashboard" : "/login");
    }
  }, [user, isLoading, router]);

  return (
    <div className="min-h-screen flex items-center justify-center bg-background">
      <div className="text-center space-y-3">
        <Loader2 className="w-7 h-7 animate-spin text-primary mx-auto" />
        <p className="text-xs text-muted-foreground font-medium">
          Opening Salon360 Staff &amp; Admin Portal...
        </p>
      </div>
    </div>
  );
}

export default function AdminPortalHomePage() {
  return (
    <AuthProvider>
      <AdminEntryRedirect />
    </AuthProvider>
  );
}
