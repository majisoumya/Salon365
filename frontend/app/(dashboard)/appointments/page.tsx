"use client";

import React from "react";
import { ModulePlaceholder } from "@/components/layout/module-placeholder";
import { Calendar } from "lucide-react";

export default function AppointmentsPlaceholderPage() {
  return (
    <ModulePlaceholder
      title="Appointments & Multi-Stylist Calendar"
      moduleName="Appointments"
      step="Step 13"
      icon={<Calendar className="w-5 h-5" />}
      description="Visual multi-stylist calendar, slot availability engine, appointment lifecycle status transitions, and drag-and-drop rescheduling."
      features={[
        "Resource timeline grid with stylist columns on desktop and agenda on mobile",
        "Slot availability calculation with buffer times and branch operating windows",
        "Status workflow: Booked -> Confirmed -> Checked-In -> In-Service -> Completed -> Paid",
        "Conflict prevention with PostgreSQL transactional isolation and locking",
        "Quick client lookup and walk-in counter booking wizard",
      ]}
      databaseTables={[
        "appointments",
        "appointment_services",
        "appointment_status_history",
        "branch_hours",
      ]}
    />
  );
}
