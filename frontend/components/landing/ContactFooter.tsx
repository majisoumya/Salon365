"use client";

import React from "react";
import Link from "next/link";
import { Clock, MapPin, Phone } from "lucide-react";
import { RevealSection } from "./RevealSection";
import { BranchSummary } from "./types";

interface ContactFooterProps {
  salonName: string;
  branches: BranchSummary[];
  activeBranch?: BranchSummary;
  onSelectBranch: (id: string) => void;
  bookingHref: string;
  onBookClick: (e: React.MouseEvent, targetUrl: string) => void;
  hasExperts: boolean;
}

export function ContactFooter({
  salonName,
  branches,
  activeBranch,
  onSelectBranch,
  bookingHref,
  onBookClick,
  hasExperts,
}: ContactFooterProps) {
  return (
    <>
      {/* Contact & Location Section */}
      <section
        id="contact"
        className="bg-white py-16 sm:py-20 border-b border-[#E8DFD5]"
      >
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <RevealSection>
            <div className="grid lg:grid-cols-12 gap-10 items-start">
              <div className="lg:col-span-5 space-y-4">
                <p className="text-[11px] uppercase tracking-[0.22em] text-[#8B645E] font-semibold">
                  Visit Us
                </p>
                <h2 className="font-editorial text-3xl sm:text-4xl font-medium text-[#231F20]">
                  Studio Locations &amp; Hours
                </h2>
                <p className="text-sm text-[#5F5753] leading-relaxed">
                  Select a studio below or call our reception desk for bespoke
                  bridal and group inquiries.
                </p>

                <div className="pt-2 space-y-3 text-sm text-[#4C4441]">
                  {activeBranch?.address && (
                    <div className="flex items-start gap-3">
                      <MapPin className="w-4 h-4 text-[#B87C76] shrink-0 mt-1" />
                      <span>
                        {activeBranch.address}
                        {activeBranch.city ? `, ${activeBranch.city}` : ""}
                      </span>
                    </div>
                  )}
                  {activeBranch?.phone && (
                    <div className="flex items-center gap-3">
                      <Phone className="w-4 h-4 text-[#B87C76] shrink-0" />
                      <a
                        href={`tel:${activeBranch.phone}`}
                        className="hover:text-[#B87C76] transition-colors"
                      >
                        {activeBranch.phone}
                      </a>
                    </div>
                  )}
                  <div className="flex items-center gap-3">
                    <Clock className="w-4 h-4 text-[#B87C76] shrink-0" />
                    <span>Open Daily &bull; Check live slot hours online</span>
                  </div>
                </div>
              </div>

              <div className="lg:col-span-7 grid sm:grid-cols-2 gap-4">
                {branches.length === 0 ? (
                  <div className="sm:col-span-2 rounded-md border border-[#E8DFD5] bg-[#FAF7F2] p-6 text-sm text-[#5F5753]">
                    Studio location details are loaded automatically from your
                    active Salon360 branch configuration.
                  </div>
                ) : (
                  branches.map((branch) => {
                    const selected = branch.id === activeBranch?.id;
                    const mapsUrl = `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(
                      `${branch.name} ${branch.address} ${branch.city}`
                    )}`;

                    return (
                      <div
                        key={branch.id}
                        onClick={() => onSelectBranch(branch.id)}
                        className={`rounded-md border p-5 cursor-pointer transition-all ${
                          selected
                            ? "border-[#B87C76] bg-[#FDF1EC]/60"
                            : "border-[#E8DFD5] bg-[#FAF7F2] hover:border-[#C4A46C]"
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2 mb-2">
                          <h3 className="font-editorial text-xl font-medium text-[#231F20]">
                            {branch.name}
                          </h3>
                          {selected && (
                            <span className="text-[10px] uppercase tracking-wider font-semibold text-[#8B645E]">
                              Selected
                            </span>
                          )}
                        </div>
                        <p className="text-xs text-[#5F5753] leading-relaxed">
                          {branch.address}, {branch.city}
                        </p>
                        {branch.phone && (
                          <p className="text-xs font-medium text-[#231F20] mt-2">
                            {branch.phone}
                          </p>
                        )}
                        <div className="mt-4 pt-3 border-t border-[#E8DFD5]/80 flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider">
                          <a
                            href={mapsUrl}
                            target="_blank"
                            rel="noreferrer"
                            onClick={(e) => e.stopPropagation()}
                            className="text-[#6E6560] hover:text-[#231F20]"
                          >
                            View on Map &rarr;
                          </a>
                          <a
                            href={bookingHref}
                            onClick={(e) => {
                              e.stopPropagation();
                              onBookClick(e, bookingHref);
                            }}
                            className="text-[#8B645E] hover:text-[#231F20]"
                          >
                            Book Here
                          </a>
                        </div>
                      </div>
                    );
                  })
                )}
              </div>
            </div>
          </RevealSection>
        </div>
      </section>

      {/* Clean Luxury Footer */}
      <footer className="bg-[#FAF7F2] py-12 pb-24 sm:pb-12">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-8 pb-10 border-b border-[#E8DFD5]">
            <div className="space-y-3">
              <p className="font-editorial text-2xl font-medium text-[#231F20]">
                {salonName}
              </p>
              <p className="text-xs text-[#5F5753] leading-relaxed">
                A serene destination for bespoke hair artistry, botanical skin
                rituals, and timeless bridal care.
              </p>
            </div>

            <div>
              <p className="text-[11px] uppercase tracking-[0.2em] font-semibold text-[#231F20] mb-3">
                Navigation
              </p>
              <ul className="space-y-2 text-xs text-[#5F5753]">
                <li>
                  <a href="#home" className="hover:text-[#231F20]">
                    Home
                  </a>
                </li>
                <li>
                  <a href="#services" className="hover:text-[#231F20]">
                    Services
                  </a>
                </li>
                <li>
                  <a href="#about" className="hover:text-[#231F20]">
                    About
                  </a>
                </li>
                {hasExperts && (
                  <li>
                    <a href="#experts" className="hover:text-[#231F20]">
                      Our Experts
                    </a>
                  </li>
                )}
              </ul>
            </div>

            <div>
              <p className="text-[11px] uppercase tracking-[0.2em] font-semibold text-[#231F20] mb-3">
                Guest Services
              </p>
              <ul className="space-y-2 text-xs text-[#5F5753]">
                <li>
                  <a
                    href={bookingHref}
                    onClick={(e) => onBookClick(e, bookingHref)}
                    className="hover:text-[#231F20]"
                  >
                    Book Appointment
                  </a>
                </li>
                <li>
                  <Link href="/account" className="hover:text-[#231F20]">
                    My Bookings &amp; Wallet
                  </Link>
                </li>
                <li>
                  <a href="#contact" className="hover:text-[#231F20]">
                    Studio Locations
                  </a>
                </li>
              </ul>
            </div>

            <div>
              <p className="text-[11px] uppercase tracking-[0.2em] font-semibold text-[#231F20] mb-3">
                Contact
              </p>
              <div className="space-y-2 text-xs text-[#5F5753]">
                {activeBranch?.address && (
                  <p>
                    {activeBranch.address}, {activeBranch.city}
                  </p>
                )}
                {activeBranch?.phone && <p>{activeBranch.phone}</p>}
              </div>
            </div>
          </div>

          <div className="pt-6 flex flex-col sm:flex-row items-center justify-between gap-3 text-xs text-[#7A6F6A]">
            <p>
              &copy; {new Date().getFullYear()} {salonName}. All rights reserved.
            </p>
            <p>Quiet Luxury Salon Experience</p>
          </div>
        </div>
      </footer>

      {/* Mobile Sticky Booking Bar */}
      <div className="sm:hidden fixed bottom-0 inset-x-0 z-40 bg-[#FAF7F2]/95 backdrop-blur-md border-t border-[#E8DFD5] px-4 py-3">
        <a
          href={bookingHref}
          onClick={(e) => onBookClick(e, bookingHref)}
          className="block w-full text-center rounded-sm bg-[#231F20] text-white py-3 text-xs font-semibold uppercase tracking-[0.16em]"
        >
          Book Your Appointment
        </a>
      </div>
    </>
  );
}
