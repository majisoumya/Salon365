"use client";

import React from "react";
import { ModulePlaceholder } from "@/components/layout/module-placeholder";
import { BarChart3 } from "lucide-react";

export default function ReportsPlaceholderPage() {
  return (
    <ModulePlaceholder
      title="Reports & Financial Analytics"
      moduleName="Reports"
      step="Step 18"
      icon={<BarChart3 className="w-5 h-5" />}
      description="Branch revenue metrics, collections by payment mode, staff utilisation rates, commission accruals, and audited export logs."
      features={[
        "Branch comparison metrics (Revenue, Average Ticket Size, Footfall)",
        "Tender collection breakdowns (Cash, UPI, Card, Wallet, Razorpay)",
        "Staff utilisation and productivity ranking",
        "Staff commission payroll approval and payment reconciliation",
        "Audited CSV/PDF exports with permission tracking",
      ]}
      databaseTables={[
        "payments",
        "appointments",
        "staff_commissions",
        "audit_logs",
      ]}
    />
  );
}
