"use client";

import React, { useState } from "react";
import { ChevronLeft, ChevronRight, Quote, Star } from "lucide-react";
import { RevealSection } from "./RevealSection";

export interface TestimonialItem {
  name: string;
  service: string;
  quote: string;
  rating?: number;
}

interface TestimonialsSectionProps {
  testimonials: TestimonialItem[];
}

export function TestimonialsSection({
  testimonials,
}: TestimonialsSectionProps) {
  const [activeIndex, setActiveIndex] = useState(0);

  if (!testimonials || testimonials.length === 0) {
    return null;
  }

  const current = testimonials[activeIndex % testimonials.length];

  const handlePrev = () => {
    setActiveIndex(
      (prev) => (prev - 1 + testimonials.length) % testimonials.length
    );
  };

  const handleNext = () => {
    setActiveIndex((prev) => (prev + 1) % testimonials.length);
  };

  return (
    <section className="bg-[#FAF7F2] py-16 sm:py-24 border-b border-[#E8DFD5]">
      <div className="max-w-4xl mx-auto px-4 sm:px-6 lg:px-8">
        <RevealSection>
          <div className="text-center space-y-2 mb-10">
            <p className="text-[11px] uppercase tracking-[0.22em] text-[#8B645E] font-semibold">
              Client Experiences
            </p>
            <h2 className="font-editorial text-3xl sm:text-4xl font-medium text-[#231F20]">
              Words from Our Guests
            </h2>
          </div>

          <div className="rounded-md border border-[#E8DFD5] bg-white p-7 sm:p-12 text-center shadow-[0_14px_40px_-24px_rgba(35,31,32,0.12)]">
            <Quote className="w-7 h-7 text-[#DFC5C0] mx-auto mb-5" />

            {current.rating && (
              <div className="flex items-center justify-center gap-1 mb-4">
                {Array.from({ length: current.rating }).map((_, idx) => (
                  <Star
                    key={idx}
                    className="w-4 h-4 fill-[#C4A46C] text-[#C4A46C]"
                  />
                ))}
              </div>
            )}

            <blockquote className="font-editorial text-xl sm:text-2xl text-[#231F20] leading-relaxed max-w-2xl mx-auto">
              &ldquo;{current.quote}&rdquo;
            </blockquote>

            <div className="mt-6">
              <p className="text-sm font-semibold text-[#231F20]">
                {current.name}
              </p>
              <p className="text-xs text-[#6E6560] mt-0.5">{current.service}</p>
            </div>

            {/* Manual Carousel Controls */}
            {testimonials.length > 1 && (
              <div className="mt-8 flex items-center justify-center gap-4">
                <button
                  type="button"
                  onClick={handlePrev}
                  aria-label="Previous testimonial"
                  className="w-9 h-9 rounded-full border border-[#E8DFD5] bg-[#FAF7F2] flex items-center justify-center text-[#231F20] hover:border-[#B87C76] transition-colors"
                >
                  <ChevronLeft className="w-4 h-4" />
                </button>

                <div className="flex items-center gap-2">
                  {testimonials.map((_, idx) => (
                    <button
                      key={idx}
                      type="button"
                      onClick={() => setActiveIndex(idx)}
                      aria-label={`View testimonial ${idx + 1}`}
                      className={`h-2 rounded-full transition-all ${
                        idx === activeIndex
                          ? "w-6 bg-[#B87C76]"
                          : "w-2 bg-[#DFD5CA]"
                      }`}
                    />
                  ))}
                </div>

                <button
                  type="button"
                  onClick={handleNext}
                  aria-label="Next testimonial"
                  className="w-9 h-9 rounded-full border border-[#E8DFD5] bg-[#FAF7F2] flex items-center justify-center text-[#231F20] hover:border-[#B87C76] transition-colors"
                >
                  <ChevronRight className="w-4 h-4" />
                </button>
              </div>
            )}
          </div>
        </RevealSection>
      </div>
    </section>
  );
}
