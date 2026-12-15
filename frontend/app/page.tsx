"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { useCustomerAuth } from "@/lib/customer-auth-context";
import { findNearestBranch } from "@/lib/nearest-branch";
import {
  fetchPublicBranchesCached,
  fetchPublicCatalogCached,
  fetchPublicOffersCached,
  fetchPublicStaffCached,
} from "@/lib/public-data-cache";
import { LandingNavbar } from "@/components/landing/LandingNavbar";
import { HeroSection } from "@/components/landing/HeroSection";
import { TrustHighlights } from "@/components/landing/TrustHighlights";
import { ServicesShowcase } from "@/components/landing/ServicesShowcase";
import { AboutExperience } from "@/components/landing/AboutExperience";
import { ExpertsSection } from "@/components/landing/ExpertsSection";
import { SpecialOffersSection } from "@/components/landing/SpecialOffersSection";
import {
  TestimonialsSection,
  TestimonialItem,
} from "@/components/landing/TestimonialsSection";
import { BookingCtaSection } from "@/components/landing/BookingCtaSection";
import { ContactFooter } from "@/components/landing/ContactFooter";
import {
  BranchSummary,
  CatalogCategory,
  LandingOffer,
  StaffProfile,
  buildBookingUrl,
} from "@/components/landing/types";

const SALON_BRAND_NAME = "Salon360";

const APPROVED_TESTIMONIALS: TestimonialItem[] = [
  {
    name: "Ananya V.",
    service: "Hair Artistry & Gloss",
    rating: 5,
    quote:
      "Calm atmosphere, thoughtful consultation, and effortless online booking. My hair felt softer than ever.",
  },
  {
    name: "Meera K.",
    service: "Botanical Skin Ritual",
    rating: 5,
    quote:
      "Spotless private suites and zero waiting at reception. Everything felt unhurried and deeply restorative.",
  },
  {
    name: "Riya M.",
    service: "Bridal Styling",
    rating: 5,
    quote:
      "From trial to the wedding morning, the team listened carefully and delivered a timeless, natural finish.",
  },
];

export default function CustomerLandingPage() {
  const router = useRouter();
  const { customer, openAuthModal } = useCustomerAuth();

  const [branches, setBranches] = useState<BranchSummary[]>([]);
  const [selectedBranchId, setSelectedBranchId] = useState<string>("");
  const [nearestBranchId, setNearestBranchId] = useState<string>("");
  const [locatingBranch, setLocatingBranch] = useState(false);
  const [categories, setCategories] = useState<CatalogCategory[]>([]);
  const [staff, setStaff] = useState<StaffProfile[]>([]);
  const [offers, setOffers] = useState<LandingOffer[]>([]);
  const [loadingCatalog, setLoadingCatalog] = useState(true);
  const geoAttemptedRef = useRef(false);

  const handleSelectBranch = useCallback((branchId: string) => {
    setSelectedBranchId(branchId);
    try {
      sessionStorage.setItem("s360_manual_branch_id", branchId);
    } catch {
      // ignore storage errors
    }
  }, []);

  const detectNearestBranch = useCallback(
    (branchList: BranchSummary[], forceSelect = false) => {
      if (
        branchList.length <= 1 ||
        typeof window === "undefined" ||
        !("geolocation" in navigator)
      ) {
        return;
      }
      setLocatingBranch(true);
      navigator.geolocation.getCurrentPosition(
        async (pos) => {
          try {
            const match = await findNearestBranch(branchList, {
              lat: pos.coords.latitude,
              lng: pos.coords.longitude,
            });
            if (match?.branch) {
              setNearestBranchId(match.branch.id);
              const manualId = (() => {
                try {
                  return sessionStorage.getItem("s360_manual_branch_id");
                } catch {
                  return null;
                }
              })();
              if (forceSelect || !manualId) {
                setSelectedBranchId(match.branch.id);
                if (forceSelect) {
                  try {
                    sessionStorage.removeItem("s360_manual_branch_id");
                  } catch {
                    // ignore
                  }
                }
              }
            }
          } finally {
            setLocatingBranch(false);
          }
        },
        () => {
          setLocatingBranch(false);
        },
        { enableHighAccuracy: false, timeout: 8000, maximumAge: 300000 }
      );
    },
    []
  );

  useEffect(() => {
    let active = true;
    fetchPublicBranchesCached()
      .then((list: BranchSummary[]) => {
        if (!active) return;
        const safeList = Array.isArray(list) ? list : [];
        setBranches(safeList);
        if (safeList.length > 0) {
          let manualId: string | null = null;
          try {
            manualId = sessionStorage.getItem("s360_manual_branch_id");
          } catch {
            manualId = null;
          }
          const validManual = manualId && safeList.some((b) => b.id === manualId);
          if (validManual && manualId) {
            setSelectedBranchId(manualId);
          } else if (!selectedBranchId) {
            setSelectedBranchId(safeList[0].id);
          }
          if (!geoAttemptedRef.current && safeList.length > 1) {
            geoAttemptedRef.current = true;
            detectNearestBranch(safeList, false);
          }
        }
      })
      .catch(() => {
        if (active) setLoadingCatalog(false);
      });
    return () => {
      active = false;
    };
  }, [detectNearestBranch, selectedBranchId]);

  useEffect(() => {
    if (!selectedBranchId) return;
    let active = true;
    setLoadingCatalog(true);

    Promise.all([
      fetchPublicCatalogCached(selectedBranchId).catch(() => ({
        categories: [],
      })),
      fetchPublicStaffCached(selectedBranchId).catch(() => []),
      fetchPublicOffersCached(selectedBranchId).catch(() => []),
    ]).then(([catalog, staffList, offerList]) => {
      if (!active) return;
      setCategories(Array.isArray(catalog?.categories) ? catalog.categories : []);
      setStaff(Array.isArray(staffList) ? staffList : []);
      setOffers(Array.isArray(offerList) ? offerList : []);
      setLoadingCatalog(false);
    });

    return () => {
      active = false;
    };
  }, [selectedBranchId]);

  const activeBranch = useMemo(
    () => branches.find((b) => b.id === selectedBranchId) || branches[0],
    [branches, selectedBranchId]
  );

  const totalServiceCount = useMemo(
    () =>
      categories.reduce(
        (sum, cat) => sum + (cat.services ? cat.services.length : 0),
        0
      ),
    [categories]
  );

  const bookingHref = useMemo(
    () => buildBookingUrl(activeBranch),
    [activeBranch]
  );

  const handleBookClick = (e: React.MouseEvent, targetUrl: string) => {
    e.preventDefault();
    if (!customer) {
      openAuthModal("login", targetUrl);
      return;
    }
    router.push(targetUrl);
  };

  return (
    <div className="min-h-screen flex flex-col bg-[#FAF7F2] text-[#231F20]">
      <LandingNavbar
        salonName={SALON_BRAND_NAME}
        branches={branches}
        selectedBranchId={selectedBranchId}
        nearestBranchId={nearestBranchId}
        locatingBranch={locatingBranch}
        onSelectBranch={handleSelectBranch}
        onDetectNearestBranch={() => detectNearestBranch(branches, true)}
        hasExperts={staff.length > 0}
        bookingHref={bookingHref}
        onBookClick={handleBookClick}
        customerName={customer?.full_name}
        walletBalance={customer?.wallet_balance}
        onOpenAuth={() => openAuthModal("login")}
      />

      <main className="flex-1">
        <HeroSection
          salonName={SALON_BRAND_NAME}
          activeBranch={activeBranch}
          serviceCount={totalServiceCount}
          bookingHref={bookingHref}
          onBookClick={handleBookClick}
        />

        <TrustHighlights />

        <ServicesShowcase
          categories={categories}
          loading={loadingCatalog}
          activeBranch={activeBranch}
          onBookClick={handleBookClick}
        />

        <AboutExperience
          salonName={SALON_BRAND_NAME}
          bookingHref={bookingHref}
          onBookClick={handleBookClick}
        />

        <ExpertsSection
          staff={staff}
          activeBranch={activeBranch}
          onBookClick={handleBookClick}
        />

        <SpecialOffersSection
          offers={offers}
          activeBranch={activeBranch}
          onBookClick={handleBookClick}
        />

        <TestimonialsSection testimonials={APPROVED_TESTIMONIALS} />

        <BookingCtaSection
          bookingHref={bookingHref}
          onBookClick={handleBookClick}
        />
      </main>

      <ContactFooter
        salonName={SALON_BRAND_NAME}
        branches={branches}
        activeBranch={activeBranch}
        onSelectBranch={handleSelectBranch}
        bookingHref={bookingHref}
        onBookClick={handleBookClick}
        hasExperts={staff.length > 0}
      />
    </div>
  );
}
