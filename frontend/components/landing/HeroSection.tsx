"use client";

import React, { useState } from "react";
import { ArrowRight, MapPin } from "lucide-react";
import { BranchSummary } from "./types";

interface HeroSectionProps {
  salonName: string;
  activeBranch?: BranchSummary;
  serviceCount: number;
  bookingHref: string;
  onBookClick: (e: React.MouseEvent, targetUrl: string) => void;
}

const HERO_GALLERY_TABS = [
  {
    id: "lounge",
    label: "Salon Lounge",
    caption: "Sunlit styling suites & serene welcome",
    image: "/images/hero-salon.jpg",
  },
  {
    id: "hair",
    label: "Hair Artistry",
    caption: "Bespoke cuts, gloss & dimensional colour",
    image: "/images/gallery-hair.jpg",
  },
  {
    id: "spa",
    label: "Botanical Spa",
    caption: "Restorative skin & scalp rituals",
    image: "/images/gallery-spa.jpg",
  },
  {
    id: "bridal",
    label: "Bridal Studio",
    caption: "Timeless bridal & occasion styling",
    image: "/images/gallery-bridal.jpg",
  },
];

export function HeroSection({
  salonName,
  activeBranch,
  serviceCount,
  bookingHref,
  onBookClick,
}: HeroSectionProps) {
  const [activeTabIdx, setActiveTabIdx] = useState(0);
  const currentVisual = HERO_GALLERY_TABS[activeTabIdx] || HERO_GALLERY_TABS[0];

  return (
    <section
      id="home"
      className="relative bg-[#FAF7F2] pt-8 pb-14 sm:pt-14 sm:pb-20 border-b border-[#E8DFD5]"
    >
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className="grid lg:grid-cols-12 gap-10 lg:gap-12 items-center">
          {/* Left Editorial Column */}
          <div className="lg:col-span-6 min-w-0 space-y-6">
            {activeBranch && (
              <div className="inline-flex items-center gap-2 text-xs uppercase tracking-[0.2em] text-[#7A6F6A] font-medium">
                <MapPin className="w-3.5 h-3.5 text-[#B87C76] shrink-0" />
                <span className="truncate">
                  {activeBranch.name} &bull; {activeBranch.city}
                </span>
              </div>
            )}

            <h1 className="font-editorial text-4xl sm:text-5xl lg:text-[3.75rem] font-medium leading-[1.08] text-[#231F20]">
              Elevate Your Ritual.{" "}
              <span className="block text-[#5E4946]">
                Experience {salonName}.
              </span>
            </h1>

            <p className="text-base sm:text-lg text-[#5F5753] max-w-lg leading-relaxed">
              A quiet sanctuary for bespoke hair artistry, restorative skin
              rituals, and thoughtful beauty care — tailored around your schedule.
            </p>

            {/* Primary & Secondary CTAs (Zero overlap on mobile & desktop) */}
            <div className="flex flex-col sm:flex-row sm:flex-wrap items-stretch sm:items-center gap-3.5 sm:gap-5 pt-2">
              <a
                href={bookingHref}
                onClick={(e) => onBookClick(e, bookingHref)}
                className="inline-flex items-center justify-center gap-2 rounded-md border border-[#C4A46C] bg-white px-7 py-3.5 text-sm font-medium text-[#231F20] shadow-[0_6px_20px_rgba(35,31,32,0.06)] hover:bg-[#F8ECE8] hover:border-[#B87C76] hover:-translate-y-0.5 transition-all"
              >
                <span>Book Your Appointment</span>
                <ArrowRight className="w-4 h-4 text-[#B87C76]" />
              </a>

              <a
                href="#services"
                className="inline-flex items-center justify-center text-sm font-medium text-[#4C4441] underline underline-offset-8 decoration-[#C4A46C] hover:text-[#231F20] transition-colors py-2.5"
              >
                Explore Our Services
              </a>
            </div>

            {/* Grounded Fact Strip */}
            <div className="pt-4 flex flex-wrap items-center gap-x-6 gap-y-2 text-xs text-[#6E6560] border-t border-[#E8DFD5]/80">
              {serviceCount > 0 && (
                <span>
                  <strong className="font-semibold text-[#231F20]">
                    {serviceCount}+
                  </strong>{" "}
                  Curated Treatments
                </span>
              )}
              <span>
                <strong className="font-semibold text-[#231F20]">
                  Transparent
                </strong>{" "}
                Pricing &amp; Durations
              </span>
              <span>
                <strong className="font-semibold text-[#231F20]">
                  Instant
                </strong>{" "}
                Online Reservation
              </span>
            </div>
          </div>

          {/* Right Interactive Editorial Image Column */}
          <div className="lg:col-span-6 min-w-0">
            <div className="relative mx-auto max-w-xl space-y-3">
              <div className="relative aspect-[4/3.8] sm:aspect-[4/3.6] overflow-hidden rounded-sm bg-[#EFE6DC] shadow-[0_24px_60px_-24px_rgba(35,31,32,0.22)]">
                <img
                  key={currentVisual.image}
                  src={currentVisual.image}
                  alt={`${salonName} — ${currentVisual.caption}`}
                  className="w-full h-full object-cover animate-hero-reveal"
                />
                <div className="absolute inset-x-0 bottom-0 bg-gradient-to-t from-[#231F20]/70 via-[#231F20]/20 to-transparent p-4 sm:p-5 text-white">
                  <p className="text-[10px] uppercase tracking-[0.2em] text-white/80 font-medium">
                    {currentVisual.label}
                  </p>
                  <p className="font-editorial text-lg sm:text-xl font-medium">
                    {currentVisual.caption}
                  </p>
                </div>
              </div>

              {/* Interactive Space Switcher Pills (Cleanly scrollable on phone) */}
              <div className="flex items-center gap-2 overflow-x-auto no-scrollbar pb-1">
                {HERO_GALLERY_TABS.map((tab, idx) => {
                  const active = idx === activeTabIdx;
                  return (
                    <button
                      key={tab.id}
                      type="button"
                      onClick={() => setActiveTabIdx(idx)}
                      className={`shrink-0 rounded-full px-3.5 py-1.5 text-xs font-medium border transition-all ${
                        active
                          ? "bg-[#231F20] text-white border-[#231F20]"
                          : "bg-white text-[#5F5753] border-[#E8DFD5] hover:border-[#B87C76]"
                      }`}
                    >
                      {tab.label}
                    </button>
                  );
                })}
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
