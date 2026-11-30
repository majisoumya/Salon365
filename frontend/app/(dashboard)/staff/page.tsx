"use client";

import React from "react";
import { ModulePlaceholder } from "@/components/layout/module-placeholder";
import { UserCheck } from "lucide-react";

export default function StaffPlaceholderPage() {
  return (
    <ModulePlaceholder
      title="Staff Profiles & Shift Schedules"
      moduleName="Staff"
      step="Step 11"
      icon={<UserCheck className="w-5 h-5" />}
      description="Branch staff roster, service qualifications, recurring weekly working patterns, leave approvals, and commission rules."
      features={[
        "Staff profile creation with bookable flags and optional login linking",
        "Recurring weekly schedule editor with multiple shifts and break intervals",
        "Staff leave request workflow with appointment conflict detection",
        "Staff service assignments with duration modifiers",
        "Tiered and fixed commission rules with transparent earnings ledger",
      ]}
      databaseTables={[
        "staff",
        "staff_schedules",
        "staff_leave",
        "staff_services",
        "commission_rules",
        "staff_commissions",
      ]}
    />
  );
}
