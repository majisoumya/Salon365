"use client";

import React from "react";
import { cn } from "@/lib/utils";
import { TrendingUp, TrendingDown } from "lucide-react";

export interface StatCardProps {
  title: string;
  value: string | number;
  change?: string | number;
  trend?: "up" | "down" | "neutral";
  period?: string;
  icon?: React.ReactNode;
  className?: string;
}

export function StatCard({
  title,
  value,
  change,
  trend = "neutral",
  period = "vs last month",
  icon,
  className,
}: StatCardProps) {
  return (
    <div
      className={cn(
        "p-5 rounded-2xl border border-border bg-card text-card-foreground shadow-subtle space-y-3 transition-all hover:shadow-card",
        className
      )}
    >
      <div className="flex items-center justify-between gap-3">
        <span className="text-xs font-semibold text-muted-foreground uppercase tracking-wider">
          {title}
        </span>
        {icon && (
          <div className="p-2.5 rounded-xl bg-primary/10 text-primary shrink-0">
            {icon}
          </div>
        )}
      </div>

      <div className="space-y-1">
        <p className="text-2xl font-black tracking-tight text-foreground">{value}</p>

        {change !== undefined && (
          <div className="flex items-center gap-1.5 text-xs">
            <span
              className={cn(
                "inline-flex items-center font-bold px-1.5 py-0.5 rounded-md text-[11px]",
                trend === "up" && "text-emerald-700 bg-emerald-50 dark:bg-emerald-950/60 dark:text-emerald-400",
                trend === "down" && "text-rose-700 bg-rose-50 dark:bg-rose-950/60 dark:text-rose-400",
                trend === "neutral" && "text-muted-foreground bg-muted"
              )}
            >
              {trend === "up" && <TrendingUp className="w-3 h-3 mr-1 shrink-0" />}
              {trend === "down" && <TrendingDown className="w-3 h-3 mr-1 shrink-0" />}
              {change}
            </span>
            <span className="text-muted-foreground text-[11px]">{period}</span>
          </div>
        )}
      </div>
    </div>
  );
}
