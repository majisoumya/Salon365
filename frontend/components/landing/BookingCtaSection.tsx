"use client";

import React from "react";
import { ArrowRight } from "lucide-react";
import { RevealSection } from "./RevealSection";

interface BookingCtaSectionProps {
  bookingHref: string;
  onBookClick: (e: React.MouseEvent, targetUrl: string) => void;
}

export function BookingCtaSection({
  bookingHref,
  onBookClick,
}: BookingCtaSectionProps) {
  return (
    <section className="bg-[#F5EBE5] py-16 sm:py-24 border-b border-[#E8DFD5]">
      <div className="max-w-4xl mx-auto px-4 sm:px-6 lg:px-8 text-center">
        <RevealSection>
          <p className="text-[11px] uppercase tracking-[0.24em] text-[#7B5955] font-semibold mb-3">
            Reserve Your Time
          </p>
          <h2 className="font-editorial text-3xl sm:text-5xl font-medium text-[#231F20] leading-tight">
            Ready for Your Next Transformation?
          </h2>
          <p className="text-sm sm:text-base text-[#5F5753] max-w-xl mx-auto mt-4 leading-relaxed">
            Take a moment for yourself. Choose your service and let our
            professionals take care of the rest.
          </p>

          <div className="mt-8">
            <a
              href={bookingHref}
              onClick={(e) => onBookClick(e, bookingHref)}
              className="inline-flex items-center gap-2.5 rounded-sm bg-[#231F20] hover:bg-[#3A3335] text-white px-8 py-4 text-xs font-semibold uppercase tracking-[0.18em] shadow-sm hover:-translate-y-0.5 transition-all"
            >
              <span>Book Your Appointment</span>
              <ArrowRight className="w-4 h-4" />
            </a>
          </div>
        </RevealSection>
      </div>
    </section>
  );
}
