"use client";

import React from "react";
import { ArrowRight } from "lucide-react";
import { RevealSection } from "./RevealSection";
import { BranchSummary, StaffProfile, buildBookingUrl } from "./types";

interface ExpertsSectionProps {
  staff: StaffProfile[];
  activeBranch?: BranchSummary;
  onBookClick: (e: React.MouseEvent, targetUrl: string) => void;
}

export function ExpertsSection({
  staff,
  activeBranch,
  onBookClick,
}: ExpertsSectionProps) {
  // Do not invent or render fabricated profiles when real staff data is unavailable
  if (!staff || staff.length === 0) {
    return null;
  }

  const bookingHref = buildBookingUrl(activeBranch);

  return (
    <section
      id="experts"
      className="bg-white py-16 sm:py-24 border-b border-[#E8DFD5]"
    >
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <RevealSection>
          <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4 mb-12">
            <div className="space-y-2">
              <p className="text-[11px] uppercase tracking-[0.22em] text-[#8B645E] font-semibold">
                Meet Our Stylists
              </p>
              <h2 className="font-editorial text-3xl sm:text-4xl font-medium text-[#231F20]">
                The Artists Behind Your Look
              </h2>
            </div>

            <a
              href={bookingHref}
              onClick={(e) => onBookClick(e, bookingHref)}
              className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-[0.16em] text-[#5F5753] hover:text-[#231F20] transition-colors"
            >
              <span>Book Any Specialist</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </a>
          </div>

          {/* Circular Portrait Cards (Inspired by Reference 2) */}
          <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-5 sm:gap-6">
            {staff.map((member) => (
              <div
                key={member.staff_id}
                className="group rounded-md border border-[#EFE6DC] bg-[#FAF7F2]/70 p-5 sm:p-6 text-center transition-all duration-300 hover:bg-white hover:border-[#DFC5C0] hover:shadow-[0_14px_30px_-18px_rgba(35,31,32,0.16)] flex flex-col justify-between"
              >
                <div>
                  <div className="w-24 h-24 sm:w-28 sm:h-28 rounded-full mx-auto mb-4 overflow-hidden border-2 border-white shadow-sm bg-[#EFE6DC] flex items-center justify-center">
                    {member.photo_url ? (
                      <img
                        src={member.photo_url}
                        alt={`${member.display_name} — ${member.designation || "Salon Specialist"}`}
                        loading="lazy"
                        className="w-full h-full object-cover transition-transform duration-500 group-hover:scale-105"
                      />
                    ) : (
                      <span className="font-editorial text-3xl font-medium text-[#7B5955]">
                        {member.display_name.charAt(0)}
                      </span>
                    )}
                  </div>

                  <h3 className="text-sm font-semibold uppercase tracking-[0.1em] text-[#231F20]">
                    {member.display_name}
                  </h3>
                  <p className="text-xs text-[#6E6560] mt-1">
                    {member.designation || "Salon Specialist"}
                  </p>
                </div>

                <div className="pt-4 mt-4 border-t border-[#E8DFD5]/80">
                  <a
                    href={bookingHref}
                    onClick={(e) => onBookClick(e, bookingHref)}
                    className="inline-flex items-center justify-center gap-1 text-[11px] font-semibold uppercase tracking-[0.14em] text-[#8B645E] hover:text-[#231F20] transition-colors"
                  >
                    <span>Book Appointment</span>
                    <ArrowRight className="w-3 h-3" />
                  </a>
                </div>
              </div>
            ))}
          </div>
        </RevealSection>
      </div>
    </section>
  );
}
