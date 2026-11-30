"use client";

import React from "react";
import { ModulePlaceholder } from "@/components/layout/module-placeholder";
import { CreditCard } from "lucide-react";

export default function PaymentsPlaceholderPage() {
  return (
    <ModulePlaceholder
      title="Counter Register & Billing"
      moduleName="Payments & POS"
      step="Step 14"
      icon={<CreditCard className="w-5 h-5" />}
      description="Front-desk checkout register, split payment recording (Cash, UPI, Card, Wallet), Razorpay integration, and customer receipts."
      features={[
        "Counter POS checkout interface with multi-tender splits (UPI + Cash + Wallet)",
        "Prepaid wallet redemption with oldest-lot-first debiting",
        "GST-compliant digital invoice generation and SMS/WhatsApp delivery",
        "Partial and full refund authorization with manager limits and audit logs",
        "Daily counter cash register opening and closing reconciliation",
      ]}
      databaseTables={[
        "payments",
        "payment_transactions",
        "refunds",
        "webhook_events",
        "wallet_transactions",
      ]}
    />
  );
}
