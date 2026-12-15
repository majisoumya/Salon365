"use client";

import React, { useEffect, useState } from "react";
import {
  PortalBadge,
  PortalCard,
  PortalPageHeader,
  PortalSkeletonCard,
  usePortalAuth,
} from "@salon360/portal-shared";
import { MapPin, ShieldCheck, User } from "lucide-react";
import { StaffProfileMe } from "@/lib/stylist-types";

export default function StylistProfilePage() {
  const { user, activeBranch, apiFetch } = usePortalAuth();
  const [staffProfile, setStaffProfile] = useState<StaffProfileMe | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const res = await apiFetch("/staff/me");
        if (active && res.ok) {
          setStaffProfile(await res.json());
        }
      } finally {
        if (active) setIsLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [apiFetch]);

  if (!user) return null;

  return (
    <div className="space-y-6">
      <PortalPageHeader
        title="My Profile"
        description="Your authenticated stylist identity, branch assignment, and effective permissions."
        badge={<PortalBadge variant="primary">Stylist</PortalBadge>}
      />

      {isLoading ? (
        <PortalSkeletonCard />
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <PortalCard className="p-5 space-y-4">
            <h2 className="text-sm font-bold text-foreground flex items-center gap-2">
              <User className="w-4 h-4 text-primary" />
              Account & Staff Details
            </h2>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
              <div>
                <p className="text-muted-foreground">Full Name</p>
                <p className="font-semibold text-foreground">{staffProfile?.display_name || user.full_name}</p>
              </div>
              <div>
                <p className="text-muted-foreground">Login Email</p>
                <p className="font-semibold text-foreground">{user.email}</p>
              </div>
              <div>
                <p className="text-muted-foreground">Designation</p>
                <p className="font-semibold text-foreground">{staffProfile?.designation || "Stylist"}</p>
              </div>
              <div>
                <p className="text-muted-foreground">Assigned Branch</p>
                <p className="font-semibold text-foreground flex items-center gap-1">
                  <MapPin className="w-3.5 h-3.5 text-primary" />
                  {activeBranch?.name || "Unassigned"}
                </p>
              </div>
            </div>
          </PortalCard>

          <PortalCard className="p-5 space-y-4">
            <h2 className="text-sm font-bold text-foreground flex items-center gap-2">
              <ShieldCheck className="w-4 h-4 text-primary" />
              Effective Permissions ({user.permissions.length})
            </h2>
            <div className="flex flex-wrap gap-2">
              {user.permissions.map((p) => (
                <PortalBadge key={p} variant="neutral">
                  {p}
                </PortalBadge>
              ))}
            </div>
            <p className="text-[11px] text-muted-foreground">
              Permissions are enforced on the backend and managed centrally by the Salon Owner.
            </p>
          </PortalCard>
        </div>
      )}
    </div>
  );
}
