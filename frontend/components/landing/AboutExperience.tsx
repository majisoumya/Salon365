"use client";

import React from "react";
import { ArrowRight } from "lucide-react";
import { RevealSection } from "./RevealSection";

interface AboutExperienceProps {
  salonName: string;
  bookingHref: string;
  onBookClick: (e: React.MouseEvent, targetUrl: string) => void;
}

export function AboutExperience({
  salonName,
  bookingHref,
  onBookClick,
}: AboutExperienceProps) {
  return (
    <section
      id="about"
      className="bg-[#FAF7F2] py-16 sm:py-24 border-b border-[#E8DFD5]"
    >
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <RevealSection>
          <div className="grid lg:grid-cols-12 gap-10 lg:gap-14 items-center">
            {/* Editorial Two-Photo Composition */}
            <div className="lg:col-span-6 grid grid-cols-12 gap-4 items-end">
              <div className="col-span-7 aspect-[4/5] overflow-hidden rounded-sm bg-[#EFE6DC] shadow-sm">
                <img
                  src="/images/gallery-spa.jpg"
                  alt={`${salonName} calm botanical treatment suite`}
                  loading="lazy"
                  className="w-full h-full object-cover hover:scale-105 transition-transform duration-700"
                />
              </div>
              <div className="col-span-5 aspect-[3/4] overflow-hidden rounded-sm bg-[#EFE6DC] shadow-sm">
                <img
                  src="/images/gallery-bridal.jpg"
                  alt={`${salonName} bridal and beauty styling artistry`}
                  loading="lazy"
                  className="w-full h-full object-cover hover:scale-105 transition-transform duration-700"
                />
              </div>
            </div>

            {/* Brand Story Copy (Inspired by Reference 2 "Beyond Beauty") */}
            <div className="lg:col-span-6 space-y-6">
              <p className="text-[11px] uppercase tracking-[0.22em] text-[#8B645E] font-semibold">
                Beyond Beauty
              </p>
              <h2 className="font-editorial text-3xl sm:text-5xl font-medium leading-[1.12] text-[#231F20]">
                Care that feels as good as it looks.
              </h2>
              <p className="text-sm sm:text-base text-[#5F5753] leading-relaxed">
                At {salonName}, we believe beauty should feel calm, unhurried,
                and deeply personal. From the moment you step into our sunlit
                studio, every detail — from unhurried consultations to
                botanical formulations — is designed to restore your confidence.
              </p>
              <p className="text-sm sm:text-base text-[#5F5753] leading-relaxed">
                Whether you are visiting for a quick refresh, dimensional hair
                colour, or a bespoke bridal ritual, our online reservation system
                keeps your visit punctual with zero reception waiting.
              </p>

              <div className="pt-2">
                <a
                  href={bookingHref}
                  onClick={(e) => onBookClick(e, bookingHref)}
                  className="inline-flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.18em] text-[#231F20] border-b border-[#C4A46C] pb-1.5 hover:text-[#B87C76] transition-colors"
                >
                  <span>Reserve Your Visit</span>
                  <ArrowRight className="w-3.5 h-3.5" />
                </a>
              </div>
            </div>
          </div>
        </RevealSection>
      </div>
    </section>
  );
}
