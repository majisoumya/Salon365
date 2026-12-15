"use client";

import React, { useState } from "react";
import { useAuth } from "@/lib/auth-context";
import { PageHeader } from "@/components/layout/page-header";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Card, CardHeader, CardTitle, CardDescription, CardContent, CardFooter } from "@/components/ui/card";
import { Dialog, ConfirmDialog } from "@/components/ui/dialog";
import { DataTable, Column } from "@/components/ui/data-table";
import { StatCard } from "@/components/ui/stat-card";
import { Skeleton, SkeletonCard, SkeletonTable } from "@/components/ui/skeleton";
import { EmptyState } from "@/components/ui/empty-state";
import { ErrorPanel } from "@/components/ui/error-panel";
import { useToast } from "@/components/ui/toast";
import {
  Palette,
  Sparkles,
  Search,
  Mail,
  DollarSign,
  Scissors,
  Users,
  Calendar,
  CheckCircle2,
  Trash2,
  Bell,
  Heart,
  TrendingUp,
} from "lucide-react";

interface SampleUser {
  id: string;
  name: string;
  role: string;
  email: string;
  status: "Active" | "Pending" | "Inactive";
}

const SAMPLE_USERS: SampleUser[] = [
  { id: "1", name: "Ananya Sharma", role: "Master Stylist", email: "ananya@salon.com", status: "Active" },
  { id: "2", name: "Rahul Sen", role: "Color Specialist", email: "rahul@salon.com", status: "Active" },
  { id: "3", name: "Priya Mukherjee", role: "Front Desk Receptionist", email: "priya@salon.com", status: "Active" },
  { id: "4", name: "Vikram Roy", role: "Senior Stylist", email: "vikram@salon.com", status: "Pending" },
  { id: "5", name: "Sneha Das", role: "Junior Barber", email: "sneha@salon.com", status: "Inactive" },
];

export default function DesignSystemPage() {
  const { showToast } = useToast();
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [isConfirmOpen, setIsConfirmOpen] = useState(false);
  const [isButtonLoading, setIsButtonLoading] = useState(false);

  const columns: Column<SampleUser>[] = [
    {
      header: "Staff Member",
      cell: (row) => (
        <div>
          <p className="font-bold text-foreground">{row.name}</p>
          <p className="text-[11px] text-muted-foreground">{row.email}</p>
        </div>
      ),
    },
    {
      header: "Role",
      accessorKey: "role",
    },
    {
      header: "Status",
      cell: (row) => (
        <Badge
          hasDot
          variant={row.status === "Active" ? "success" : row.status === "Pending" ? "warning" : "muted"}
        >
          {row.status}
        </Badge>
      ),
    },
    {
      header: "Actions",
      cell: (row) => (
        <Button
          variant="ghost"
          size="xs"
          onClick={() => showToast(`Selected user: ${row.name}`, "info")}
        >
          View
        </Button>
      ),
    },
  ];

  const { hasPermission } = useAuth();

  if (!hasPermission("roles.manage")) {
    return (
      <div className="p-8 text-center text-sm text-muted-foreground">
        Access restricted: requires roles.manage permission.
      </div>
    );
  }

  return (
    <div className="space-y-8">
      {/* Page Header */}
      <PageHeader
        title="Design System & UI Components"
        description="Comprehensive living showcase of Salon360 design tokens, buttons, dialogs, cards, forms, tables, and feedback states."
        badge={
          <Badge variant="primary" hasDot>
            Living Styleguide
          </Badge>
        }
        actions={
          <Button
            size="sm"
            leftIcon={<Sparkles className="w-3.5 h-3.5" />}
            onClick={() => showToast("Design system tokens verified and active!", "success", "System Ready")}
          >
            Test System Toast
          </Button>
        }
      />

      {/* 1. Stat Cards Showcase */}
      <section className="space-y-3">
        <h3 className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
          1. Metric & KPI Stat Cards
        </h3>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <StatCard
            title="Monthly Revenue"
            value="₹4,82,500"
            change="+14.2%"
            trend="up"
            icon={<DollarSign className="w-4 h-4" />}
          />
          <StatCard
            title="Total Bookings"
            value="1,248"
            change="+8.6%"
            trend="up"
            icon={<Calendar className="w-4 h-4" />}
          />
          <StatCard
            title="Client Retention"
            value="78.4%"
            change="-1.5%"
            trend="down"
            icon={<Heart className="w-4 h-4" />}
          />
          <StatCard
            title="Active Stylists"
            value="16"
            change="Stable"
            trend="neutral"
            icon={<Scissors className="w-4 h-4" />}
          />
        </div>
      </section>

      {/* 2. Buttons & States */}
      <section className="space-y-3">
        <h3 className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
          2. Buttons & Variants
        </h3>
        <Card>
          <div className="space-y-4">
            <div>
              <p className="text-xs text-muted-foreground mb-2">Variant Styles</p>
              <div className="flex flex-wrap items-center gap-2.5">
                <Button variant="primary">Primary</Button>
                <Button variant="secondary">Secondary</Button>
                <Button variant="outline">Outline</Button>
                <Button variant="ghost">Ghost</Button>
                <Button variant="destructive">Destructive</Button>
                <Button variant="link">Text Link</Button>
              </div>
            </div>

            <div>
              <p className="text-xs text-muted-foreground mb-2">Sizes & Icons</p>
              <div className="flex flex-wrap items-center gap-2.5">
                <Button size="xs">Extra Small</Button>
                <Button size="sm">Small</Button>
                <Button size="md">Medium</Button>
                <Button size="lg">Large</Button>
                <Button
                  size="sm"
                  leftIcon={<Scissors className="w-3.5 h-3.5" />}
                  rightIcon={<Sparkles className="w-3.5 h-3.5" />}
                >
                  With Icons
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  isLoading={isButtonLoading}
                  onClick={() => {
                    setIsButtonLoading(true);
                    setTimeout(() => setIsButtonLoading(false), 1500);
                  }}
                >
                  Click For Loading
                </Button>
              </div>
            </div>
          </div>
        </Card>
      </section>

      {/* 3. Form Inputs */}
      <section className="space-y-3">
        <h3 className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
          3. Form Controls & Inputs
        </h3>
        <Card>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <Input
              label="Standard Text Input"
              placeholder="e.g. Hair Spa with Keratin"
              helperText="Helper message explaining the field."
            />
            <Input
              label="With Left Icon Adornment"
              placeholder="Search services..."
              leftIcon={<Search className="w-4 h-4" />}
            />
            <Input
              label="Validation Error State"
              defaultValue="invalid-email"
              error="Please enter a valid salon email address."
            />
          </div>
        </Card>
      </section>

      {/* 4. Badges & Indicators */}
      <section className="space-y-3">
        <h3 className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
          4. Badges & Dot Status Indicators
        </h3>
        <Card>
          <div className="flex flex-wrap items-center gap-2.5">
            <Badge variant="default">Default</Badge>
            <Badge variant="primary">Primary Brand</Badge>
            <Badge variant="success" hasDot>
              Confirmed Booking
            </Badge>
            <Badge variant="warning" hasDot>
              In Progress
            </Badge>
            <Badge variant="destructive" hasDot>
              Cancelled
            </Badge>
            <Badge variant="outline">Outline</Badge>
            <Badge variant="muted">Inactive</Badge>
          </div>
        </Card>
      </section>

      {/* 5. Data Table Showcase */}
      <section className="space-y-3">
        <h3 className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
          5. Reusable Data Table (Search & Pagination)
        </h3>
        <DataTable
          columns={columns}
          data={SAMPLE_USERS}
          searchKey="name"
          searchPlaceholder="Search staff by name..."
          pageSize={3}
        />
      </section>

      {/* 6. Dialogs & Modals */}
      <section className="space-y-3">
        <h3 className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
          6. Accessible Dialogs & Confirmation Modals
        </h3>
        <Card>
          <div className="flex flex-wrap items-center gap-3">
            <Button variant="outline" size="sm" onClick={() => setIsModalOpen(true)}>
              Open Standard Modal
            </Button>
            <Button variant="destructive" size="sm" onClick={() => setIsConfirmOpen(true)}>
              Open Destructive Confirm
            </Button>
          </div>
        </Card>

        {/* Standard Modal */}
        <Dialog
          isOpen={isModalOpen}
          onClose={() => setIsModalOpen(false)}
          title="Salon Service Package Details"
          description="Review or modify customized service bundle properties."
        >
          <div className="space-y-3 text-xs">
            <p className="text-muted-foreground">
              This modal is accessible with escape key handling, backdrop click closure, and responsive mobile adaptation.
            </p>
            <Input label="Package Name" defaultValue="Bridal Glow Makeover" />
            <div className="flex items-center justify-end gap-2 pt-3 border-t border-border">
              <Button variant="outline" size="sm" onClick={() => setIsModalOpen(false)}>
                Cancel
              </Button>
              <Button
                size="sm"
                onClick={() => {
                  setIsModalOpen(false);
                  showToast("Package saved successfully!", "success");
                }}
              >
                Save Package
              </Button>
            </div>
          </div>
        </Dialog>

        {/* Confirm Modal */}
        <ConfirmDialog
          isOpen={isConfirmOpen}
          onClose={() => setIsConfirmOpen(false)}
          onConfirm={() => {
            setIsConfirmOpen(false);
            showToast("Branch appointment safely cancelled.", "error", "Cancelled");
          }}
          title="Cancel Confirmed Appointment?"
          description="Are you sure you want to cancel this booking? A cancellation notification will be sent to the customer."
          confirmText="Yes, Cancel Booking"
          variant="destructive"
        />
      </section>

      {/* 7. Feedback Toasts */}
      <section className="space-y-3">
        <h3 className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
          7. Notifications & Toast System
        </h3>
        <Card>
          <div className="flex flex-wrap items-center gap-2.5">
            <Button
              size="sm"
              variant="outline"
              onClick={() => showToast("Payment of ₹1,500 successfully recorded via UPI.", "success", "Payment Received")}
            >
              Success Toast
            </Button>
            <Button
              size="sm"
              variant="outline"
              onClick={() => showToast("Appointment slot already taken by another client.", "error", "Slot Unavailable")}
            >
              Error Toast
            </Button>
            <Button
              size="sm"
              variant="outline"
              onClick={() => showToast("Weekly schedule hours will take effect next Monday.", "warning", "Schedule Warning")}
            >
              Warning Toast
            </Button>
            <Button
              size="sm"
              variant="outline"
              onClick={() => showToast("New staff profile created. Invitation sent via SMS.", "info", "Information")}
            >
              Info Toast
            </Button>
          </div>
        </Card>
      </section>

      {/* 8. Skeletons, Error Panels & Empty States */}
      <section className="space-y-3">
        <h3 className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
          8. Loading Skeletons, Error Panels & Empty States
        </h3>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <ErrorPanel
            title="Failed to sync calendar schedule"
            message="The cloud synchronization service timed out. Please check your network connection and retry."
            onRetry={() => showToast("Retrying calendar synchronization...", "info")}
          />
          <EmptyState
            title="No appointments scheduled today"
            description="All stylists are currently available. New bookings will automatically appear here."
            actionLabel="Schedule New Appointment"
            onAction={() => showToast("Opened booking drawer", "info")}
          />
        </div>
      </section>
    </div>
  );
}
