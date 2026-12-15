"use client";

import React, { useMemo, useState } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

export interface DailyTrendPoint {
  local_date: string;
  total_bookings: number;
  completed_bookings: number;
  cancelled_or_noshow: number;
  active_booked_revenue: string | number;
  recognized_revenue: string | number;
  collected_cash: string | number;
  refunded_cash: string | number;
}

export interface CategorySlice {
  category_name: string;
  booked_lines: number;
  completed_lines: number;
  recognized_revenue: string | number;
  revenue_share_pct: number;
}

export interface SpecialistHoursItem {
  staff_id: string;
  staff_name: string;
  booked_minutes: number;
  completed_appointments: number;
  revenue_attributed: string | number;
}

interface AnalyticsChartsGridProps {
  dailyTrend: DailyTrendPoint[];
  categories: CategorySlice[];
  staffRows: SpecialistHoursItem[];
  renderKey: number;
}

const DONUT_COLORS = [
  "#4E6451", // Deep sage
  "#5D615F", // Slate charcoal
  "#9B7B6B", // Warm taupe rose
  "#A9BCA9", // Soft sage
  "#272E2A", // Forest ink
  "#C09E62", // Champagne gold
];

function formatShortDate(isoDate: string): string {
  const parts = isoDate.split("-");
  if (parts.length !== 3) return isoDate;
  const d = new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]));
  if (Number.isNaN(d.getTime())) return isoDate;
  return d.toLocaleDateString("en-IN", { day: "numeric", month: "short" });
}

function formatAxisInr(val: number): string {
  if (val >= 100000) return `₹${(val / 100000).toFixed(1)}L`;
  if (val >= 1000) return `₹${Math.round(val / 1000)}k`;
  return `₹${Math.round(val)}`;
}

function niceCeil(maxVal: number, steps = 4): number {
  if (maxVal <= 0) return steps;
  const rawStep = maxVal / steps;
  const mag = Math.pow(10, Math.floor(Math.log10(rawStep)));
  const norm = rawStep / mag;
  let niceNorm = 1;
  if (norm <= 1) niceNorm = 1;
  else if (norm <= 2) niceNorm = 2;
  else if (norm <= 2.5) niceNorm = 2.5;
  else if (norm <= 5) niceNorm = 5;
  else niceNorm = 10;
  return niceNorm * mag * steps;
}

export function AnalyticsChartsGrid({
  dailyTrend,
  categories,
  staffRows,
  renderKey,
}: AnalyticsChartsGridProps) {
  const [hoveredRevIdx, setHoveredRevIdx] = useState<number | null>(null);
  const [hoveredCatIdx, setHoveredCatIdx] = useState<number | null>(null);
  const [hoveredStaffIdx, setHoveredStaffIdx] = useState<number | null>(null);
  const [hoveredBookIdx, setHoveredBookIdx] = useState<number | null>(null);

  // Sample up to 10 points evenly if range is 30d+ so X-axis stays clean
  const trendPoints = useMemo(() => {
    if (!dailyTrend || dailyTrend.length === 0) return [];
    if (dailyTrend.length <= 10) return dailyTrend;
    const step = (dailyTrend.length - 1) / 9;
    const picked: DailyTrendPoint[] = [];
    for (let i = 0; i < 10; i++) {
      picked.push(dailyTrend[Math.round(i * step)]);
    }
    return picked;
  }, [dailyTrend]);

  // 1. Revenue Trend Series (prefer recognized_revenue, show active_booked_revenue when recognized is 0)
  const revenueSeries = useMemo(() => {
    const hasRecognized = trendPoints.some((p) => Number(p.recognized_revenue) > 0);
    return trendPoints.map((p) => ({
      label: formatShortDate(p.local_date),
      value: Number(hasRecognized ? p.recognized_revenue : p.active_booked_revenue) || 0,
      bookings: p.total_bookings,
    }));
  }, [trendPoints]);

  const maxRev = useMemo(
    () => niceCeil(Math.max(0, ...revenueSeries.map((d) => d.value)), 4),
    [revenueSeries]
  );

  // 2. Category Donut Series
  const categorySlices = useMemo(() => {
    if (!categories || categories.length === 0) return [];
    const hasRev = categories.some((c) => Number(c.recognized_revenue) > 0);
    const items = categories.slice(0, 6).map((c, idx) => ({
      name: c.category_name || "Uncategorized",
      value: Number(hasRev ? c.recognized_revenue : c.booked_lines) || 0,
      isRevenue: hasRev,
      color: DONUT_COLORS[idx % DONUT_COLORS.length],
    }));
    const total = items.reduce((acc, i) => acc + i.value, 0);
    return items.map((item) => ({
      ...item,
      pct: total > 0 ? (item.value / total) * 100 : 0,
    }));
  }, [categories]);

  const categoryTotal = useMemo(
    () => categorySlices.reduce((acc, s) => acc + s.value, 0),
    [categorySlices]
  );

  // 3. Booked Hours by Specialist
  const specialistBars = useMemo(() => {
    return (staffRows || []).slice(0, 7).map((st) => ({
      name: st.staff_name.split(" ")[0] || st.staff_name,
      fullName: st.staff_name,
      hours: Number(((st.booked_minutes || 0) / 60).toFixed(1)),
      appointments: st.completed_appointments,
      revenue: Number(st.revenue_attributed || 0),
    }));
  }, [staffRows]);

  const maxHours = useMemo(
    () => niceCeil(Math.max(2, ...specialistBars.map((b) => b.hours)), 4),
    [specialistBars]
  );

  // 4. Bookings Trend Bars
  const bookingsBars = useMemo(() => {
    return trendPoints.map((p) => ({
      label: formatShortDate(p.local_date),
      total: p.total_bookings || 0,
      completed: p.completed_bookings || 0,
    }));
  }, [trendPoints]);

  const maxBookings = useMemo(
    () => niceCeil(Math.max(4, ...bookingsBars.map((b) => b.total)), 4),
    [bookingsBars]
  );

  // SVG Geometry Constants
  const W = 520;
  const H = 220;
  const PAD = { top: 18, right: 18, bottom: 32, left: 48 };
  const plotW = W - PAD.left - PAD.right;
  const plotH = H - PAD.top - PAD.bottom;

  // Line Chart Path
  const lineCoords = useMemo(() => {
    if (revenueSeries.length === 0) return [];
    const n = revenueSeries.length;
    return revenueSeries.map((pt, idx) => {
      const x = n === 1 ? PAD.left + plotW / 2 : PAD.left + (idx / (n - 1)) * plotW;
      const y = PAD.top + plotH - (pt.value / maxRev) * plotH;
      return { x, y, ...pt };
    });
  }, [revenueSeries, maxRev, plotW, plotH]);

  const linePathD = useMemo(() => {
    if (lineCoords.length === 0) return "";
    return lineCoords
      .map((pt, i) => `${i === 0 ? "M" : "L"} ${pt.x.toFixed(1)} ${pt.y.toFixed(1)}`)
      .join(" ");
  }, [lineCoords]);

  const areaPathD = useMemo(() => {
    if (lineCoords.length === 0) return "";
    const first = lineCoords[0];
    const last = lineCoords[lineCoords.length - 1];
    const baseY = PAD.top + plotH;
    return `${linePathD} L ${last.x.toFixed(1)} ${baseY} L ${first.x.toFixed(1)} ${baseY} Z`;
  }, [lineCoords, linePathD, plotH]);

  return (
    <div key={renderKey} className="grid grid-cols-1 lg:grid-cols-2 gap-6">
      <style>{`
        @keyframes s360DrawLine {
          from { stroke-dashoffset: 1400; }
          to { stroke-dashoffset: 0; }
        }
        @keyframes s360RiseBar {
          from { transform: scaleY(0); opacity: 0.35; }
          to { transform: scaleY(1); opacity: 1; }
        }
        @keyframes s360SpinArc {
          from { stroke-dashoffset: 380; opacity: 0.4; }
          to { opacity: 1; }
        }
        .s360-line-draw {
          stroke-dasharray: 1400;
          animation: s360DrawLine 0.9s cubic-bezier(0.22, 1, 0.36, 1) forwards;
        }
        .s360-bar-rise {
          transform-box: fill-box;
          transform-origin: bottom center;
          animation: s360RiseBar 0.65s cubic-bezier(0.22, 1, 0.36, 1) both;
        }
        .s360-donut-arc {
          animation: s360SpinArc 0.75s cubic-bezier(0.22, 1, 0.36, 1) both;
        }
      `}</style>

      {/* ================================================================== */}
      {/* 1. REVENUE TREND (LINE CHART)                                      */}
      {/* ================================================================== */}
      <Card className="border-border bg-card overflow-hidden">
        <CardHeader className="pb-2 flex flex-row items-center justify-between">
          <div>
            <CardTitle className="text-base font-serif tracking-tight">
              Revenue trend
            </CardTitle>
            <p className="text-[11px] text-muted-foreground mt-0.5">
              Live daily revenue trajectory across selected range
            </p>
          </div>
          {hoveredRevIdx !== null && lineCoords[hoveredRevIdx] && (
            <div className="text-right text-xs bg-muted/70 px-2.5 py-1 rounded-lg border border-border">
              <span className="font-semibold text-foreground">
                {lineCoords[hoveredRevIdx].label}:{" "}
                ₹{lineCoords[hoveredRevIdx].value.toLocaleString("en-IN")}
              </span>
            </div>
          )}
        </CardHeader>
        <CardContent className="pt-2">
          {lineCoords.length === 0 ? (
            <div className="h-[220px] flex items-center justify-center text-xs text-muted-foreground">
              No revenue trend data for this period.
            </div>
          ) : (
            <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-56 overflow-visible">
              <defs>
                <linearGradient id="s360RevFill" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#4E6451" stopOpacity="0.18" />
                  <stop offset="100%" stopColor="#4E6451" stopOpacity="0.0" />
                </linearGradient>
              </defs>

              {/* Y-Axis Gridlines */}
              {[0, 0.25, 0.5, 0.75, 1].map((t) => {
                const y = PAD.top + plotH * (1 - t);
                const val = maxRev * t;
                return (
                  <g key={t}>
                    <line
                      x1={PAD.left}
                      y1={y}
                      x2={W - PAD.right}
                      y2={y}
                      stroke="currentColor"
                      className="text-border"
                      strokeDasharray={t === 0 ? undefined : "3 3"}
                    />
                    <text
                      x={PAD.left - 8}
                      y={y + 4}
                      textAnchor="end"
                      className="fill-muted-foreground text-[10px]"
                    >
                      {formatAxisInr(val)}
                    </text>
                  </g>
                );
              })}

              {/* Vertical dashed guides */}
              {lineCoords.map((pt, i) => (
                <line
                  key={`vg-${i}`}
                  x1={pt.x}
                  y1={PAD.top}
                  x2={pt.x}
                  y2={PAD.top + plotH}
                  stroke="currentColor"
                  className="text-border/60"
                  strokeDasharray="3 3"
                />
              ))}

              {/* Subtle area under curve */}
              {areaPathD && <path d={areaPathD} fill="url(#s360RevFill)" />}

              {/* Animated Line */}
              <path
                d={linePathD}
                fill="none"
                stroke="#4E6451"
                strokeWidth="2.5"
                strokeLinecap="round"
                strokeLinejoin="round"
                className="s360-line-draw"
              />

              {/* Nodes + X-Axis Labels */}
              {lineCoords.map((pt, i) => {
                const active = hoveredRevIdx === i;
                return (
                  <g
                    key={`pt-${i}`}
                    className="cursor-pointer"
                    onMouseEnter={() => setHoveredRevIdx(i)}
                    onMouseLeave={() => setHoveredRevIdx(null)}
                  >
                    <circle
                      cx={pt.x}
                      cy={pt.y}
                      r={active ? 6 : 4}
                      fill="hsl(var(--card))"
                      stroke="#4E6451"
                      strokeWidth="2.5"
                      className="transition-all duration-150"
                    />
                    <text
                      x={pt.x}
                      y={H - 8}
                      textAnchor="middle"
                      className="fill-muted-foreground text-[10px]"
                    >
                      {pt.label}
                    </text>
                  </g>
                );
              })}
            </svg>
          )}
        </CardContent>
      </Card>

      {/* ================================================================== */}
      {/* 2. REVENUE BY CATEGORY (DONUT CHART)                               */}
      {/* ================================================================== */}
      <Card className="border-border bg-card overflow-hidden">
        <CardHeader className="pb-2">
          <CardTitle className="text-base font-serif tracking-tight">
            Revenue by category
          </CardTitle>
          <p className="text-[11px] text-muted-foreground mt-0.5">
            Share across active service categories
          </p>
        </CardHeader>
        <CardContent className="pt-2">
          {categorySlices.length === 0 ? (
            <div className="h-[220px] flex items-center justify-center text-xs text-muted-foreground">
              No category breakdown available for this period.
            </div>
          ) : (
            <div className="flex flex-col sm:flex-row items-center justify-center gap-6 min-h-[220px]">
              <div className="relative w-44 h-44 shrink-0">
                <svg viewBox="0 0 160 160" className="w-full h-full -rotate-90">
                  {(() => {
                    const radius = 56;
                    const circumference = 2 * Math.PI * radius;
                    let cumulative = 0;
                    return categorySlices.map((slice, idx) => {
                      const dashLen = (slice.pct / 100) * circumference;
                      const gap = categorySlices.length > 1 ? 2.5 : 0;
                      const offset = -cumulative;
                      cumulative += dashLen;
                      const active = hoveredCatIdx === idx;

                      return (
                        <circle
                          key={slice.name}
                          cx="80"
                          cy="80"
                          r={radius}
                          fill="transparent"
                          stroke={slice.color}
                          strokeWidth={active ? 32 : 26}
                          strokeDasharray={`${Math.max(0, dashLen - gap)} ${circumference}`}
                          strokeDashoffset={offset}
                          className="s360-donut-arc cursor-pointer transition-all duration-200"
                          onMouseEnter={() => setHoveredCatIdx(idx)}
                          onMouseLeave={() => setHoveredCatIdx(null)}
                        />
                      );
                    });
                  })()}
                </svg>

                {/* Center Label */}
                <div className="absolute inset-0 flex flex-col items-center justify-center text-center pointer-events-none px-4">
                  <span className="text-[10px] uppercase tracking-wider text-muted-foreground font-semibold truncate max-w-[90px]">
                    {hoveredCatIdx !== null && categorySlices[hoveredCatIdx]
                      ? categorySlices[hoveredCatIdx].name
                      : "Total"}
                  </span>
                  <span className="text-sm font-bold text-foreground">
                    {hoveredCatIdx !== null && categorySlices[hoveredCatIdx]
                      ? `${categorySlices[hoveredCatIdx].pct.toFixed(0)}%`
                      : categorySlices[0]?.isRevenue
                      ? formatAxisInr(categoryTotal)
                      : `${categoryTotal} bkgs`}
                  </span>
                </div>
              </div>

              {/* Clean Legend */}
              <div className="grid grid-cols-2 sm:grid-cols-1 gap-x-4 gap-y-2 text-xs w-full sm:w-auto max-w-[220px]">
                {categorySlices.map((slice, idx) => (
                  <div
                    key={slice.name}
                    onMouseEnter={() => setHoveredCatIdx(idx)}
                    onMouseLeave={() => setHoveredCatIdx(null)}
                    className={`flex items-center justify-between gap-2 px-2 py-1 rounded-md cursor-pointer transition-colors ${
                      hoveredCatIdx === idx ? "bg-muted" : ""
                    }`}
                  >
                    <div className="flex items-center gap-2 min-w-0">
                      <span
                        className="w-2.5 h-2.5 rounded-full shrink-0"
                        style={{ backgroundColor: slice.color }}
                      />
                      <span className="truncate text-foreground font-medium">
                        {slice.name}
                      </span>
                    </div>
                    <span className="font-mono text-[11px] text-muted-foreground shrink-0">
                      {slice.pct.toFixed(0)}%
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </CardContent>
      </Card>

      {/* ================================================================== */}
      {/* 3. BOOKED HOURS BY SPECIALIST (ROUNDED GOLD BARS)                  */}
      {/* ================================================================== */}
      <Card className="border-border bg-card overflow-hidden">
        <CardHeader className="pb-2 flex flex-row items-center justify-between">
          <div>
            <CardTitle className="text-base font-serif tracking-tight">
              Booked hours by specialist
            </CardTitle>
            <p className="text-[11px] text-muted-foreground mt-0.5">
              Scheduled chair hours per active stylist
            </p>
          </div>
          {hoveredStaffIdx !== null && specialistBars[hoveredStaffIdx] && (
            <div className="text-right text-xs bg-muted/70 px-2.5 py-1 rounded-lg border border-border">
              <span className="font-semibold text-foreground">
                {specialistBars[hoveredStaffIdx].fullName}:{" "}
                {specialistBars[hoveredStaffIdx].hours}h
              </span>
            </div>
          )}
        </CardHeader>
        <CardContent className="pt-2">
          {specialistBars.length === 0 ? (
            <div className="h-[220px] flex items-center justify-center text-xs text-muted-foreground">
              No specialist utilisation data for this period.
            </div>
          ) : (
            <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-56 overflow-visible">
              {[0, 0.25, 0.5, 0.75, 1].map((t) => {
                const y = PAD.top + plotH * (1 - t);
                const val = (maxHours * t).toFixed(1).replace(/\.0$/, "");
                return (
                  <g key={t}>
                    <line
                      x1={PAD.left}
                      y1={y}
                      x2={W - PAD.right}
                      y2={y}
                      stroke="currentColor"
                      className="text-border"
                      strokeDasharray={t === 0 ? undefined : "3 3"}
                    />
                    <text
                      x={PAD.left - 8}
                      y={y + 4}
                      textAnchor="end"
                      className="fill-muted-foreground text-[10px]"
                    >
                      {val}
                    </text>
                  </g>
                );
              })}

              {specialistBars.map((bar, idx) => {
                const slotW = plotW / specialistBars.length;
                const barW = Math.min(48, slotW * 0.62);
                const x = PAD.left + idx * slotW + (slotW - barW) / 2;
                const barH = Math.max(2, (bar.hours / maxHours) * plotH);
                const y = PAD.top + plotH - barH;
                const active = hoveredStaffIdx === idx;

                return (
                  <g
                    key={bar.fullName}
                    className="cursor-pointer"
                    onMouseEnter={() => setHoveredStaffIdx(idx)}
                    onMouseLeave={() => setHoveredStaffIdx(null)}
                  >
                    <rect
                      x={x}
                      y={y}
                      width={barW}
                      height={barH}
                      rx="5"
                      ry="5"
                      fill={active ? "#D2AE6D" : "#B8965A"}
                      style={{ animationDelay: `${idx * 60}ms` }}
                      className="s360-bar-rise transition-colors duration-150"
                    />
                    <text
                      x={x + barW / 2}
                      y={H - 8}
                      textAnchor="middle"
                      className="fill-muted-foreground text-[10px]"
                    >
                      {bar.name}
                    </text>
                  </g>
                );
              })}
            </svg>
          )}
        </CardContent>
      </Card>

      {/* ================================================================== */}
      {/* 4. BOOKINGS VOLUME TREND (ROUNDED SAGE BARS)                       */}
      {/* ================================================================== */}
      <Card className="border-border bg-card overflow-hidden">
        <CardHeader className="pb-2 flex flex-row items-center justify-between">
          <div>
            <CardTitle className="text-base font-serif tracking-tight">
              Bookings trend
            </CardTitle>
            <p className="text-[11px] text-muted-foreground mt-0.5">
              Appointment volume across selected dates
            </p>
          </div>
          {hoveredBookIdx !== null && bookingsBars[hoveredBookIdx] && (
            <div className="text-right text-xs bg-muted/70 px-2.5 py-1 rounded-lg border border-border">
              <span className="font-semibold text-foreground">
                {bookingsBars[hoveredBookIdx].label}:{" "}
                {bookingsBars[hoveredBookIdx].total} bookings
              </span>
            </div>
          )}
        </CardHeader>
        <CardContent className="pt-2">
          {bookingsBars.length === 0 ? (
            <div className="h-[220px] flex items-center justify-center text-xs text-muted-foreground">
              No booking volume data for this period.
            </div>
          ) : (
            <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-56 overflow-visible">
              {[0, 0.25, 0.5, 0.75, 1].map((t) => {
                const y = PAD.top + plotH * (1 - t);
                const val = Math.round(maxBookings * t);
                return (
                  <g key={t}>
                    <line
                      x1={PAD.left}
                      y1={y}
                      x2={W - PAD.right}
                      y2={y}
                      stroke="currentColor"
                      className="text-border"
                      strokeDasharray={t === 0 ? undefined : "3 3"}
                    />
                    <text
                      x={PAD.left - 8}
                      y={y + 4}
                      textAnchor="end"
                      className="fill-muted-foreground text-[10px]"
                    >
                      {val}
                    </text>
                  </g>
                );
              })}

              {bookingsBars.map((bar, idx) => {
                const slotW = plotW / bookingsBars.length;
                const barW = Math.min(48, slotW * 0.62);
                const x = PAD.left + idx * slotW + (slotW - barW) / 2;
                const barH = Math.max(bar.total > 0 ? 4 : 0, (bar.total / maxBookings) * plotH);
                const y = PAD.top + plotH - barH;
                const active = hoveredBookIdx === idx;

                return (
                  <g
                    key={bar.label + idx}
                    className="cursor-pointer"
                    onMouseEnter={() => setHoveredBookIdx(idx)}
                    onMouseLeave={() => setHoveredBookIdx(null)}
                  >
                    <rect
                      x={x}
                      y={y}
                      width={barW}
                      height={barH}
                      rx="5"
                      ry="5"
                      fill={active ? "#617D65" : "#4E6451"}
                      style={{ animationDelay: `${idx * 55}ms` }}
                      className="s360-bar-rise transition-colors duration-150"
                    />
                    <text
                      x={x + barW / 2}
                      y={H - 8}
                      textAnchor="middle"
                      className="fill-muted-foreground text-[10px]"
                    >
                      {bar.label}
                    </text>
                  </g>
                );
              })}
            </svg>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
