"use client";

import React from "react";
import { ArrowRight, Tag } from "lucide-react";
import { RevealSection } from "./RevealSection";
import { BranchSummary, LandingOffer, buildBookingUrl } from "./types";

interface SpecialOffersSectionProps {
  offers: LandingOffer[];
  activeBranch?: BranchSummary;
  onBookClick: (e: React.MouseEvent, targetUrl: string) => void;
}

export function SpecialOffersSection({
  offers,
  activeBranch,
  onBookClick,
}: SpecialOffersSectionProps) {
  // Remain cleanly hidden unless real active offers exist
  if (!offers || offers.length === 0) {
    return null;
  }

  return (
    <section className="bg-[#FAF7F2] py-16 sm:py-20 border-b border-[#E8DFD5]">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <RevealSection>
          <div className="text-center max-w-xl mx-auto space-y-2 mb-10">
            <p className="text-[11px] uppercase tracking-[0.22em] text-[#8B645E] font-semibold">
              Exclusive Privileges
            </p>
            <h2 className="font-editorial text-3xl sm:text-4xl font-medium text-[#231F20]">
              Active Salon Offers
            </h2>
          </div>

          <div className="grid md:grid-cols-2 lg:grid-cols-3 gap-6">
            {offers.map((offer) => {
              const promoUrl = buildBookingUrl(activeBranch, {
                promo: offer.code,
              });
              return (
                <div
                  key={offer.id}
                  className="rounded-md border border-[#EED6CC] bg-white p-6 flex flex-col justify-between shadow-sm"
                >
                  <div className="space-y-3">
                    <div className="flex items-center justify-between gap-2">
                      <span className="inline-flex items-center gap-1.5 rounded-full bg-[#F8ECE8] text-[#7B5955] px-3 py-1 text-[11px] font-semibold">
                        <Tag className="w-3 h-3" />
                        {offer.badgeText}
                      </span>
                      <span className="font-mono text-xs font-semibold text-[#5F5753]">
                        {offer.code}
                      </span>
                    </div>

                    <h3 className="font-editorial text-2xl font-medium text-[#231F20]">
                      {offer.title}
                    </h3>
                    {offer.description && (
                      <p className="text-xs sm:text-sm text-[#5F5753] leading-relaxed">
                        {offer.description}
                      </p>
                    )}
                  </div>

                  <div className="pt-5 mt-5 border-t border-[#E8DFD5]">
                    <a
                      href={promoUrl}
                      onClick={(e) => onBookClick(e, promoUrl)}
                      className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-[0.14em] text-[#231F20] hover:text-[#B87C76]"
                    >
                      <span>Apply Offer &amp; Book</span>
                      <ArrowRight className="w-3.5 h-3.5" />
                    </a>
                  </div>
                </div>
              );
            })}
          </div>
        </RevealSection>
      </div>
    </section>
  );
}
