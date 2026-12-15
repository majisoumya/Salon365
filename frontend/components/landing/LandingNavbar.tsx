"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { LocateFixed, MapPin, Menu, User, Wallet, X } from "lucide-react";
import { BranchSummary, formatInr } from "./types";

interface LandingNavbarProps {
  salonName: string;
  branches: BranchSummary[];
  selectedBranchId: string;
  nearestBranchId?: string;
  locatingBranch?: boolean;
  onSelectBranch: (id: string) => void;
  onDetectNearestBranch?: () => void;
  hasExperts: boolean;
  bookingHref: string;
  onBookClick: (e: React.MouseEvent, targetUrl: string) => void;
  customerName?: string | null;
  walletBalance?: string | null;
  onOpenAuth: () => void;
}

export function LandingNavbar({
  salonName,
  branches,
  selectedBranchId,
  nearestBranchId,
  locatingBranch,
  onSelectBranch,
  onDetectNearestBranch,
  hasExperts,
  bookingHref,
  onBookClick,
  customerName,
  walletBalance,
  onOpenAuth,
}: LandingNavbarProps) {
  const [scrolled, setScrolled] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 18);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  const navItems = [
    { label: "Home", href: "#home" },
    { label: "Services", href: "#services" },
    { label: "About", href: "#about" },
    ...(hasExperts ? [{ label: "Our Experts", href: "#experts" }] : []),
    { label: "Contact", href: "#contact" },
  ];

  return (
    <>
      {/* Subtle Dusty-Rose Top Announcement Bar (Inspired by Reference 2) */}
      <div className="bg-[#DFC5C0] text-[#3B2D2B] text-[11px] sm:text-xs font-medium py-2 px-4">
        <div className="max-w-7xl mx-auto flex items-center justify-between gap-4">
          <span className="truncate">
            Welcome to {salonName} — Bespoke Hair, Skin &amp; Bridal Care
          </span>
          <a
            href={bookingHref}
            onClick={(e) => onBookClick(e, bookingHref)}
            className="shrink-0 font-semibold tracking-wide underline-offset-4 hover:underline"
          >
            Book Now &rarr;
          </a>
        </div>
      </div>

      {/* Main Sticky Navigation */}
      <header
        className={`sticky top-0 z-40 transition-all duration-300 ${
          scrolled
            ? "bg-[#FAF7F2]/95 backdrop-blur-md border-b border-[#E8DFD5] shadow-[0_6px_24px_rgba(35,31,32,0.05)]"
            : "bg-[#FAF7F2]/85 backdrop-blur-sm border-b border-transparent"
        }`}
      >
        <div className="max-w-7xl mx-auto px-3 sm:px-6 lg:px-8 h-16 sm:h-20 flex items-center justify-between gap-2 sm:gap-4">
          {/* Brand Logo */}
          <Link href="/" className="flex items-center gap-2 sm:gap-3 min-w-0 group">
            <div className="w-9 h-9 sm:w-10 sm:h-10 rounded-full border border-[#C4A46C]/60 bg-white flex items-center justify-center shrink-0 transition-colors group-hover:border-[#B87C76]">
              <span className="font-editorial text-base sm:text-lg font-semibold text-[#231F20] tracking-tight">
                S
              </span>
            </div>
            <div className="min-w-0">
              <span className="font-editorial text-lg sm:text-2xl font-semibold tracking-tight text-[#231F20] block truncate">
                {salonName}
              </span>
              <span className="text-[10px] uppercase tracking-[0.22em] text-[#7A6F6A] hidden sm:block">
                Beauty &amp; Wellness Atelier
              </span>
            </div>
          </Link>

          {/* Center Navigation Links */}
          <nav
            aria-label="Primary Navigation"
            className="hidden lg:flex items-center gap-8 text-xs font-semibold uppercase tracking-[0.16em] text-[#4C4441]"
          >
            {navItems.map((item) => (
              <a
                key={item.href}
                href={item.href}
                className="hover:text-[#B87C76] transition-colors py-1"
              >
                {item.label}
              </a>
            ))}
          </nav>

          {/* Right Actions */}
          <div className="flex items-center gap-2.5 sm:gap-3 shrink-0">
            {branches.length > 0 && (
              <div className="hidden md:flex items-center gap-1.5 rounded-full border border-[#E8DFD5] bg-white px-3 py-1.5 text-xs">
                <MapPin className="w-3.5 h-3.5 text-[#B87C76] shrink-0" />
                <select
                  aria-label="Select salon branch"
                  value={selectedBranchId}
                  onChange={(e) => onSelectBranch(e.target.value)}
                  className="bg-transparent text-xs font-medium text-[#231F20] focus:outline-none cursor-pointer max-w-[170px]"
                >
                  {branches.map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.name}{nearestBranchId === b.id ? " (Nearest)" : ""}
                    </option>
                  ))}
                </select>
                {onDetectNearestBranch && branches.length > 1 && (
                  <button
                    type="button"
                    onClick={onDetectNearestBranch}
                    disabled={locatingBranch}
                    title="Use my location to select nearest branch"
                    aria-label="Detect nearest branch"
                    className="p-0.5 text-[#7A6F6A] hover:text-[#B87C76] transition-colors disabled:opacity-50"
                  >
                    <LocateFixed className={`w-3.5 h-3.5 ${locatingBranch ? "animate-pulse text-[#B87C76]" : ""}`} />
                  </button>
                )}
              </div>
            )}

            {customerName ? (
              <Link
                href="/account"
                className="inline-flex items-center gap-2 rounded-full border border-[#E8DFD5] bg-white px-3 py-1.5 text-xs font-medium text-[#231F20] hover:border-[#B87C76] transition-colors"
              >
                <Wallet className="w-3.5 h-3.5 text-[#B87C76]" />
                <span className="hidden sm:inline max-w-[90px] truncate">
                  {customerName.split(" ")[0]}
                </span>
                <span className="font-semibold text-[#6F4E4A]">
                  {formatInr(walletBalance || "0")}
                </span>
              </Link>
            ) : (
              <button
                type="button"
                onClick={onOpenAuth}
                className="inline-flex items-center gap-1.5 rounded-full border border-[#E8DFD5] bg-white px-3.5 py-2 text-xs font-medium text-[#231F20] hover:border-[#B87C76] transition-colors"
              >
                <User className="w-3.5 h-3.5 text-[#B87C76]" />
                <span className="hidden sm:inline">Sign In</span>
              </button>
            )}

            <a
              href={bookingHref}
              onClick={(e) => onBookClick(e, bookingHref)}
              className="inline-flex items-center justify-center rounded-sm bg-[#DFC5C0] hover:bg-[#D1B0AA] text-[#231F20] px-3 py-2 sm:px-5 sm:py-2.5 text-[11px] sm:text-xs font-semibold uppercase tracking-[0.12em] sm:tracking-[0.14em] transition-all hover:-translate-y-0.5 shrink-0"
            >
              <span className="sm:hidden">Book</span>
              <span className="hidden sm:inline">Book Appointment</span>
            </a>

            <button
              type="button"
              onClick={() => setMobileOpen((prev) => !prev)}
              aria-label="Toggle navigation menu"
              aria-expanded={mobileOpen}
              className="lg:hidden p-2 rounded-md border border-[#E8DFD5] bg-white text-[#231F20]"
            >
              {mobileOpen ? (
                <X className="w-5 h-5" />
              ) : (
                <Menu className="w-5 h-5" />
              )}
            </button>
          </div>
        </div>

        {/* Mobile Drawer */}
        {mobileOpen && (
          <div className="lg:hidden border-t border-[#E8DFD5] bg-[#FAF7F2] px-4 py-5 space-y-4">
            {branches.length > 0 && (
              <div className="flex items-center gap-2 rounded-lg border border-[#E8DFD5] bg-white px-3 py-2.5">
                <MapPin className="w-4 h-4 text-[#B87C76] shrink-0" />
                <select
                  aria-label="Select salon branch"
                  value={selectedBranchId}
                  onChange={(e) => onSelectBranch(e.target.value)}
                  className="w-full bg-transparent text-sm font-medium text-[#231F20] focus:outline-none"
                >
                  {branches.map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.name} — {b.city}{nearestBranchId === b.id ? " (Nearest)" : ""}
                    </option>
                  ))}
                </select>
                {onDetectNearestBranch && branches.length > 1 && (
                  <button
                    type="button"
                    onClick={onDetectNearestBranch}
                    disabled={locatingBranch}
                    title="Use my location to select nearest branch"
                    aria-label="Detect nearest branch"
                    className="p-1 text-[#7A6F6A] hover:text-[#B87C76] transition-colors shrink-0 disabled:opacity-50"
                  >
                    <LocateFixed className={`w-4 h-4 ${locatingBranch ? "animate-pulse text-[#B87C76]" : ""}`} />
                  </button>
                )}
              </div>
            )}

            <nav className="flex flex-col space-y-2 text-sm font-medium text-[#231F20]">
              {navItems.map((item) => (
                <a
                  key={item.href}
                  href={item.href}
                  onClick={() => setMobileOpen(false)}
                  className="px-3 py-2 rounded-lg hover:bg-[#F2EBE3] transition-colors"
                >
                  {item.label}
                </a>
              ))}
            </nav>

            <a
              href={bookingHref}
              onClick={(e) => {
                setMobileOpen(false);
                onBookClick(e, bookingHref);
              }}
              className="block w-full text-center rounded-sm bg-[#B87C76] text-white py-3 text-xs font-semibold uppercase tracking-[0.16em]"
            >
              Book Your Appointment
            </a>
          </div>
        )}
      </header>
    </>
  );
}
