"use client";

import React from "react";
import { ModulePlaceholder } from "@/components/layout/module-placeholder";
import { Megaphone } from "lucide-react";

export default function MarketingPlaceholderPage() {
  return (
    <ModulePlaceholder
      title="Marketing & WhatsApp Automation"
      moduleName="Marketing"
      step="Step 16"
      icon={<Megaphone className="w-5 h-5" />}
      description="Meta WhatsApp Cloud API integration, automated appointment reminders, customer segmentation, and repeat booking promotions."
      features={[
        "Official WhatsApp Business Cloud API integration with Meta approved templates",
        "Automated 24h & 2h appointment reminders with one-click confirmation",
        "Repeat service reminders based on service repeat intervals",
        "Dynamic customer segments (VIP, At-Risk, Inactive 60+ Days)",
        "Promo discount codes and automated birthday/anniversary greeting offers",
      ]}
      databaseTables={[
        "campaigns",
        "campaign_recipients",
        "segments",
        "notifications",
        "message_templates",
        "whatsapp_conversations",
      ]}
    />
  );
}
