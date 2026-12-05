"use client";

import React from "react";
import { Award, Leaf, ShieldCheck, Sparkles } from "lucide-react";
import { RevealSection } from "./RevealSection";

const HIGHLIGHTS = [
  {
    icon: Award,
    title: "Trained Professionals",
    description:
      "Experienced stylists and skin specialists focused on precision and care.",
  },
  {
    icon: Leaf,
    title: "Curated Formulations",
    description:
      "Salon-grade hair and botanical skincare selected for lasting comfort.",
  },
  {
    icon: Sparkles,
    title: "Personalized Rituals",
    description:
      "Every session begins with a thoughtful consultation for your hair and skin.",
  },
  {
    icon: ShieldCheck,
    title: "Hygienic Sanctuary",
    description:
      "Sanitized tools, calm private suites, and punctual appointment scheduling.",
  },
];

export function TrustHighlights() {
  return (
    <section className="bg-white border-b border-[#E8DFD5] py-12 sm:py-14">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <RevealSection>
          <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-8">
            {HIGHLIGHTS.map((item) => (
              <div key={item.title} className="flex items-start gap-4">
                <div className="w-11 h-11 rounded-full bg-[#FAF7F2] border border-[#E8DFD5] flex items-center justify-center shrink-0 text-[#B87C76]">
                  <item.icon className="w-5 h-5" />
                </div>
                <div>
                  <h2 className="font-editorial text-lg font-semibold text-[#231F20]">
                    {item.title}
                  </h2>
                  <p className="text-xs sm:text-sm text-[#5F5753] mt-1 leading-relaxed">
                    {item.description}
                  </p>
                </div>
              </div>
            ))}
          </div>
        </RevealSection>
      </div>
    </section>
  );
}
