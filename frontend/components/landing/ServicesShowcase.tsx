"use client";

import React, { useMemo, useState } from "react";
import {
  ArrowRight,
  Clock,
  Flower2,
  Scissors,
  Search,
  Sparkles,
} from "lucide-react";
import { RevealSection } from "./RevealSection";
import {
  BranchSummary,
  CatalogCategory,
  CatalogService,
  buildBookingUrl,
  formatInr,
} from "./types";

interface ServicesShowcaseProps {
  categories: CatalogCategory[];
  loading: boolean;
  activeBranch?: BranchSummary;
  onBookClick: (e: React.MouseEvent, targetUrl: string) => void;
}

function getCategoryVisual(categoryName?: string | null) {
  const lower = (categoryName || "").toLowerCase();
  if (lower.includes("bridal") || lower.includes("makeup") || lower.includes("nail")) {
    return {
      image: "/images/gallery-bridal.jpg",
      Icon: Sparkles,
    };
  }
  if (
    lower.includes("spa") ||
    lower.includes("skin") ||
    lower.includes("facial") ||
    lower.includes("wellness")
  ) {
    return {
      image: "/images/gallery-spa.jpg",
      Icon: Flower2,
    };
  }
  if (lower.includes("hair") || lower.includes("cut") || lower.includes("color")) {
    return {
      image: "/images/gallery-hair.jpg",
      Icon: Scissors,
    };
  }
  return {
    image: "/images/hero-salon.jpg",
    Icon: Sparkles,
  };
}

export function ServicesShowcase({
  categories,
  loading,
  activeBranch,
  onBookClick,
}: ServicesShowcaseProps) {
  const [selectedCategoryId, setSelectedCategoryId] = useState<string>("all");
  const [searchQuery, setSearchQuery] = useState("");
  const [showAll, setShowAll] = useState(false);

  const allServices = useMemo<CatalogService[]>(
    () => categories.flatMap((c) => c.services || []),
    [categories]
  );

  const filteredServices = useMemo(() => {
    let list =
      selectedCategoryId === "all"
        ? allServices
        : categories.find((c) => c.id === selectedCategoryId)?.services || [];

    if (searchQuery.trim()) {
      const q = searchQuery.trim().toLowerCase();
      list = list.filter(
        (svc) =>
          svc.name.toLowerCase().includes(q) ||
          (svc.description || "").toLowerCase().includes(q) ||
          (svc.category_name || "").toLowerCase().includes(q)
      );
    }
    return list;
  }, [allServices, categories, selectedCategoryId, searchQuery]);

  const visibleServices = showAll
    ? filteredServices
    : filteredServices.slice(0, 6);

  const viewAllHref = buildBookingUrl(activeBranch);

  return (
    <section id="services" className="bg-white py-16 sm:py-24 border-b border-[#E8DFD5]">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <RevealSection>
          {/* Section Header (Inspired by Reference 3) */}
          <div className="text-center max-w-2xl mx-auto space-y-3 mb-10">
            <div className="inline-flex items-center gap-2 text-[11px] uppercase tracking-[0.22em] text-[#5F5753] font-semibold">
              <span>Our</span>
              <span className="bg-[#F6DFD5] text-[#6F4E4A] px-2.5 py-0.5 rounded-sm">
                Services
              </span>
            </div>
            <h2 className="font-editorial text-3xl sm:text-5xl font-medium text-[#231F20]">
              Explore our beauty services
            </h2>
            <p className="text-sm sm:text-base text-[#5F5753]">
              Transparent pricing and treatment durations
              {activeBranch ? ` at ${activeBranch.name}` : ""}. Select any
              service to reserve your preferred time.
            </p>
          </div>

          {/* Filter Bar: Categories + Search */}
          <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 mb-10">
            <div className="flex items-center gap-2 overflow-x-auto no-scrollbar pb-1">
              <button
                type="button"
                onClick={() => setSelectedCategoryId("all")}
                className={`shrink-0 rounded-full px-4 py-2 text-xs font-medium border transition-colors ${
                  selectedCategoryId === "all"
                    ? "bg-[#231F20] text-white border-[#231F20]"
                    : "bg-[#FAF7F2] text-[#4C4441] border-[#E8DFD5] hover:border-[#B87C76]"
                }`}
              >
                All Services ({allServices.length})
              </button>
              {categories.map((cat) => (
                <button
                  key={cat.id}
                  type="button"
                  onClick={() => setSelectedCategoryId(cat.id)}
                  className={`shrink-0 rounded-full px-4 py-2 text-xs font-medium border transition-colors ${
                    selectedCategoryId === cat.id
                      ? "bg-[#231F20] text-white border-[#231F20]"
                      : "bg-[#FAF7F2] text-[#4C4441] border-[#E8DFD5] hover:border-[#B87C76]"
                  }`}
                >
                  {cat.name}
                </button>
              ))}
            </div>

            <div className="relative w-full md:w-64 shrink-0">
              <Search className="w-4 h-4 text-[#8A7E78] absolute left-3.5 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search treatments..."
                aria-label="Search salon services"
                className="w-full rounded-full border border-[#E8DFD5] bg-[#FAF7F2] pl-9 pr-4 py-2 text-xs sm:text-sm text-[#231F20] placeholder:text-[#8A7E78] focus:outline-none focus:border-[#B87C76]"
              />
            </div>
          </div>

          {/* Service Cards Grid (Inspired by Reference 3) */}
          {loading ? (
            <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-6">
              {[1, 2, 3].map((item) => (
                <div
                  key={item}
                  className="h-96 rounded-md border border-[#E8DFD5] bg-[#FAF7F2] animate-pulse"
                />
              ))}
            </div>
          ) : visibleServices.length === 0 ? (
            <div className="rounded-md border border-[#E8DFD5] bg-[#FAF7F2] p-12 text-center space-y-3">
              <p className="font-editorial text-2xl text-[#231F20]">
                No treatments match your filter
              </p>
              <button
                type="button"
                onClick={() => {
                  setSelectedCategoryId("all");
                  setSearchQuery("");
                }}
                className="text-xs font-semibold uppercase tracking-widest text-[#B87C76] underline underline-offset-4"
              >
                Show All Services
              </button>
            </div>
          ) : (
            <>
              <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-7">
                {visibleServices.map((svc, idx) => {
                  const visual = getCategoryVisual(svc.category_name);
                  const Icon = visual.Icon;
                  const bookUrl = buildBookingUrl(activeBranch, {
                    serviceId: svc.id,
                  });
                  const isFeaturedCard = idx % 3 === 1;

                  return (
                    <article
                      key={svc.id}
                      className={`group rounded-md border transition-all duration-300 flex flex-col justify-between p-5 hover:shadow-[0_18px_40px_-20px_rgba(35,31,32,0.18)] ${
                        isFeaturedCard
                          ? "bg-[#FDF1EC] border-[#EED6CC]"
                          : "bg-white border-[#E8DFD5]"
                      }`}
                    >
                      <div>
                        {/* Image + Overlapping Circular Icon Badge */}
                        <div className="relative mb-9">
                          <div className="aspect-[16/10] overflow-hidden rounded-sm bg-[#EFE6DC]">
                            <img
                              src={visual.image}
                              alt={`${svc.name} treatment at Salon360`}
                              loading="lazy"
                              className="w-full h-full object-cover transition-transform duration-500 group-hover:scale-105"
                            />
                          </div>
                          <div className="absolute -bottom-6 left-1/2 -translate-x-1/2 w-12 h-12 rounded-full bg-white border border-[#EED6CC] shadow-sm flex items-center justify-center text-[#B87C76]">
                            <Icon className="w-5 h-5" />
                          </div>
                        </div>

                        <div className="text-center px-2 space-y-2">
                          <h3 className="font-editorial text-2xl font-medium text-[#231F20]">
                            {svc.name}
                          </h3>
                          <p className="text-xs sm:text-sm text-[#5F5753] line-clamp-2 leading-relaxed">
                            {svc.description ||
                              `${svc.category_name || "Signature"} ritual tailored by our salon specialists.`}
                          </p>
                        </div>
                      </div>

                      {/* Price, Duration & Book Now */}
                      <div className="pt-5 mt-5 border-t border-[#E8DFD5]/80 flex flex-wrap items-center justify-between gap-2.5">
                        <div className="flex items-center gap-3">
                          <span className="text-base font-semibold text-[#231F20]">
                            {formatInr(svc.base_price)}
                          </span>
                          <span className="inline-flex items-center gap-1 text-xs text-[#6E6560]">
                            <Clock className="w-3.5 h-3.5 text-[#B87C76]" />
                            {svc.duration_min} min
                          </span>
                        </div>

                        <a
                          href={bookUrl}
                          onClick={(e) => onBookClick(e, bookUrl)}
                          className="inline-flex items-center gap-1.5 rounded-full border border-[#E8DFD5] bg-white px-3.5 py-1.5 text-xs font-semibold uppercase tracking-[0.1em] text-[#231F20] hover:border-[#B87C76] hover:text-[#B87C76] transition-colors shrink-0"
                        >
                          <span>Book Now</span>
                          <ArrowRight className="w-3.5 h-3.5" />
                        </a>
                      </div>
                    </article>
                  );
                })}
              </div>

              {/* View All / Toggle */}
              <div className="mt-10 flex flex-wrap items-center justify-center gap-4">
                {filteredServices.length > 6 && (
                  <button
                    type="button"
                    onClick={() => setShowAll((prev) => !prev)}
                    className="rounded-sm border border-[#231F20] px-6 py-2.5 text-xs font-semibold uppercase tracking-[0.14em] text-[#231F20] hover:bg-[#231F20] hover:text-white transition-colors"
                  >
                    {showAll
                      ? "Show Fewer Services"
                      : `View All ${filteredServices.length} Services`}
                  </button>
                )}
                <a
                  href={viewAllHref}
                  onClick={(e) => onBookClick(e, viewAllHref)}
                  className="text-xs font-semibold uppercase tracking-[0.14em] text-[#B87C76] underline underline-offset-4 hover:text-[#231F20]"
                >
                  Open Full Booking Menu &rarr;
                </a>
              </div>
            </>
          )}
        </RevealSection>
      </div>
    </section>
  );
}
