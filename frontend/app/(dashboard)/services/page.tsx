"use client";

import React from "react";
import { ModulePlaceholder } from "@/components/layout/module-placeholder";
import { Scissors } from "lucide-react";

export default function ServicesPlaceholderPage() {
  return (
    <ModulePlaceholder
      title="Service Catalogue & Branch Pricing"
      moduleName="Services"
      step="Step 9"
      icon={<Scissors className="w-5 h-5" />}
      description="Organization-wide service definitions, categories, branch pricing overrides, duration buffers, and advance deposit rules."
      features={[
        "Multi-tier category management (Hair, Skin, Spa, Nail, Bridal)",
        "Service definitions with durations, patch-test rules, and repeat intervals",
        "Branch-specific pricing overrides and custom durations",
        "Advance deposit configuration (fixed or percentage)",
        "Staff-level custom price overrides",
      ]}
      databaseTables={[
        "service_categories",
        "services",
        "branch_services",
        "service_prices",
      ]}
    />
  );
}
