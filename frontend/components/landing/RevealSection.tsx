"use client";

import React from "react";

export function RevealSection({
  children,
  className = "",
}: {
  children: React.ReactNode;
  className?: string;
  delayMs?: number;
}) {
  return <div className={`w-full min-w-0 ${className}`}>{children}</div>;
}
