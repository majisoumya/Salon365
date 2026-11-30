"use client";

import React from "react";
import { ModulePlaceholder } from "@/components/layout/module-placeholder";
import { Package } from "lucide-react";

export default function InventoryPlaceholderPage() {
  return (
    <ModulePlaceholder
      title="Inventory & Stock Management"
      moduleName="Inventory"
      step="Step 15"
      icon={<Package className="w-5 h-5" />}
      description="Professional backbar consumption tracking, retail product sales, stock transfer between branches, and low-inventory alerts."
      features={[
        "Dual-purpose catalogue: Backbar consumable products and retail sales items",
        "Automatic stock decrement linked to completed appointment services",
        "Stock movements log (Received, Consumed, Damaged, Transferred)",
        "Minimum threshold alerts with WhatsApp notifications to branch manager",
        "Vendor records, purchase prices, and stock valuation reports",
      ]}
      databaseTables={[
        "inventory_products",
        "inventory_transactions",
        "product_consumption",
      ]}
    />
  );
}
