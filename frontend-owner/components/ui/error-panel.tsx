"use client";

import React from "react";
import { cn } from "@/lib/utils";
import { AlertCircle, RotateCcw } from "lucide-react";
import { Button } from "./button";

export interface ErrorPanelProps {
  title?: string;
  message: string;
  onRetry?: () => void;
  className?: string;
}

export function ErrorPanel({
  title = "Something went wrong",
  message,
  onRetry,
  className,
}: ErrorPanelProps) {
  return (
    <div
      className={cn(
        "p-4 md:p-5 rounded-2xl bg-rose-50/80 dark:bg-rose-950/40 border border-rose-200 dark:border-rose-900/60 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs",
        className
      )}
    >
      <div className="flex items-start gap-3">
        <div className="p-2 rounded-xl bg-rose-100 text-rose-600 dark:bg-rose-900/60 dark:text-rose-300 shrink-0">
          <AlertCircle className="w-4 h-4" />
        </div>
        <div className="space-y-0.5">
          <h4 className="font-bold text-rose-900 dark:text-rose-200">{title}</h4>
          <p className="text-rose-800/90 dark:text-rose-300/80 leading-relaxed">{message}</p>
        </div>
      </div>

      {onRetry && (
        <Button
          variant="outline"
          size="sm"
          onClick={onRetry}
          leftIcon={<RotateCcw className="w-3.5 h-3.5" />}
          className="border-rose-200 dark:border-rose-800 text-rose-800 dark:text-rose-200 hover:bg-rose-100/50 shrink-0"
        >
          Try Again
        </Button>
      )}
    </div>
  );
}
