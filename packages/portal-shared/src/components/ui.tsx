import React from "react";
import { TrendingDown, TrendingUp } from "lucide-react";

export function cn(...inputs: Array<string | false | null | undefined>): string {
  return inputs.filter(Boolean).join(" ");
}

export function PortalPageHeader({
  title,
  description,
  badge,
  actions,
  className,
}: {
  title: string;
  description?: string;
  badge?: React.ReactNode;
  actions?: React.ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "flex flex-col md:flex-row md:items-center justify-between gap-4 pb-4 border-b border-border/80",
        className
      )}
    >
      <div className="space-y-1">
        <div className="flex flex-wrap items-center gap-2.5">
          <h1 className="text-xl md:text-2xl font-black tracking-tight text-foreground">
            {title}
          </h1>
          {badge}
        </div>
        {description && (
          <p className="text-xs md:text-sm text-muted-foreground">{description}</p>
        )}
      </div>

      {actions && <div className="flex items-center gap-2.5 flex-wrap shrink-0">{actions}</div>}
    </div>
  );
}

export function PortalStatCard({
  title,
  value,
  change,
  trend = "neutral",
  period,
  icon,
  className,
}: {
  title: string;
  value: string | number;
  change?: string | number;
  trend?: "up" | "down" | "neutral";
  period?: string;
  icon?: React.ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "p-5 rounded-2xl border border-border bg-card text-card-foreground shadow-subtle space-y-3 transition-all duration-200 hover:shadow-card hover:-translate-y-0.5 hover:border-primary/30",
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

        {(change !== undefined || period) && (
          <div className="flex flex-wrap items-center gap-1.5 text-xs">
            {change !== undefined && (
              <span
                className={cn(
                  "inline-flex items-center font-bold px-1.5 py-0.5 rounded-md text-[11px]",
                  trend === "up" &&
                    "text-emerald-700 bg-emerald-50 dark:bg-emerald-950/60 dark:text-emerald-400",
                  trend === "down" &&
                    "text-rose-700 bg-rose-50 dark:bg-rose-950/60 dark:text-rose-400",
                  trend === "neutral" && "text-muted-foreground bg-muted"
                )}
              >
                {trend === "up" && <TrendingUp className="w-3 h-3 mr-1 shrink-0" />}
                {trend === "down" && <TrendingDown className="w-3 h-3 mr-1 shrink-0" />}
                {change}
              </span>
            )}
            {period && <span className="text-muted-foreground text-[11px]">{period}</span>}
          </div>
        )}
      </div>
    </div>
  );
}

export function PortalSkeletonCard({ className }: { className?: string }) {
  return (
    <div
      className={cn(
        "p-5 rounded-2xl border border-border bg-card shadow-subtle space-y-3 animate-pulse",
        className
      )}
    >
      <div className="flex items-center justify-between">
        <div className="h-3 w-24 rounded bg-muted" />
        <div className="h-8 w-8 rounded-xl bg-muted" />
      </div>
      <div className="h-7 w-32 rounded bg-muted" />
      <div className="h-3 w-40 rounded bg-muted" />
    </div>
  );
}

export function PortalCard({
  className,
  children,
}: {
  className?: string;
  children: React.ReactNode;
}) {
  return (
    <div
      className={cn(
        "rounded-2xl border border-border bg-card text-card-foreground shadow-subtle transition-all duration-200 hover:shadow-card",
        className
      )}
    >
      {children}
    </div>
  );
}

export function PortalBadge({
  children,
  variant = "neutral",
  hasDot = false,
}: {
  children: React.ReactNode;
  variant?: "neutral" | "primary" | "success" | "warning";
  hasDot?: boolean;
}) {
  const styles: Record<string, string> = {
    neutral: "bg-secondary text-secondary-foreground border-border",
    primary: "bg-primary/10 text-primary border-primary/20",
    success:
      "bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-500/15 dark:text-emerald-300 dark:border-emerald-500/30",
    warning:
      "bg-amber-50 text-amber-700 border-amber-200 dark:bg-amber-500/15 dark:text-amber-300 dark:border-amber-500/30",
  };
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold",
        styles[variant]
      )}
    >
      {hasDot && (
        <span
          className={cn(
            "w-1.5 h-1.5 rounded-full animate-pulse",
            variant === "success"
              ? "bg-emerald-500"
              : variant === "warning"
              ? "bg-amber-500"
              : "bg-primary"
          )}
        />
      )}
      {children}
    </span>
  );
}

export function PortalButton({
  className,
  variant = "primary",
  type = "button",
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "outline" | "ghost";
}) {
  const variants: Record<string, string> = {
    primary: "bg-primary text-primary-foreground hover:bg-primary-hover shadow-sm active:scale-[0.98]",
    outline: "border border-border bg-card text-foreground hover:bg-muted active:scale-[0.98]",
    ghost: "text-muted-foreground hover:bg-muted hover:text-foreground active:scale-[0.98]",
  };
  return (
    <button
      type={type}
      className={cn(
        "inline-flex items-center justify-center gap-2 rounded-xl px-4 py-2 text-xs font-semibold transition-all duration-150 disabled:opacity-50 disabled:cursor-not-allowed focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-1 cursor-pointer",
        variants[variant],
        className
      )}
      {...props}
    />
  );
}

export function PortalInput({
  className,
  ...props
}: React.InputHTMLAttributes<HTMLInputElement>) {
  return (
    <input
      className={cn(
        "w-full rounded-xl border border-input bg-background px-3.5 py-2.5 text-sm text-foreground placeholder:text-muted-foreground focus:border-primary focus:outline-none focus:ring-2 focus:ring-ring/30 transition-colors",
        className
      )}
      {...props}
    />
  );
}

export function PortalEmptyState({
  title,
  description,
  badge,
}: {
  title: string;
  description: string;
  badge?: string;
}) {
  return (
    <PortalCard className="p-8 text-center space-y-2">
      {badge && (
        <div>
          <PortalBadge variant="primary">{badge}</PortalBadge>
        </div>
      )}
      <h3 className="text-base font-bold text-foreground">{title}</h3>
      <p className="text-xs text-muted-foreground max-w-md mx-auto">{description}</p>
    </PortalCard>
  );
}
