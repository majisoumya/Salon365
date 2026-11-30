"use client";

import React from "react";
import { ModulePlaceholder } from "@/components/layout/module-placeholder";
import { Sparkles } from "lucide-react";

export default function AssistantPlaceholderPage() {
  return (
    <ModulePlaceholder
      title="AI Owner Assistant"
      moduleName="AI Assistant"
      step="Step 17"
      icon={<Sparkles className="w-5 h-5" />}
      description="Natural language business intelligence assistant for salon owners, automated daily performance briefs, and audited actions."
      features={[
        "Interactive conversational queries (e.g. 'How did Kolkata branch perform yesterday?')",
        "Two-phase confirmation for destructive mutations (broadcast campaigns, discounts)",
        "Daily automated executive morning briefing sent via WhatsApp to the owner",
        "Staff utilisation insights and re-booking opportunity detection",
        "Full AI action logging and rate-limiting",
      ]}
      databaseTables={[
        "ai_action_logs",
        "ai_pending_actions",
        "audit_logs",
      ]}
    />
  );
}
