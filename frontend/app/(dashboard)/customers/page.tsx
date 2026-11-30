"use client";

import React from "react";
import { ModulePlaceholder } from "@/components/layout/module-placeholder";
import { Users } from "lucide-react";

export default function CustomersPlaceholderPage() {
  return (
    <ModulePlaceholder
      title="Client Management & History"
      moduleName="Clients"
      step="Step 10"
      icon={<Users className="w-5 h-5" />}
      description="Organization-level customer directory, phone lookup, allergies, patch test logs, visit timeline, and prepaid wallets."
      features={[
        "Global customer profile with E.164 phone uniqueness",
        "Prepaid wallet with credit lots, expiry dates, and manual adjustments",
        "Private stylist notes, patch test validation, and preferences",
        "Visit history timeline with past invoices and services taken",
        "Automated WhatsApp loyalty & balance notifications",
      ]}
      databaseTables={[
        "customers",
        "customer_preferences",
        "customer_notes",
        "wallets",
        "wallet_transactions",
      ]}
    />
  );
}
