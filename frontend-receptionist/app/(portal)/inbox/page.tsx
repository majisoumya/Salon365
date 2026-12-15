"use client";

import React from "react";
import { ReceptionistModuleShell } from "@/components/receptionist-module-shell";

export default function ReceptionistInboxPage() {
  return (
    <ReceptionistModuleShell
      title="WhatsApp Inbox"
      description="View and reply to escalated customer WhatsApp enquiries."
      requiredPermission="conversations.read"
    />
  );
}
