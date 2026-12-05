"use client";

import React, { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  ArrowRight,
  Calendar,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  Heart,
  MapPin,
  Menu,
  Phone,
  Scissors,
  Search,
  ShieldCheck,
  Sparkles,
  Star,
  Tag,
  User,
  UserCheck,
  Wallet,
  X,
} from "lucide-react";
import { CustomerCoupon, useCustomerAuth } from "@/lib/customer-auth-context";
import {
  fetchPublicBranchesCached,
  fetchPublicCatalogCached,
  fetchPublicStaffCached,
} from "@/lib/public-data-cache";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || "/api/v1";

interface PublicBranch {
  id: string;
  name: string;
  code: string;
  address: string;
  city: string;
  phone: string;
  timezone: string;
  public_slug?: string | null;
}

interface CatalogService {
  service_id: string;
  name: string;
  description?: string | null;
  category_id: string;
  category_name: string;
  duration_min: number;
  price: string;
  advance_type?: string;
  advance_value?: string;
}

interface CatalogCategory {
  id: string;
  name: string;
  description?: string | null;
}

interface PublicStaff {
  staff_id: string;
  display_name: string;
  designation: string;
  photo_url?: string | null;
}

const GALLERY_ITEMS = [
  {
    src: "/images/hero-salon.jpg",
    title: "The Sunlit Flagship Lounge",
    subtitle: "Warm travertine stonework, arched backlit mirrors, and private styling suites.",
    badge: "Salon Interior",
    shortLabel: "Lounge",
  },
  {
    src: "/images/gallery-hair.jpg",
    title: "Signature Cuts & Gloss Blowdry",
    subtitle: "Precision shaping, dimensional balayage, and bond-repairing finishes.",
    badge: "Hair Artistry",
    shortLabel: "Hair",
  },
  {
    src: "/images/gallery-spa.jpg",
    title: "Botanical Skin & Scalp Rituals",
    subtitle: "Restorative facial therapy, aroma steam, and cold-pressed serums.",
    badge: "Spa & Skin",
    shortLabel: "Spa",
  },
  {
    src: "/images/gallery-bridal.jpg",
    title: "Bridal Suite & Nail Atelier",
    subtitle: "Quiet champagne seating for bridal trials, editorial makeup, and gel artistry.",
    badge: "Bridal & Nails",
    shortLabel: "Bridal",
  },
];

const CUSTOMER_REVIEWS = [
  {
    name: "Ananya Verma",
    service: "Signature Haircut & Gloss Blowdry",
    categoryTag: "Hair",
    rating: 5,
    dateLabel: "2 weeks ago",
    quote:
      "Booked my afternoon appointment on my phone in under a minute. Zero wait time when I arrived, and my stylist matched the exact volume and layered shape I wanted.",
  },
  {
    name: "Meera Nair",
    service: "Botanical Hydra-Glow Facial",
    categoryTag: "Spa & Skin",
    rating: 5,
    dateLabel: "1 month ago",
    quote:
      "The treatment rooms feel genuinely serene—quiet linen beds, warm eucalyptus steam, and no pushy upsells. My skin felt calm and luminous for days.",
  },
  {
    name: "Riya Kapoor",
    service: "Bridal Trial & Colour Consultation",
    categoryTag: "Bridal",
    rating: 5,
    dateLabel: "3 weeks ago",
    quote:
      "Loved seeing transparent pricing upfront and locking my stylist slot right away. Everything ran smoothly from WhatsApp reminder to checkout.",
  },
  {
    name: "Kabir Malhotra",
    service: "Precision Cut & Scalp Therapy",
    categoryTag: "Hair",
    rating: 5,
    dateLabel: "1 month ago",
    quote:
      "Spotless studio and punctual scheduling. Rescheduling by 2 hours was effortless with credit carried forward automatically—best salon experience in the city.",
  },
];

const EXPERIENCE_STEPS = [
  {
    step: "01",
    title: "Pick Your Ritual",
    desc: "Browse live studio prices, durations, and curated treatments tailored to your hair or skin goals.",
    icon: Scissors,
  },
  {
    step: "02",
    title: "Lock Your Stylist Slot",
    desc: "Choose your favourite specialist or First Available with an instant 8-minute conflict-free slot hold.",
    icon: Calendar,
  },
  {
    step: "03",
    title: "Wallet Perks & Reminders",
    desc: "Redeem salon wallet credits or coupons at checkout and receive live WhatsApp & calendar updates.",
    icon: Sparkles,
  },
];

type QuickFilterMode = "all" | "quick" | "value" | "signature";

export default function CustomerLandingPage() {
  const { customer, openAuthModal, getAuthHeaders } = useCustomerAuth();
  const [branches, setBranches] = useState<PublicBranch[]>([]);
  const [selectedBranchId, setSelectedBranchId] = useState<string>("");
  const [categories, setCategories] = useState<CatalogCategory[]>([]);
  const [services, setServices] = useState<CatalogService[]>([]);
  const [staffMembers, setStaffMembers] = useState<PublicStaff[]>([]);
  const [customerCoupons, setCustomerCoupons] = useState<CustomerCoupon[]>([]);
  const [selectedCategoryId, setSelectedCategoryId] = useState<string>("all");
  const [quickFilter, setQuickFilter] = useState<QuickFilterMode>("all");
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [showAllServicesMobile, setShowAllServicesMobile] = useState<boolean>(false);
  const [quickReserveServiceId, setQuickReserveServiceId] = useState<string>("");

  // Interactive visual states
  const [mobileMenuOpen, setMobileMenuOpen] = useState<boolean>(false);
  const [activeHeroImageIdx, setActiveHeroImageIdx] = useState<number>(0);
  const [galleryFilter, setGalleryFilter] = useState<string>("All");
  const [lightboxIdx, setLightboxIdx] = useState<number | null>(null);
  const [reviewFilter, setReviewFilter] = useState<string>("All");

  const [isLoadingBranches, setIsLoadingBranches] = useState<boolean>(true);
  const [isLoadingCatalog, setIsLoadingCatalog] = useState<boolean>(false);
  const [catalogError, setCatalogError] = useState<string | null>(null);

  useEffect(() => {
    if (!customer) {
      setCustomerCoupons([]);
      return;
    }
    let active = true;
    async function loadCoupons() {
      try {
        const branchQ = selectedBranchId ? `?branch_id=${encodeURIComponent(selectedBranchId)}` : "";
        const res = await fetch(`${API_BASE_URL}/public/customer/coupons${branchQ}`, {
          headers: getAuthHeaders(),
          credentials: "include",
        });
        if (res.ok && active) {
          setCustomerCoupons(await res.json());
        }
      } catch {
        // Ignore coupon lookup errors silently on landing
      }
    }
    loadCoupons();
    return () => {
      active = false;
    };
  }, [customer, selectedBranchId, getAuthHeaders]);

  useEffect(() => {
    let active = true;
    async function fetchBranches() {
      setIsLoadingBranches(true);
      try {
        const data: PublicBranch[] = await fetchPublicBranchesCached<PublicBranch[]>();
        if (!active) return;
        setBranches(data);
        if (data.length > 0) {
          setSelectedBranchId(data[0].id);
        }
      } catch {
        if (active) {
          setCatalogError("Live service menu is temporarily unavailable. You can still start a booking.");
        }
      } finally {
        if (active) setIsLoadingBranches(false);
      }
    }
    fetchBranches();
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!selectedBranchId) return;
    let active = true;

    async function fetchBranchDetails() {
      setIsLoadingCatalog(true);
      setCatalogError(null);
      try {
        const [catJson, staffJson] = await Promise.all([
          fetchPublicCatalogCached<any>(selectedBranchId).catch(() => null),
          fetchPublicStaffCached<PublicStaff[]>(selectedBranchId).catch(() => []),
        ]);

        if (!active) return;

        if (catJson) {
          const parsedCategories: CatalogCategory[] = [];
          const parsedServices: CatalogService[] = [];
          if (Array.isArray(catJson.categories)) {
            for (const c of catJson.categories) {
              const catId = c.category_id || c.id;
              parsedCategories.push({
                id: catId,
                name: c.name,
                description: c.description,
              });
              if (Array.isArray(c.services)) {
                for (const s of c.services) {
                  parsedServices.push({
                    service_id: s.service_id,
                    name: s.name,
                    description: s.description,
                    category_id: catId,
                    category_name: c.name,
                    duration_min: Number(s.duration_min || 30),
                    price: String(s.base_price ?? s.price ?? "0.00"),
                    advance_type: s.advance_type,
                    advance_value: s.advance_value,
                  });
                }
              }
            }
          }
          setCategories(parsedCategories);
          setServices(parsedServices);
          setSelectedCategoryId("all");
          if (parsedServices.length > 0) {
            setQuickReserveServiceId(parsedServices[0].service_id);
          }
        } else {
          setCatalogError("Could not load services for this branch.");
        }

        if (Array.isArray(staffJson)) {
          setStaffMembers(staffJson);
        }
      } catch {
        if (active) {
          setCatalogError("Unable to reach the service catalogue right now.");
        }
      } finally {
        if (active) setIsLoadingCatalog(false);
      }
    }

    fetchBranchDetails();
    return () => {
      active = false;
    };
  }, [selectedBranchId]);

  const activeBranch = useMemo(
    () => branches.find((b) => b.id === selectedBranchId) || branches[0] || null,
    [branches, selectedBranchId]
  );

  const filteredServices = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return services.filter((svc) => {
      const catOk = selectedCategoryId === "all" || svc.category_id === selectedCategoryId;
      const numPrice = Number(svc.price || 0);
      const quickOk =
        quickFilter === "all"
          ? true
          : quickFilter === "quick"
            ? svc.duration_min <= 45
            : quickFilter === "value"
              ? numPrice <= 1500
              : numPrice >= 1500;
      const searchOk =
        !q ||
        svc.name.toLowerCase().includes(q) ||
        svc.category_name.toLowerCase().includes(q) ||
        (svc.description && svc.description.toLowerCase().includes(q));
      return catOk && quickOk && searchOk;
    });
  }, [services, selectedCategoryId, quickFilter, searchQuery]);

  const visibleGallery = useMemo(() => {
    if (galleryFilter === "All") return GALLERY_ITEMS;
    return GALLERY_ITEMS.filter((item) => item.badge === galleryFilter);
  }, [galleryFilter]);

  const visibleReviews = useMemo(() => {
    if (reviewFilter === "All") return CUSTOMER_REVIEWS;
    return CUSTOMER_REVIEWS.filter((r) => r.categoryTag === reviewFilter);
  }, [reviewFilter]);

  const defaultBookingHref = activeBranch?.public_slug
    ? `/b/${activeBranch.public_slug}/book`
    : "/book";

  const quickReserveHref = quickReserveServiceId
    ? activeBranch
      ? `/book?branchId=${encodeURIComponent(activeBranch.id)}&serviceId=${encodeURIComponent(quickReserveServiceId)}`
      : `/book?serviceId=${encodeURIComponent(quickReserveServiceId)}`
    : defaultBookingHref;

  const handleBookClick = (e: React.MouseEvent, targetHref: string) => {
    if (!customer) {
      e.preventDefault();
      openAuthModal(
        "login",
        targetHref,
        "Please sign in or create your guest account first to book an appointment."
      );
    }
  };

  const heroSlide = GALLERY_ITEMS[activeHeroImageIdx] || GALLERY_ITEMS[0];

  return (
    <div className="min-h-screen flex flex-col bg-background text-foreground overflow-x-hidden">
      {/* Top Announcement Strip */}
      <div className="bg-primary text-primary-foreground text-[11px] sm:text-xs font-medium py-1.5 px-4 text-center">
        <span className="inline-flex items-center gap-1.5 flex-wrap justify-center">
          <Sparkles className="w-3.5 h-3.5 shrink-0" />
          <span>Instant Live Slot Booking</span>
          <span className="opacity-60">•</span>
          <span>Redeem Wallet Credits Online</span>
          <span className="hidden sm:inline opacity-60">•</span>
          <span className="hidden sm:inline">Zero Wait at Reception</span>
        </span>
      </div>

      {/* Customer Navigation Header */}
      <header className="sticky top-0 z-40 border-b border-border/80 bg-card/90 backdrop-blur-md">
        <div className="max-w-6xl mx-auto px-3.5 sm:px-6 h-16 flex items-center justify-between gap-2 sm:gap-4">
          <Link href="/" className="flex items-center gap-2.5 min-w-0">
            <div className="w-9 h-9 sm:w-10 sm:h-10 rounded-xl bg-gradient-to-br from-primary to-rose-700 text-primary-foreground flex items-center justify-center font-extrabold text-xs sm:text-sm shadow-subtle shrink-0">
              S360
            </div>
            <div className="min-w-0">
              <span className="font-editorial font-bold text-base sm:text-lg tracking-tight block leading-none truncate">
                Salon360 Atelier
              </span>
              <span className="text-[10px] sm:text-[11px] text-muted-foreground block truncate mt-0.5">
                Hair • Botanical Skin • Bridal
              </span>
            </div>
          </Link>

          <nav className="hidden md:flex items-center gap-7 text-sm font-medium text-muted-foreground">
            <a href="#services" className="hover:text-foreground transition-colors">
              Services
            </a>
            <a href="#stylists" className="hover:text-foreground transition-colors">
              Stylists
            </a>
            <a href="#gallery" className="hover:text-foreground transition-colors">
              Lookbook
            </a>
            <a href="#reviews" className="hover:text-foreground transition-colors">
              Reviews
            </a>
            <a href="#locations" className="hover:text-foreground transition-colors">
              Studios
            </a>
          </nav>

          <div className="flex items-center gap-2 shrink-0">
            {customer ? (
              <Link
                href="/account"
                className="inline-flex items-center gap-2 pl-1.5 pr-2.5 sm:pr-3 py-1.5 rounded-xl border border-border bg-card hover:bg-muted/70 transition-colors min-h-[40px]"
              >
                {customer.profile_image_url ? (
                  <img
                    src={customer.profile_image_url}
                    alt={customer.full_name}
                    className="w-7 h-7 rounded-full object-cover border border-border"
                  />
                ) : (
                  <div className="w-7 h-7 rounded-full bg-accent text-accent-foreground flex items-center justify-center text-xs font-extrabold">
                    {customer.full_name.charAt(0).toUpperCase()}
                  </div>
                )}
                <div className="hidden sm:block text-left leading-tight">
                  <span className="text-xs font-bold text-foreground block max-w-[115px] truncate">
                    {customer.full_name}
                  </span>
                  <span className="text-[10px] font-semibold text-emerald-700 dark:text-emerald-400">
                    Wallet: ₹{Number(customer.wallet_balance || 0).toLocaleString("en-IN")}
                  </span>
                </div>
              </Link>
            ) : (
              <button
                type="button"
                onClick={() => openAuthModal("login")}
                className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-border bg-card text-foreground font-semibold text-xs sm:text-sm hover:bg-muted/70 transition-colors min-h-[40px]"
              >
                <User className="w-4 h-4 text-primary" />
                <span>Sign In</span>
              </button>
            )}

            <Link
              href={defaultBookingHref}
              onClick={(e) => handleBookClick(e, defaultBookingHref)}
              className="hidden sm:inline-flex items-center gap-2 px-4 sm:px-5 py-2.5 rounded-xl bg-primary text-primary-foreground font-semibold text-xs sm:text-sm shadow-subtle hover:opacity-95 transition-all shrink-0"
            >
              <Calendar className="w-4 h-4" />
              <span>Book Appointment</span>
            </Link>

            <button
              type="button"
              onClick={() => setMobileMenuOpen((prev) => !prev)}
              aria-label={mobileMenuOpen ? "Close menu" : "Open menu"}
              className="md:hidden inline-flex items-center justify-center w-10 h-10 rounded-xl border border-border bg-card text-foreground hover:bg-muted/70 transition-colors"
            >
              {mobileMenuOpen ? <X className="w-5 h-5" /> : <Menu className="w-5 h-5" />}
            </button>
          </div>
        </div>

        {/* Mobile Slide-Down Drawer */}
        {mobileMenuOpen && (
          <div className="md:hidden border-t border-border bg-card px-4 py-4 space-y-4 shadow-elevation">
            <div className="grid grid-cols-2 gap-2 text-xs font-semibold">
              {[
                { label: "Service Menu", href: "#services" },
                { label: "Our Stylists", href: "#stylists" },
                { label: "Studio Lookbook", href: "#gallery" },
                { label: "Guest Reviews", href: "#reviews" },
                { label: "Studio Locations", href: "#locations" },
                { label: customer ? "My Account & Wallet" : "Create Account", href: customer ? "/account" : "#services" },
              ].map((navItem) =>
                navItem.href.startsWith("/") ? (
                  <Link
                    key={navItem.label}
                    href={navItem.href}
                    onClick={() => setMobileMenuOpen(false)}
                    className="px-3.5 py-2.5 rounded-xl border border-border bg-background/70 text-foreground flex items-center justify-between"
                  >
                    <span>{navItem.label}</span>
                    <ArrowRight className="w-3.5 h-3.5 text-primary" />
                  </Link>
                ) : (
                  <a
                    key={navItem.label}
                    href={navItem.href}
                    onClick={() => {
                      setMobileMenuOpen(false);
                      if (!customer && navItem.label === "Create Account") {
                        openAuthModal("register");
                      }
                    }}
                    className="px-3.5 py-2.5 rounded-xl border border-border bg-background/70 text-foreground flex items-center justify-between"
                  >
                    <span>{navItem.label}</span>
                    <ArrowRight className="w-3.5 h-3.5 text-primary" />
                  </a>
                )
              )}
            </div>

            {branches.length > 1 && (
              <div className="space-y-1.5">
                <label className="text-[11px] font-bold uppercase tracking-wider text-muted-foreground block">
                  Select Studio Branch
                </label>
                <select
                  value={selectedBranchId}
                  onChange={(e) => setSelectedBranchId(e.target.value)}
                  className="w-full px-3 py-2.5 text-xs font-semibold rounded-xl border border-border bg-background"
                >
                  {branches.map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.name} ({b.city})
                    </option>
                  ))}
                </select>
              </div>
            )}
          </div>
        )}
      </header>

      <main className="flex-1">
        {/* Luxury Salon Editorial Hero */}
        <section className="relative overflow-hidden border-b border-border/70 bg-gradient-to-b from-accent/45 via-background to-background">
          <div
            aria-hidden="true"
            className="pointer-events-none absolute -top-24 -right-24 w-80 h-80 sm:w-[460px] sm:h-[460px] rounded-full bg-primary/10 blur-3xl"
          />

          <div className="max-w-6xl mx-auto px-4 sm:px-6 pt-8 pb-10 sm:py-14 lg:py-18 grid grid-cols-1 lg:grid-cols-12 gap-8 lg:gap-10 items-center">
            <div className="lg:col-span-6 space-y-5 sm:space-y-6">
              <div className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-full bg-card border border-primary/20 text-accent-foreground text-[11px] sm:text-xs font-semibold shadow-subtle">
                <Sparkles className="w-3.5 h-3.5 text-primary shrink-0" />
                <span>Luxury Hair, Botanical Skin &amp; Bridal Studio</span>
              </div>

              <h1 className="font-editorial text-3xl sm:text-5xl lg:text-[3.35rem] font-bold tracking-tight leading-[1.08] text-foreground">
                Where Salon Artistry Meets{" "}
                <span className="text-primary italic font-normal">Effortless</span>{" "}
                Booking.
              </h1>

              <p className="text-sm sm:text-base text-muted-foreground leading-relaxed max-w-xl">
                Step into calm travertine suites, signature hair colour &amp; botanical skin
                rituals, and transparent real-time booking crafted for mobile in under 60 seconds.
              </p>

              {/* Phone-First Interactive Quick-Reserve Card */}
              <div className="rounded-2xl border border-border bg-card/95 backdrop-blur-sm p-3.5 sm:p-4 shadow-card space-y-3">
                <div className="flex items-center justify-between text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
                  <span className="flex items-center gap-1.5 text-primary">
                    <Calendar className="w-3.5 h-3.5" /> Quick Express Booking
                  </span>
                  <span>{activeBranch ? activeBranch.city : "Live Slots"}</span>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-12 gap-2.5">
                  {branches.length > 0 && (
                    <div className="sm:col-span-5">
                      <label className="sr-only" htmlFor="hero-branch-select">
                        Salon Branch
                      </label>
                      <select
                        id="hero-branch-select"
                        value={selectedBranchId}
                        onChange={(e) => setSelectedBranchId(e.target.value)}
                        className="w-full h-11 px-3 rounded-xl border border-border bg-background text-xs font-semibold text-foreground focus:outline-none focus:ring-2 focus:ring-primary"
                      >
                        {branches.map((b) => (
                          <option key={b.id} value={b.id}>
                            {b.name} • {b.city}
                          </option>
                        ))}
                      </select>
                    </div>
                  )}

                  <div className={branches.length > 0 ? "sm:col-span-7" : "sm:col-span-12"}>
                    <label className="sr-only" htmlFor="hero-service-select">
                      Select Service
                    </label>
                    <select
                      id="hero-service-select"
                      value={quickReserveServiceId}
                      onChange={(e) => setQuickReserveServiceId(e.target.value)}
                      className="w-full h-11 px-3 rounded-xl border border-border bg-background text-xs font-semibold text-foreground focus:outline-none focus:ring-2 focus:ring-primary"
                    >
                      {services.length === 0 ? (
                        <option value="">All Salon Treatments</option>
                      ) : (
                        services.map((s) => (
                          <option key={s.service_id} value={s.service_id}>
                            {s.name} — ₹{Number(s.price).toLocaleString("en-IN")} ({s.duration_min}m)
                          </option>
                        ))
                      )}
                    </select>
                  </div>
                </div>

                <div className="flex flex-col sm:flex-row gap-2.5">
                  <Link
                    href={quickReserveHref}
                    onClick={(e) => handleBookClick(e, quickReserveHref)}
                    className="flex-1 inline-flex items-center justify-center gap-2 px-5 py-3 rounded-xl bg-primary text-primary-foreground font-bold text-xs sm:text-sm shadow-subtle hover:opacity-95 transition-all min-h-[44px]"
                  >
                    <span>Check Live Stylist Slots</span>
                    <ArrowRight className="w-4 h-4" />
                  </Link>
                  <a
                    href="#services"
                    className="inline-flex items-center justify-center gap-1.5 px-4 py-3 rounded-xl border border-border bg-background text-foreground font-semibold text-xs sm:text-sm hover:bg-muted/70 transition-all min-h-[44px]"
                  >
                    <Scissors className="w-4 h-4 text-primary" />
                    <span>Full Menu</span>
                  </a>
                </div>
              </div>

              {/* Trust Metrics */}
              <div className="grid grid-cols-3 gap-3 sm:gap-4 pt-2 border-t border-border/70">
                <div>
                  <div className="flex items-center gap-1 text-base sm:text-lg font-extrabold text-foreground">
                    <span>4.9</span>
                    <Star className="w-4 h-4 fill-amber-400 text-amber-400" />
                  </div>
                  <p className="text-[11px] sm:text-xs text-muted-foreground">Guest Rating</p>
                </div>
                <div>
                  <div className="text-base sm:text-lg font-extrabold text-foreground">
                    {services.length > 0 ? `${services.length}+` : "Curated"}
                  </div>
                  <p className="text-[11px] sm:text-xs text-muted-foreground">Salon Rituals</p>
                </div>
                <div>
                  <div className="text-base sm:text-lg font-extrabold text-foreground">8 Min</div>
                  <p className="text-[11px] sm:text-xs text-muted-foreground">Slot Hold</p>
                </div>
              </div>
            </div>

            {/* Interactive Hero Showcase */}
            <div className="lg:col-span-6 space-y-3">
              <div className="relative rounded-3xl overflow-hidden border border-border shadow-elevation bg-card">
                <img
                  src={heroSlide.src}
                  alt={heroSlide.title}
                  className="w-full h-[270px] sm:h-[420px] object-cover transition-all duration-500"
                />
                <div className="absolute inset-0 bg-gradient-to-t from-black/70 via-black/15 to-transparent" />

                <div className="absolute top-3.5 left-3.5 right-3.5 flex items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-card/90 backdrop-blur-md text-[11px] font-bold text-foreground border border-border/60">
                    <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse" />
                    {heroSlide.badge}
                  </span>
                  <span className="px-3 py-1 rounded-full bg-black/55 text-white backdrop-blur-md text-[11px] font-semibold">
                    {activeBranch ? activeBranch.name : "Open 7 Days"}
                  </span>
                </div>

                <div className="absolute inset-x-3.5 bottom-3.5 rounded-2xl bg-card/92 backdrop-blur-md border border-border/80 p-3.5 sm:p-4 flex items-center justify-between gap-3 shadow-card">
                  <div className="min-w-0">
                    <p className="text-xs sm:text-sm font-bold text-foreground truncate">
                      {heroSlide.title}
                    </p>
                    <p className="text-[11px] text-muted-foreground line-clamp-1 mt-0.5">
                      {heroSlide.subtitle}
                    </p>
                  </div>
                  <Link
                    href={defaultBookingHref}
                    onClick={(e) => handleBookClick(e, defaultBookingHref)}
                    className="shrink-0 inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-primary text-primary-foreground text-xs font-bold hover:opacity-95 transition-opacity"
                  >
                    Reserve <ArrowRight className="w-3.5 h-3.5" />
                  </Link>
                </div>
              </div>

              {/* Interactive Thumbnail Switcher (Tap on phone to preview salon spaces) */}
              <div className="grid grid-cols-4 gap-2">
                {GALLERY_ITEMS.map((item, idx) => {
                  const isActive = idx === activeHeroImageIdx;
                  return (
                    <button
                      key={item.src}
                      type="button"
                      onClick={() => setActiveHeroImageIdx(idx)}
                      className={`group relative rounded-xl overflow-hidden border transition-all text-left ${
                        isActive
                          ? "border-primary ring-2 ring-primary/30"
                          : "border-border opacity-80 hover:opacity-100"
                      }`}
                    >
                      <img
                        src={item.src}
                        alt={item.shortLabel}
                        className="w-full h-14 sm:h-16 object-cover"
                      />
                      <span className="absolute inset-x-0 bottom-0 bg-gradient-to-t from-black/80 to-transparent px-2 py-1 text-[10px] font-bold text-white truncate">
                        {item.shortLabel}
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          </div>
        </section>

        {/* Authenticated Guest Wallet, Profile & Booking Tracker Strip */}
        {customer && (
          <section className="border-b border-border/70 bg-card/70">
            <div className="max-w-6xl mx-auto px-4 sm:px-6 py-4 sm:py-5 flex flex-col lg:flex-row lg:items-center justify-between gap-4">
              <div className="flex items-center gap-3.5">
                {customer.profile_image_url ? (
                  <img
                    src={customer.profile_image_url}
                    alt={customer.full_name}
                    className="w-11 h-11 sm:w-12 sm:h-12 rounded-2xl object-cover border border-border shrink-0"
                  />
                ) : (
                  <div className="w-11 h-11 sm:w-12 sm:h-12 rounded-2xl bg-accent text-accent-foreground flex items-center justify-center font-extrabold text-base sm:text-lg shrink-0">
                    {customer.full_name.charAt(0).toUpperCase()}
                  </div>
                )}
                <div className="min-w-0">
                  <p className="text-sm font-bold text-foreground truncate">
                    Welcome back, {customer.full_name}
                  </p>
                  <p className="text-xs text-muted-foreground flex flex-wrap items-center gap-x-3 gap-y-1 mt-0.5">
                    <span className="inline-flex items-center gap-1 text-emerald-700 dark:text-emerald-400 font-semibold">
                      <Wallet className="w-3.5 h-3.5" /> ₹
                      {Number(customer.wallet_balance || 0).toLocaleString("en-IN")} wallet credit
                    </span>
                    <span>•</span>
                    <span>
                      {customer.upcoming_bookings_count} upcoming / {customer.total_bookings} total visits
                    </span>
                  </p>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                {customerCoupons.slice(0, 2).map((c) => (
                  <Link
                    key={c.id}
                    href={`/book?promo=${encodeURIComponent(c.code)}`}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-accent/70 border border-primary/20 text-xs font-bold text-accent-foreground hover:bg-accent transition-colors"
                  >
                    <Tag className="w-3.5 h-3.5 text-primary" />
                    <span>{c.code}</span>
                    <span className="font-normal">
                      (
                      {c.adjustment_type === "percent"
                        ? `${c.adjustment_value}% OFF`
                        : `₹${c.adjustment_value} OFF`}
                      )
                    </span>
                  </Link>
                ))}
                <Link
                  href="/account"
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl border border-border bg-card text-xs font-semibold hover:bg-muted/70 transition-colors"
                >
                  View Wallet &amp; Track Bookings <ArrowRight className="w-3.5 h-3.5" />
                </Link>
              </div>
            </div>
          </section>
        )}

        {/* Signature 3-Step Salon Booking Experience */}
        <section className="py-10 sm:py-12 border-b border-border/60 bg-secondary/25">
          <div className="max-w-6xl mx-auto px-4 sm:px-6 grid grid-cols-1 md:grid-cols-3 gap-4 sm:gap-5">
            {EXPERIENCE_STEPS.map((item) => {
              const Icon = item.icon;
              return (
                <div
                  key={item.step}
                  className="rounded-2xl border border-border/80 bg-card/85 p-4 sm:p-5 flex items-start gap-3.5 shadow-subtle"
                >
                  <div className="w-10 h-10 rounded-xl bg-accent text-primary flex items-center justify-center shrink-0">
                    <Icon className="w-5 h-5" />
                  </div>
                  <div className="space-y-1">
                    <div className="flex items-center gap-2">
                      <span className="text-[10px] font-extrabold tracking-widest text-primary uppercase">
                        Step {item.step}
                      </span>
                      <h3 className="text-sm font-bold text-foreground">{item.title}</h3>
                    </div>
                    <p className="text-xs text-muted-foreground leading-relaxed">{item.desc}</p>
                  </div>
                </div>
              );
            })}
          </div>
        </section>

        {/* Interactive Services Catalog Section */}
        <section id="services" className="py-12 sm:py-16 md:py-20 max-w-6xl mx-auto px-4 sm:px-6 space-y-6 sm:space-y-8">
          <div className="flex flex-col md:flex-row md:items-end justify-between gap-4">
            <div className="space-y-1.5">
              <span className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-primary">
                <Scissors className="w-3.5 h-3.5" /> Curated Service Menu
              </span>
              <h2 className="font-editorial text-2xl sm:text-4xl font-bold tracking-tight">
                Treatments &amp; Transparent Pricing
              </h2>
              <p className="text-xs sm:text-sm text-muted-foreground max-w-xl">
                Explore hair styling, botanical skin rituals, and bridal artistry. Tap any service to
                pick a live slot on your phone.
              </p>
            </div>

            {branches.length > 0 && (
              <div className="flex items-center gap-2.5 self-start md:self-auto w-full sm:w-auto">
                <MapPin className="w-4 h-4 text-primary shrink-0" />
                <select
                  aria-label="Select salon branch"
                  value={selectedBranchId}
                  onChange={(e) => setSelectedBranchId(e.target.value)}
                  disabled={isLoadingBranches}
                  className="w-full sm:w-auto px-3.5 py-2.5 text-xs font-semibold rounded-xl border border-border bg-card text-foreground focus:outline-none focus:ring-2 focus:ring-primary"
                >
                  {branches.map((branch) => (
                    <option key={branch.id} value={branch.id}>
                      {branch.name} — {branch.city}
                    </option>
                  ))}
                </select>
              </div>
            )}
          </div>

          {/* Search + Quick Filter Pills + Horizontal Category Tabs */}
          <div className="space-y-3">
            <div className="flex flex-col sm:flex-row gap-3 items-stretch sm:items-center justify-between">
              <div className="relative flex-1 sm:max-w-xs">
                <Search className="w-4 h-4 text-muted-foreground absolute left-3.5 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Search haircut, facial, spa, bridal..."
                  className="w-full pl-10 pr-4 py-2.5 text-xs sm:text-sm rounded-xl border border-border bg-card focus:outline-none focus:ring-2 focus:ring-primary"
                />
              </div>

              {/* Quick Duration / Price Filter Chips */}
              <div className="flex items-center gap-2 overflow-x-auto no-scrollbar pb-1 sm:pb-0">
                {[
                  { id: "all" as const, label: "All Treatments" },
                  { id: "quick" as const, label: "Express (≤45m)" },
                  { id: "value" as const, label: "Under ₹1,500" },
                  { id: "signature" as const, label: "Signature Luxury" },
                ].map((qf) => (
                  <button
                    key={qf.id}
                    type="button"
                    onClick={() => setQuickFilter(qf.id)}
                    className={`shrink-0 px-3 py-1.5 rounded-full text-xs font-semibold transition-all border ${
                      quickFilter === qf.id
                        ? "bg-foreground text-background border-foreground"
                        : "bg-card text-muted-foreground border-border hover:text-foreground"
                    }`}
                  >
                    {qf.label}
                  </button>
                ))}
              </div>
            </div>

            {/* Category Tabs (Horizontal scroll-snap on phones) */}
            <div className="flex items-center gap-2 overflow-x-auto no-scrollbar pb-1">
              <button
                type="button"
                onClick={() => setSelectedCategoryId("all")}
                className={`shrink-0 px-3.5 py-2 rounded-xl text-xs font-semibold transition-all ${
                  selectedCategoryId === "all"
                    ? "bg-primary text-primary-foreground shadow-subtle"
                    : "bg-card border border-border text-muted-foreground hover:text-foreground"
                }`}
              >
                All ({services.length})
              </button>
              {categories.map((cat) => {
                const count = services.filter((s) => s.category_id === cat.id).length;
                return (
                  <button
                    key={cat.id}
                    type="button"
                    onClick={() => setSelectedCategoryId(cat.id)}
                    className={`shrink-0 px-3.5 py-2 rounded-xl text-xs font-semibold transition-all ${
                      selectedCategoryId === cat.id
                        ? "bg-primary text-primary-foreground shadow-subtle"
                        : "bg-card border border-border text-muted-foreground hover:text-foreground"
                    }`}
                  >
                    {cat.name} ({count})
                  </button>
                );
              })}
            </div>
          </div>

          {/* Service Cards Grid */}
          {isLoadingCatalog || isLoadingBranches ? (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4 sm:gap-5">
              {[1, 2, 3, 4, 5, 6].map((idx) => (
                <div
                  key={idx}
                  className="h-48 rounded-2xl border border-border bg-card/70 animate-pulse p-5"
                />
              ))}
            </div>
          ) : catalogError ? (
            <div className="rounded-2xl border border-border bg-card p-8 text-center space-y-4">
              <p className="text-sm text-muted-foreground">{catalogError}</p>
              <Link
                href="/book"
                onClick={(e) => handleBookClick(e, "/book")}
                className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-primary text-primary-foreground text-xs font-semibold"
              >
                Continue to Online Booking <ArrowRight className="w-4 h-4" />
              </Link>
            </div>
          ) : filteredServices.length === 0 ? (
            <div className="rounded-2xl border border-border bg-card p-10 text-center space-y-3">
              <p className="text-sm font-semibold text-foreground">
                No treatments matched your active filter.
              </p>
              <button
                type="button"
                onClick={() => {
                  setSelectedCategoryId("all");
                  setQuickFilter("all");
                  setSearchQuery("");
                }}
                className="text-xs font-semibold text-primary hover:underline"
              >
                Reset all filters
              </button>
            </div>
          ) : (
            <>
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4 sm:gap-5">
                {filteredServices.map((svc, idx) => {
                  const bookingLink = activeBranch
                    ? `/book?branchId=${encodeURIComponent(activeBranch.id)}&serviceId=${encodeURIComponent(svc.service_id)}`
                    : `/book?serviceId=${encodeURIComponent(svc.service_id)}`;
                  const hideOnCompactMobile = !showAllServicesMobile && idx >= 6;
                  return (
                    <div
                      key={svc.service_id}
                      className={`${hideOnCompactMobile ? "hidden md:flex" : "flex"} group rounded-2xl border border-border bg-card p-5 shadow-subtle hover:shadow-card hover:border-primary/35 transition-all flex-col justify-between gap-4`}
                    >
                      <div className="space-y-2.5">
                        <div className="flex items-center justify-between gap-2">
                          <span className="px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-accent text-accent-foreground">
                            {svc.category_name}
                          </span>
                          <span className="inline-flex items-center gap-1 text-xs text-muted-foreground font-medium">
                            <Clock className="w-3.5 h-3.5" />
                            {svc.duration_min} min
                          </span>
                        </div>

                        <h3 className="text-base font-bold text-foreground group-hover:text-primary transition-colors">
                          {svc.name}
                        </h3>

                        <p className="text-xs text-muted-foreground leading-relaxed line-clamp-3">
                          {svc.description ||
                            "Personalized consultation, gentle salon-grade formulations, and tailored finishing care."}
                        </p>
                      </div>

                      <div className="pt-3 border-t border-border/70 flex items-center justify-between gap-3">
                        <div>
                          <span className="text-lg font-extrabold text-foreground">
                            ₹{Number(svc.price).toLocaleString("en-IN")}
                          </span>
                          {svc.advance_type && svc.advance_type !== "none" && (
                            <span className="block text-[10px] text-muted-foreground">
                              Deposit held on booking
                            </span>
                          )}
                        </div>

                        <Link
                          href={bookingLink}
                          onClick={(e) => handleBookClick(e, bookingLink)}
                          className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl bg-primary text-primary-foreground text-xs font-bold hover:opacity-95 transition-opacity min-h-[40px]"
                        >
                          Book Now <ArrowRight className="w-3.5 h-3.5" />
                        </Link>
                      </div>
                    </div>
                  );
                })}
              </div>

              {filteredServices.length > 6 && (
                <div className="md:hidden text-center pt-1">
                  <button
                    type="button"
                    onClick={() => setShowAllServicesMobile((prev) => !prev)}
                    className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl border border-border bg-card text-xs font-bold text-foreground hover:bg-muted/70"
                  >
                    {showAllServicesMobile
                      ? "Show Fewer Treatments"
                      : `Show All ${filteredServices.length} Treatments`}
                  </button>
                </div>
              )}
            </>
          )}
        </section>

        {/* Meet Our Specialists Section */}
        {staffMembers.length > 0 && (
          <section id="stylists" className="py-12 sm:py-16 border-t border-border/70 bg-card/40">
            <div className="max-w-6xl mx-auto px-4 sm:px-6 space-y-6">
              <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-3">
                <div className="space-y-1.5">
                  <span className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-primary">
                    <UserCheck className="w-3.5 h-3.5" /> Master Stylists &amp; Therapists
                  </span>
                  <h2 className="font-editorial text-2xl sm:text-3xl font-bold tracking-tight">
                    Specialists at {activeBranch?.name || "Our Studio"}
                  </h2>
                </div>
                <Link
                  href={defaultBookingHref}
                  onClick={(e) => handleBookClick(e, defaultBookingHref)}
                  className="inline-flex items-center gap-1.5 text-xs sm:text-sm font-semibold text-primary hover:underline"
                >
                  Check specialist availability <ArrowRight className="w-4 h-4" />
                </Link>
              </div>

              <div className="flex md:grid md:grid-cols-3 lg:grid-cols-4 gap-4 overflow-x-auto no-scrollbar pb-2 md:pb-0">
                {staffMembers.map((st) => (
                  <div
                    key={st.staff_id}
                    className="min-w-[235px] md:min-w-0 rounded-2xl border border-border bg-card p-4 sm:p-5 shadow-subtle flex flex-col justify-between gap-4 shrink-0"
                  >
                    <div className="flex items-center gap-3">
                      {st.photo_url ? (
                        <img
                          src={st.photo_url}
                          alt={st.display_name}
                          className="w-12 h-12 rounded-2xl object-cover border border-border shrink-0"
                        />
                      ) : (
                        <div className="w-12 h-12 rounded-2xl bg-gradient-to-br from-accent to-primary/15 text-primary font-extrabold text-base flex items-center justify-center shrink-0">
                          {st.display_name.charAt(0).toUpperCase()}
                        </div>
                      )}
                      <div className="min-w-0">
                        <h3 className="text-sm font-bold text-foreground truncate">
                          {st.display_name}
                        </h3>
                        <p className="text-xs text-muted-foreground truncate">
                          {st.designation || "Senior Salon Specialist"}
                        </p>
                        <span className="inline-flex items-center gap-1 text-[10px] font-semibold text-emerald-700 dark:text-emerald-400 mt-1">
                          <span className="w-1.5 h-1.5 rounded-full bg-emerald-500" />
                          Accepting Online Slots
                        </span>
                      </div>
                    </div>

                    <Link
                      href={defaultBookingHref}
                      onClick={(e) => handleBookClick(e, defaultBookingHref)}
                      className="w-full inline-flex items-center justify-center gap-1.5 py-2 rounded-xl border border-border bg-background hover:bg-primary hover:text-primary-foreground hover:border-primary text-xs font-semibold transition-colors"
                    >
                      Book with {st.display_name.split(" ")[0]} <ArrowRight className="w-3.5 h-3.5" />
                    </Link>
                  </div>
                ))}
              </div>
            </div>
          </section>
        )}

        {/* Interactive Salon Lookbook & Studio Gallery */}
        <section id="gallery" className="py-12 sm:py-16 md:py-20 bg-secondary/40 border-y border-border/70">
          <div className="max-w-6xl mx-auto px-4 sm:px-6 space-y-6 sm:space-y-8">
            <div className="flex flex-col md:flex-row md:items-end justify-between gap-4">
              <div className="space-y-1.5">
                <span className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-primary">
                  <Heart className="w-3.5 h-3.5" /> Studio &amp; Lookbook
                </span>
                <h2 className="font-editorial text-2xl sm:text-4xl font-bold tracking-tight">
                  Inside Salon360 Atelier
                </h2>
                <p className="text-xs sm:text-sm text-muted-foreground max-w-xl">
                  Tap any space or transformation below to preview full details and reserve your
                  visit.
                </p>
              </div>

              <div className="flex items-center gap-2 overflow-x-auto no-scrollbar pb-1 md:pb-0">
                {["All", "Salon Interior", "Hair Artistry", "Spa & Skin", "Bridal & Nails"].map(
                  (tag) => (
                    <button
                      key={tag}
                      type="button"
                      onClick={() => setGalleryFilter(tag)}
                      className={`shrink-0 px-3.5 py-1.5 rounded-full text-xs font-semibold border transition-all ${
                        galleryFilter === tag
                          ? "bg-primary text-primary-foreground border-primary"
                          : "bg-card text-muted-foreground border-border hover:text-foreground"
                      }`}
                    >
                      {tag}
                    </button>
                  )
                )}
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-5 sm:gap-6">
              {visibleGallery.map((item) => {
                const realIdx = GALLERY_ITEMS.findIndex((g) => g.src === item.src);
                return (
                  <div
                    key={item.src}
                    className="group rounded-3xl overflow-hidden border border-border bg-card shadow-subtle hover:shadow-card transition-all"
                  >
                    <button
                      type="button"
                      onClick={() => setLightboxIdx(realIdx >= 0 ? realIdx : 0)}
                      className="block w-full text-left relative overflow-hidden aspect-[4/3]"
                      aria-label={`Preview ${item.title}`}
                    >
                      <img
                        src={item.src}
                        alt={item.title}
                        className="w-full h-full object-cover group-hover:scale-[1.03] transition-transform duration-500"
                      />
                      <span className="absolute top-3.5 left-3.5 px-3 py-1 rounded-full text-[11px] font-bold bg-card/90 text-foreground backdrop-blur-sm border border-border/70">
                        {item.badge}
                      </span>
                      <span className="absolute bottom-3.5 right-3.5 px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-black/60 text-white backdrop-blur-sm">
                        Tap to view
                      </span>
                    </button>
                    <div className="p-4 sm:p-5 flex items-center justify-between gap-4">
                      <div className="space-y-1 min-w-0">
                        <h3 className="font-bold text-sm sm:text-base text-foreground truncate">
                          {item.title}
                        </h3>
                        <p className="text-xs text-muted-foreground leading-relaxed line-clamp-2">
                          {item.subtitle}
                        </p>
                      </div>
                      <Link
                        href={defaultBookingHref}
                        onClick={(e) => handleBookClick(e, defaultBookingHref)}
                        className="shrink-0 w-10 h-10 rounded-full border border-border bg-background flex items-center justify-center text-foreground hover:bg-primary hover:text-primary-foreground hover:border-primary transition-colors"
                        aria-label={`Book appointment for ${item.title}`}
                      >
                        <ArrowRight className="w-4 h-4" />
                      </Link>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </section>

        {/* Interactive Customer Reviews & Testimonials */}
        <section id="reviews" className="py-12 sm:py-16 md:py-20 max-w-6xl mx-auto px-4 sm:px-6 space-y-6 sm:space-y-8">
          <div className="flex flex-col md:flex-row md:items-end justify-between gap-4">
            <div className="space-y-1.5">
              <span className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-primary">
                <Star className="w-3.5 h-3.5 fill-primary" /> Guest Reviews
              </span>
              <h2 className="font-editorial text-2xl sm:text-4xl font-bold tracking-tight">
                Loved by Returning Guests
              </h2>
              <p className="text-xs sm:text-sm text-muted-foreground max-w-xl">
                Real client feedback on hair artistry, serene skin suites, and seamless phone
                booking.
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {["All", "Hair", "Spa & Skin", "Bridal"].map((cat) => (
                <button
                  key={cat}
                  type="button"
                  onClick={() => setReviewFilter(cat)}
                  className={`px-3 py-1.5 rounded-full text-xs font-semibold border transition-all ${
                    reviewFilter === cat
                      ? "bg-primary text-primary-foreground border-primary"
                      : "bg-card text-muted-foreground border-border hover:text-foreground"
                  }`}
                >
                  {cat}
                </button>
              ))}
            </div>
          </div>

          <div className="flex md:grid md:grid-cols-2 gap-4 sm:gap-6 overflow-x-auto no-scrollbar pb-2 md:pb-0">
            {visibleReviews.map((review) => (
              <article
                key={review.name}
                className="min-w-[290px] sm:min-w-[340px] md:min-w-0 rounded-2xl border border-border bg-card p-5 sm:p-6 shadow-subtle flex flex-col justify-between gap-4 shrink-0"
              >
                <div className="space-y-3">
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-0.5 text-amber-400">
                      {Array.from({ length: review.rating }).map((_, idx) => (
                        <Star key={idx} className="w-4 h-4 fill-amber-400" />
                      ))}
                    </div>
                    <span className="text-[11px] text-muted-foreground">{review.dateLabel}</span>
                  </div>
                  <p className="text-xs sm:text-sm text-foreground leading-relaxed">
                    &ldquo;{review.quote}&rdquo;
                  </p>
                </div>

                <div className="pt-3 border-t border-border/70 flex items-center justify-between gap-2">
                  <div className="min-w-0">
                    <p className="text-xs font-bold text-foreground truncate">{review.name}</p>
                    <p className="text-[11px] text-muted-foreground truncate">{review.service}</p>
                  </div>
                  <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-emerald-700 dark:text-emerald-400 shrink-0">
                    <ShieldCheck className="w-3.5 h-3.5" /> Verified
                  </span>
                </div>
              </article>
            ))}
          </div>
        </section>

        {/* Branch Locations & Final CTA */}
        <section id="locations" className="py-12 sm:py-16 border-t border-border/70 bg-card/50">
          <div className="max-w-6xl mx-auto px-4 sm:px-6 space-y-8 sm:space-y-10">
            <div className="space-y-2 text-center max-w-2xl mx-auto">
              <span className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-primary">
                <MapPin className="w-3.5 h-3.5" /> Visit Our Studios
              </span>
              <h2 className="font-editorial text-2xl sm:text-3xl font-bold tracking-tight">
                Choose Your Nearest Salon360 Branch
              </h2>
              <p className="text-xs sm:text-sm text-muted-foreground">
                Pick a studio below to check live stylist availability and reserve your preferred
                time slot online.
              </p>
            </div>

            {branches.length > 0 && (
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
                {branches.map((branch) => {
                  const branchBookUrl = branch.public_slug
                    ? `/b/${branch.public_slug}/book`
                    : `/book?branchId=${encodeURIComponent(branch.id)}`;
                  return (
                    <div
                      key={branch.id}
                      className="rounded-2xl border border-border bg-card p-5 sm:p-6 shadow-subtle flex flex-col justify-between gap-4"
                    >
                      <div className="space-y-2">
                        <div className="flex items-center justify-between gap-2">
                          <h3 className="font-bold text-base text-foreground">{branch.name}</h3>
                          <span className="text-[11px] font-semibold px-2.5 py-0.5 rounded-full bg-accent text-accent-foreground">
                            {branch.city}
                          </span>
                        </div>
                        <p className="text-xs text-muted-foreground leading-relaxed flex items-start gap-1.5">
                          <MapPin className="w-3.5 h-3.5 text-primary shrink-0 mt-0.5" />
                          <span>{branch.address}</span>
                        </p>
                        {branch.phone && (
                          <p className="text-xs text-muted-foreground flex items-center gap-1.5">
                            <Phone className="w-3.5 h-3.5 text-primary shrink-0" />
                            <a href={`tel:${branch.phone}`} className="hover:underline">
                              {branch.phone}
                            </a>
                          </p>
                        )}
                      </div>

                      <Link
                        href={branchBookUrl}
                        onClick={(e) => handleBookClick(e, branchBookUrl)}
                        className="inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl bg-primary text-primary-foreground text-xs font-bold hover:opacity-95 transition-opacity min-h-[42px]"
                      >
                        <Calendar className="w-3.5 h-3.5" />
                        Book at {branch.name}
                      </Link>
                    </div>
                  );
                })}
              </div>
            )}

            {/* Final Booking Banner */}
            <div className="rounded-3xl bg-gradient-to-r from-primary to-rose-700 text-primary-foreground p-6 sm:p-10 md:p-12 flex flex-col md:flex-row items-center justify-between gap-6 shadow-elevation">
              <div className="space-y-2 text-center md:text-left">
                <div className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-white/90">
                  <CheckCircle2 className="w-4 h-4" /> Instant Confirmation • Zero Wait
                </div>
                <h2 className="font-editorial text-2xl md:text-3xl font-bold tracking-tight">
                  Ready for Your Next Salon Ritual?
                </h2>
                <p className="text-xs sm:text-sm text-primary-foreground/90 max-w-xl">
                  Pick your treatment, choose a stylist and open time slot, and confirm from your
                  phone in under a minute.
                </p>
              </div>
              <Link
                href={defaultBookingHref}
                onClick={(e) => handleBookClick(e, defaultBookingHref)}
                className="w-full sm:w-auto shrink-0 inline-flex items-center justify-center gap-2 px-6 py-3.5 rounded-xl bg-white text-slate-900 font-bold text-sm shadow-card hover:bg-white/95 transition-colors"
              >
                <span>Book Appointment Now</span>
                <ArrowRight className="w-4 h-4" />
              </Link>
            </div>
          </div>
        </section>
      </main>

      {/* Pure Customer Footer — padded at bottom on mobile so sticky bar never overlaps */}
      <footer className="border-t border-border bg-card py-8 pb-24 md:pb-8">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 flex flex-col sm:flex-row items-center justify-between gap-4 text-xs text-muted-foreground">
          <p>© 2026 Salon360 Atelier. Luxury Hair, Skin &amp; Bridal Studio.</p>
          <div className="flex flex-wrap items-center justify-center gap-5 font-medium">
            <a href="#services" className="hover:text-foreground transition-colors">
              Services
            </a>
            <a href="#gallery" className="hover:text-foreground transition-colors">
              Lookbook
            </a>
            <a href="#reviews" className="hover:text-foreground transition-colors">
              Reviews
            </a>
            <a href="#locations" className="hover:text-foreground transition-colors">
              Studios
            </a>
            <Link
              href={defaultBookingHref}
              onClick={(e) => handleBookClick(e, defaultBookingHref)}
              className="text-primary font-semibold hover:underline"
            >
              Book Appointment
            </Link>
          </div>
        </div>
      </footer>

      {/* Sticky Mobile Bottom Booking Bar ("ph booking" experience) */}
      <div className="md:hidden fixed inset-x-0 bottom-0 z-40 border-t border-border bg-card/95 backdrop-blur-md px-3.5 py-2.5 shadow-elevation">
        <div className="flex items-center justify-between gap-3">
          <div className="min-w-0">
            <p className="text-[11px] font-bold text-foreground truncate">
              {activeBranch ? activeBranch.name : "Salon360 Atelier"}
            </p>
            <p className="text-[10px] text-muted-foreground truncate">
              {customer
                ? `Wallet: ₹${Number(customer.wallet_balance || 0).toLocaleString("en-IN")}`
                : "4.9★ • Live stylist slots today"}
            </p>
          </div>
          <Link
            href={defaultBookingHref}
            onClick={(e) => handleBookClick(e, defaultBookingHref)}
            className="shrink-0 inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl bg-primary text-primary-foreground text-xs font-bold shadow-subtle active:scale-[0.98] transition-transform min-h-[42px]"
          >
            <Calendar className="w-3.5 h-3.5" />
            <span>Book Now</span>
          </Link>
        </div>
      </div>

      {/* Interactive Lookbook Lightbox Modal */}
      {lightboxIdx !== null && GALLERY_ITEMS[lightboxIdx] && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 backdrop-blur-sm p-4"
          onClick={() => setLightboxIdx(null)}
        >
          <div
            className="relative w-full max-w-2xl rounded-3xl overflow-hidden border border-border bg-card shadow-elevation"
            onClick={(e) => e.stopPropagation()}
          >
            <button
              type="button"
              onClick={() => setLightboxIdx(null)}
              aria-label="Close lookbook preview"
              className="absolute top-3.5 right-3.5 z-10 w-9 h-9 rounded-full bg-black/60 text-white flex items-center justify-center hover:bg-black/80"
            >
              <X className="w-4 h-4" />
            </button>

            <div className="relative aspect-[4/3] bg-black">
              <img
                src={GALLERY_ITEMS[lightboxIdx].src}
                alt={GALLERY_ITEMS[lightboxIdx].title}
                className="w-full h-full object-cover"
              />
              <button
                type="button"
                aria-label="Previous image"
                onClick={() =>
                  setLightboxIdx((prev) =>
                    prev === null ? 0 : (prev - 1 + GALLERY_ITEMS.length) % GALLERY_ITEMS.length
                  )
                }
                className="absolute left-3 top-1/2 -translate-y-1/2 w-9 h-9 rounded-full bg-black/55 text-white flex items-center justify-center hover:bg-black/80"
              >
                <ChevronLeft className="w-5 h-5" />
              </button>
              <button
                type="button"
                aria-label="Next image"
                onClick={() =>
                  setLightboxIdx((prev) => (prev === null ? 0 : (prev + 1) % GALLERY_ITEMS.length))
                }
                className="absolute right-3 top-1/2 -translate-y-1/2 w-9 h-9 rounded-full bg-black/55 text-white flex items-center justify-center hover:bg-black/80"
              >
                <ChevronRight className="w-5 h-5" />
              </button>
            </div>

            <div className="p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
              <div className="space-y-1">
                <span className="text-[11px] font-bold uppercase tracking-wider text-primary">
                  {GALLERY_ITEMS[lightboxIdx].badge}
                </span>
                <h3 className="text-base font-bold text-foreground">
                  {GALLERY_ITEMS[lightboxIdx].title}
                </h3>
                <p className="text-xs text-muted-foreground">
                  {GALLERY_ITEMS[lightboxIdx].subtitle}
                </p>
              </div>
              <Link
                href={defaultBookingHref}
                onClick={(e) => {
                  setLightboxIdx(null);
                  handleBookClick(e, defaultBookingHref);
                }}
                className="shrink-0 inline-flex items-center justify-center gap-2 px-5 py-2.5 rounded-xl bg-primary text-primary-foreground text-xs font-bold"
              >
                Book This Experience <ArrowRight className="w-3.5 h-3.5" />
              </Link>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
