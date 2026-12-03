"use client";

import React from "react";
import Link from "next/link";
import { PageHeader } from "./page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader, CardTitle, CardDescription, CardContent } from "@/components/ui/card";
import { ArrowLeft, Database, CheckCircle2, Clock, Info, ShieldCheck } from "lucide-react";

export interface ModulePlaceholderProps {
  title: string;
  moduleName: string;
  step: string;
  icon: React.ReactNode;
  description: string;
  features: string[];
  databaseTables: string[];
}

export function ModulePlaceholder({
  title,
  moduleName,
  step,
  icon,
  description,
  features,
  databaseTables,
}: ModulePlaceholderProps) {
  return (
    <div className="space-y-6 max-w-4xl">
      <PageHeader
        title={title}
        description={description}
        badge={
          <Badge variant="warning" hasDot>
            Scheduled for {step}
          </Badge>
        }
        actions={
          <Link href="/dashboard">
            <Button variant="outline" size="sm" leftIcon={<ArrowLeft className="w-3.5 h-3.5" />}>
              Back to Overview
            </Button>
          </Link>
        }
      />

      {/* Production Integrity Notice */}
      <div className="p-4 rounded-2xl bg-amber-500/10 border border-amber-500/20 text-xs text-amber-800 dark:text-amber-300 flex items-start gap-3">
        <Info className="w-4 h-4 shrink-0 mt-0.5 text-amber-600 dark:text-amber-400" />
        <div className="space-y-1">
          <p className="font-bold">Authentic Data Policy — Zero Mock Records</p>
          <p className="text-amber-700 dark:text-amber-300/90 leading-relaxed">
            Per project standards, fake metrics or simulated customer transactions are never displayed as real data.
            When <strong>{step}</strong> is initiated, this screen will connect directly to your live Supabase PostgreSQL schema.
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        {/* Planned Features Card */}
        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <div className="p-2 rounded-xl bg-primary/10 text-primary shrink-0">
                {icon}
              </div>
              <div>
                <CardTitle>{moduleName} Roadmap</CardTitle>
                <CardDescription>Scheduled deliverables in {step}</CardDescription>
              </div>
            </div>
          </CardHeader>
          <CardContent>
            <ul className="space-y-2.5 text-xs text-muted-foreground">
              {features.map((feat, i) => (
                <li key={i} className="flex items-start gap-2">
                  <CheckCircle2 className="w-3.5 h-3.5 text-primary shrink-0 mt-0.5" />
                  <span>{feat}</span>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>

        {/* Database Schema Alignment Card */}
        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <div className="p-2 rounded-xl bg-muted text-foreground shrink-0">
                <Database className="w-4 h-4" />
              </div>
              <div>
                <CardTitle>Database Architecture</CardTitle>
                <CardDescription>Supabase PostgreSQL integration</CardDescription>
              </div>
            </div>
          </CardHeader>
          <CardContent>
            <div className="space-y-3 text-xs text-muted-foreground">
              <p>This module maps to the following approved database entities:</p>
              <div className="flex flex-wrap gap-1.5">
                {databaseTables.map((tbl) => (
                  <span
                    key={tbl}
                    className="px-2.5 py-1 rounded-lg font-mono text-[11px] bg-muted text-foreground border border-border"
                  >
                    {tbl}
                  </span>
                ))}
              </div>
              <div className="pt-2 flex items-center gap-2 text-[11px] text-muted-foreground">
                <ShieldCheck className="w-3.5 h-3.5 text-emerald-600" />
                <span>Multi-tenant & branch isolation enforced server-side</span>
              </div>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
