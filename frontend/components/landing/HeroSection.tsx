"use client";

import React from "react";
import { ArrowRight, MapPin } from "lucide-react";
import { BranchSummary } from "./types";

interface HeroSectionProps {
  salonName: string;
  activeBranch?: BranchSummary;
  serviceCount: number;
  bookingHref: string;
  onBookClick: (e: React.MouseEvent, targetUrl: string) => void;
}

export function HeroSection({
  salonName,
  activeBranch,
  serviceCount,
  bookingHref,
  onBookClick,
}: HeroSectionProps) {
  return (
    <section
      id="home"
      className="relative bg-[#FAF7F2] pt-8 pb-12 sm:pt-14 sm:pb-16 lg:pt-16 lg:pb-20 border-b border-[#E8DFD5]"
    >
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className="grid lg:grid-cols-12 gap-10 lg:gap-12 items-center">
          {/* Left Editorial Column */}
          <div className="lg:col-span-6 space-y-6">
            {activeBranch && (
              <div className="inline-flex items-center gap-2 text-xs uppercase tracking-[0.2em] text-[#7A6F6A] font-medium">
                <MapPin className="w-3.5 h-3.5 text-[#B87C76]" />
                <span>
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

            {/* Primary & Secondary CTAs (Inspired by Reference 1) */}
            <div className="flex flex-wrap items-center gap-5 pt-2">
              <a
                href={bookingHref}
                onClick={(e) => onBookClick(e, bookingHref)}
                className="inline-flex items-center gap-2 rounded-md border border-[#C4A46C] bg-white px-7 py-3.5 text-sm font-medium text-[#231F20] shadow-[0_6px_20px_rgba(35,31,32,0.06)] hover:bg-[#F8ECE8] hover:border-[#B87C76] hover:-translate-y-0.5 transition-all"
              >
                <span>Book Your Appointment</span>
                <ArrowRight className="w-4 h-4 text-[#B87C76]" />
              </a>

              <a
                href="#services"
                className="text-sm font-medium text-[#4C4441] underline underline-offset-8 decoration-[#C4A46C] hover:text-[#231F20] transition-colors py-2"
              >
                Explore Our Services
              </a>
            </div>

            {/* Grounded Fact Strip */}
            <div className="pt-4 flex flex-wrap items-center gap-6 text-xs text-[#6E6560] border-t border-[#E8DFD5]/80">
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

          {/* Right Editorial Image Column */}
          <div className="lg:col-span-6">
            <div className="relative mx-auto max-w-xl">
              <div className="aspect-[4/4.3] sm:aspect-[4/4] overflow-hidden rounded-sm bg-[#EFE6DC] shadow-[0_24px_60px_-24px_rgba(35,31,32,0.22)]">
                <img
                  src="/images/hero-salon.jpg"
                  alt={`${salonName} serene salon styling lounge and treatment sanctuary`}
                  className="w-full h-full object-cover animate-hero-reveal"
                />
              </div>

              {/* Anchored Editorial Note Strip (Inspired by Reference 1) */}
              <div className="mt-4 sm:mt-0 sm:absolute sm:-bottom-5 sm:left-6 sm:right-6 bg-white border border-[#E8DFD5] px-5 py-3.5 shadow-sm flex items-center justify-between gap-4">
                <span className="text-[11px] uppercase tracking-[0.2em] text-[#5F5753] font-medium">
                  Hair Artistry &bull; Botanical Skin &bull; Bridal Studio
                </span>
                <span className="hidden sm:inline text-xs font-medium text-[#B87C76] shrink-0">
                  Online Booking Open
                </span>
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
