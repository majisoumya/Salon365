"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ArrowRight,
  Award,
  Calendar,
  Check,
  ChevronLeft,
  ChevronRight,
  Clock,
  Crown,
  Flame,
  Heart,
  LogOut,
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
  Wallet,
  X,
} from "lucide-react";
import { useCustomerAuth } from "@/lib/customer-auth-context";
import {
  fetchPublicBranchesCached,
  fetchPublicCatalogCached,
  fetchPublicStaffCached,
} from "@/lib/public-data-cache";

// ============================================================================
// TYPES
// ============================================================================

interface BranchSummary {
  id: string;
  name: string;
  code: string;
  address: string;
  city: string;
  phone: string;
  timezone: string;
  public_slug?: string;
}

interface CatalogService {
  id: string;
  name: string;
  description?: string | null;
  category_id?: string | null;
  category_name?: string | null;
  duration_min: number;
  base_price: string;
  advance_type: string;
  advance_value: string;
}

interface CatalogCategory {
  id: string;
  name: string;
  description?: string | null;
  sort_order: number;
  services: CatalogService[];
}

interface StaffProfile {
  staff_id: string;
  display_name: string;
  designation: string;
  photo_url?: string | null;
}

// ============================================================================
// STATIC SHOWCASE DATA (VERIFIED IMAGES IN /public/images/)
// ============================================================================

const HERO_DECK = [
  {
    id: "lounge",
    tag: "Flagship Atelier",
    title: "The Rose & Ivory Lounge",
    subtitle: "Private consultation suites & artisanal espresso bar",
    image: "/images/hero-salon.jpg",
    badge: "4.9★ Rated Sanctuary",
    accent: "from-rose-500/80 to-pink-600/80",
  },
  {
    id: "hair",
    tag: "Hair Couture",
    title: "Dimensional Balayage & Silk",
    subtitle: "Ammonia-free glossing, keratin & precision cuts",
    image: "/images/gallery-hair.jpg",
    badge: "Master Stylists",
    accent: "from-amber-500/80 to-rose-500/80",
  },
  {
    id: "spa",
    tag: "Botanical Spa",
    title: "Glass-Skin & Scalp Rituals",
    subtitle: "Cold-pressed botanicals & lymphatic renewal",
    image: "/images/gallery-spa.jpg",
    badge: "Pure Calm",
    accent: "from-emerald-600/80 to-teal-500/80",
  },
  {
    id: "bridal",
    tag: "Bridal Suite",
    title: "Royal Bridal Trousseau",
    subtitle: "HD airbrush artistry & pre-wedding radiance",
    image: "/images/gallery-bridal.jpg",
    badge: "Private VIP Room",
    accent: "from-fuchsia-600/80 to-rose-500/80",
  },
];

const MARQUEE_RITUALS = [
  "Dimensional Balayage",
  "Keratin Silk Infusion",
  "Glass-Skin HydraFacial",
  "Royal Bridal Studio",
  "Botanical Scalp Spa",
  "Precision Hair Couture",
  "Gel & Chrome Nail Bar",
  "Instant Online Slot Lock",
];

const LOOKBOOK_GALLERY = [
  {
    id: "g1",
    category: "Salon Interior",
    title: "Sunlight Styling Atelier",
    caption: "Warm ivory stone, rose-gold mirrors, and zero reception wait.",
    image: "/images/hero-salon.jpg",
    duration: "Walk-in & Online",
  },
  {
    id: "g2",
    category: "Hair Artistry",
    title: "Lived-In Balayage & Blowout",
    caption: "Hand-painted ribbons finished with bond-building silk glaze.",
    image: "/images/gallery-hair.jpg",
    duration: "90 – 150 min",
  },
  {
    id: "g3",
    category: "Spa & Skin",
    title: "Botanical Glow Facial",
    caption: "Deep ultrasonic cleanse with aromatic steam & jade sculpting.",
    image: "/images/gallery-spa.jpg",
    duration: "60 min",
  },
  {
    id: "g4",
    category: "Bridal & Nails",
    title: "Bespoke Bridal Artistry",
    caption: "Luminous long-wear complexion, floral pinning & nail couture.",
    image: "/images/gallery-bridal.jpg",
    duration: "Custom Package",
  },
];

const GUEST_REVIEWS = [
  {
    name: "Ananya Verma",
    service: "Balayage & Gloss",
    category: "Hair",
    rating: 5,
    quote:
      "Booked from my phone in 30 seconds. The 3D-like shine on my balayage lasted months and the salon feels like a sunlit resort.",
  },
  {
    name: "Meera Kapoor",
    service: "Botanical HydraFacial",
    category: "Spa & Skin",
    rating: 5,
    quote:
      "Spotless light-filled treatment suites, zero pushy upsells, and my wallet credit applied automatically at checkout.",
  },
  {
    name: "Riya Malhotra",
    service: "Bridal Trial & Hair",
    category: "Bridal",
    rating: 5,
    quote:
      "My stylist matched my lehenga palette effortlessly. Having live slot confirmation on mobile saved me so much wedding stress.",
  },
];

// ============================================================================
// INTERACTIVE 3D TILT & REVEAL PRIMITIVES
// ============================================================================

function Tilt3D({
  children,
  className = "",
  intensity = 10,
}: {
  children: React.ReactNode;
  className?: string;
  intensity?: number;
}) {
  const ref = useRef<HTMLDivElement | null>(null);
  const [transform, setTransform] = useState(
    "perspective(1100px) rotateX(0deg) rotateY(0deg) scale3d(1,1,1)"
  );
  const [glare, setGlare] = useState({ x: 50, y: 50, opacity: 0 });

  const handleMove = (e: React.MouseEvent<HTMLDivElement>) => {
    if (!ref.current) return;
    const rect = ref.current.getBoundingClientRect();
    const px = (e.clientX - rect.left) / rect.width;
    const py = (e.clientY - rect.top) / rect.height;
    const rotateY = (px - 0.5) * intensity * 2;
    const rotateX = (0.5 - py) * intensity * 2;
    setTransform(
      `perspective(1100px) rotateX(${rotateX.toFixed(2)}deg) rotateY(${rotateY.toFixed(
        2
      )}deg) scale3d(1.02,1.02,1.02)`
    );
    setGlare({ x: px * 100, y: py * 100, opacity: 0.28 });
  };

  const handleLeave = () => {
    setTransform(
      "perspective(1100px) rotateX(0deg) rotateY(0deg) scale3d(1,1,1)"
    );
    setGlare((prev) => ({ ...prev, opacity: 0 }));
  };

  return (
    <div
      ref={ref}
      onMouseMove={handleMove}
      onMouseLeave={handleLeave}
      style={{
        transform,
        transition: "transform 0.35s cubic-bezier(0.22, 1, 0.36, 1)",
        transformStyle: "preserve-3d",
      }}
      className={`relative will-change-transform ${className}`}
    >
      {children}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 rounded-[inherit] transition-opacity duration-300"
        style={{
          opacity: glare.opacity,
          background: `radial-gradient(circle at ${glare.x}% ${glare.y}%, rgba(255,255,255,0.75), transparent 60%)`,
        }}
      />
    </div>
  );
}

function RevealOnScroll({
  children,
  className = "",
  delayMs = 0,
}: {
  children: React.ReactNode;
  className?: string;
  delayMs?: number;
}) {
  const ref = useRef<HTMLDivElement | null>(null);
  const [visible, setVisible] = useState(false);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const obs = new IntersectionObserver(
      (entries) => {
        if (entries[0]?.isIntersecting) {
          setVisible(true);
          obs.disconnect();
        }
      },
      { threshold: 0.12 }
    );
    obs.observe(el);
    return () => obs.disconnect();
  }, []);

  return (
    <div
      ref={ref}
      style={{
        transitionDelay: `${delayMs}ms`,
      }}
      className={`transition-all duration-700 ease-out ${
        visible
          ? "opacity-100 translate-y-0 scale-100"
          : "opacity-0 translate-y-7 scale-[0.98]"
      } ${className}`}
    >
      {children}
    </div>
  );
}

// ============================================================================
// MAIN LANDING PAGE
// ============================================================================

export default function SalonLandingPage() {
  const router = useRouter();
  const { customer, openAuthModal, logout } = useCustomerAuth();
  const isAuthenticated = Boolean(customer);
  const walletBalance = customer?.wallet_balance || "0";

  // Dynamic public salon data
  const [branches, setBranches] = useState<BranchSummary[]>([]);
  const [selectedBranchId, setSelectedBranchId] = useState<string>("");
  const [categories, setCategories] = useState<CatalogCategory[]>([]);
  const [staff, setStaff] = useState<StaffProfile[]>([]);
  const [loadingCatalog, setLoadingCatalog] = useState(true);

  // Hero 3D card deck & interactive UI state
  const [activeDeckIdx, setActiveDeckIdx] = useState(0);
  const [heroServiceId, setHeroServiceId] = useState("");
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  // Services explorer state
  const [selectedCategory, setSelectedCategory] = useState<string>("all");
  const [serviceSearch, setServiceSearch] = useState("");
  const [quickFilter, setQuickFilter] = useState<
    "all" | "express" | "under1500" | "luxury"
  >("all");
  const [showAllMobileServices, setShowAllMobileServices] = useState(false);

  // Lookbook & reviews state
  const [galleryFilter, setGalleryFilter] = useState<string>("All");
  const [lightboxIdx, setLightboxIdx] = useState<number | null>(null);
  const [reviewFilter, setReviewFilter] = useState<string>("All");

  // Auto-cycle 3D hero deck every 5s
  useEffect(() => {
    const id = setInterval(() => {
      setActiveDeckIdx((prev) => (prev + 1) % HERO_DECK.length);
    }, 5200);
    return () => clearInterval(id);
  }, []);

  // Load branches
  useEffect(() => {
    let active = true;
    fetchPublicBranchesCached()
      .then((list: BranchSummary[]) => {
        if (!active) return;
        setBranches(list || []);
        if (list?.length && !selectedBranchId) {
          setSelectedBranchId(list[0].id);
        }
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [selectedBranchId]);

  // Load catalog & staff for selected branch
  useEffect(() => {
    if (!selectedBranchId) return;
    let active = true;
    setLoadingCatalog(true);
    Promise.all([
      fetchPublicCatalogCached(selectedBranchId).catch(() => ({ categories: [] })),
      fetchPublicStaffCached(selectedBranchId).catch(() => []),
    ]).then(([catalog, staffList]) => {
      if (!active) return;
      const cats: CatalogCategory[] = catalog?.categories || [];
      setCategories(cats);
      setStaff(Array.isArray(staffList) ? staffList : []);
      const firstSvc = cats.flatMap((c) => c.services)[0];
      if (firstSvc) setHeroServiceId(firstSvc.id);
      setLoadingCatalog(false);
    });
    return () => {
      active = false;
    };
  }, [selectedBranchId]);

  const selectedBranch = useMemo(
    () => branches.find((b) => b.id === selectedBranchId) || branches[0],
    [branches, selectedBranchId]
  );

  const bookBasePath = useMemo(() => {
    if (selectedBranch?.public_slug) {
      return `/b/${selectedBranch.public_slug}/book`;
    }
    return "/book";
  }, [selectedBranch]);

  const allServices = useMemo(
    () => categories.flatMap((c) => c.services || []),
    [categories]
  );

  const filteredServices = useMemo(() => {
    let list =
      selectedCategory === "all"
        ? allServices
        : categories.find((c) => c.id === selectedCategory)?.services || [];

    if (serviceSearch.trim()) {
      const q = serviceSearch.trim().toLowerCase();
      list = list.filter(
        (s) =>
          s.name.toLowerCase().includes(q) ||
          (s.description || "").toLowerCase().includes(q) ||
          (s.category_name || "").toLowerCase().includes(q)
      );
    }

    if (quickFilter === "express") {
      list = list.filter((s) => s.duration_min <= 45);
    } else if (quickFilter === "under1500") {
      list = list.filter((s) => Number(s.base_price) <= 1500);
    } else if (quickFilter === "luxury") {
      list = list.filter((s) => Number(s.base_price) >= 1800);
    }

    return list;
  }, [allServices, categories, selectedCategory, serviceSearch, quickFilter]);

  const visibleServices = useMemo(() => {
    if (showAllMobileServices) return filteredServices;
    return filteredServices.slice(0, 8);
  }, [filteredServices, showAllMobileServices]);

  const filteredGallery = useMemo(() => {
    if (galleryFilter === "All") return LOOKBOOK_GALLERY;
    return LOOKBOOK_GALLERY.filter((g) => g.category === galleryFilter);
  }, [galleryFilter]);

  const filteredReviews = useMemo(() => {
    if (reviewFilter === "All") return GUEST_REVIEWS;
    return GUEST_REVIEWS.filter((r) => r.category === reviewFilter);
  }, [reviewFilter]);

  const handleBookClick = (
    e: React.MouseEvent,
    targetUrl: string = bookBasePath
  ) => {
    if (!isAuthenticated) {
      e.preventDefault();
      openAuthModal("login", targetUrl);
      return;
    }
    router.push(targetUrl);
  };

  const handleQuickHeroBook = (e: React.FormEvent) => {
    e.preventDefault();
    const url = heroServiceId
      ? `${bookBasePath}?service=${encodeURIComponent(heroServiceId)}`
      : bookBasePath;
    if (!isAuthenticated) {
      openAuthModal("login", url);
      return;
    }
    router.push(url);
  };

  const formatPrice = (val: string | number) => {
    const n = Number(val);
    if (Number.isNaN(n)) return "₹0";
    return `₹${n.toLocaleString("en-IN")}`;
  };

  const activeDeck = HERO_DECK[activeDeckIdx] || HERO_DECK[0];

  return (
    <div className="min-h-screen bg-[#FCF9F5] text-[#1D1518] relative overflow-x-hidden selection:bg-rose-200 selection:text-rose-950">
      {/* ====================================================================
          AMBIENT LIGHT-LUXURY 3D GRADIENT MESH & ORBS
      ==================================================================== */}
      <div
        aria-hidden="true"
        className="pointer-events-none fixed inset-0 -z-10 overflow-hidden"
      >
        <div className="absolute -top-32 -left-24 w-[420px] h-[420px] rounded-full bg-rose-200/50 blur-[100px] animate-float-orb" />
        <div className="absolute top-[22%] -right-28 w-[460px] h-[460px] rounded-full bg-amber-100/70 blur-[110px] animate-float-orb-reverse" />
        <div className="absolute bottom-[-10%] left-[25%] w-[520px] h-[380px] rounded-full bg-pink-100/60 blur-[120px] animate-float-orb" />
        <div className="absolute inset-0 bg-luxury-grid opacity-55" />
      </div>

      {/* ====================================================================
          TOP LUMINOUS ANNOUNCEMENT BAR
      ==================================================================== */}
      <div className="bg-gradient-to-r from-rose-600 via-pink-600 to-rose-500 text-white text-[11px] sm:text-xs font-medium py-2 px-4 text-center relative overflow-hidden">
        <div className="max-w-7xl mx-auto flex items-center justify-center gap-2 sm:gap-4 flex-wrap">
          <span className="inline-flex items-center gap-1.5">
            <span className="relative flex h-2 w-2">
              <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-white opacity-75" />
              <span className="relative inline-flex rounded-full h-2 w-2 bg-white" />
            </span>
            Live Chair Availability
          </span>
          <span className="hidden sm:inline opacity-60">•</span>
          <span>Instant Mobile Booking &amp; Zero Reception Wait</span>
          <span className="hidden sm:inline opacity-60">•</span>
          <span className="hidden md:inline">
            Redeem Wallet Credits &amp; Coupons Online
          </span>
        </div>
      </div>

      {/* ====================================================================
          STICKY LIGHT GLASS NAVBAR
      ==================================================================== */}
      <header className="sticky top-0 z-40 glass-light border-b border-rose-100/80 shadow-[0_8px_30px_rgba(30,15,20,0.04)]">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 h-16 sm:h-[72px] flex items-center justify-between gap-3">
          {/* Brand */}
          <Link
            href="/"
            className="flex items-center gap-2.5 min-w-0 group"
          >
            <div className="w-10 h-10 rounded-2xl bg-gradient-to-br from-rose-500 to-pink-600 text-white flex items-center justify-center shadow-lg shadow-rose-500/25 transition-transform duration-500 group-hover:rotate-12 group-hover:scale-105 shrink-0">
              <Scissors className="w-5 h-5" />
            </div>
            <div className="min-w-0">
              <p className="font-editorial text-lg sm:text-xl font-bold tracking-tight text-[#1D1518] truncate">
                Salon<span className="text-rose-600">360</span>
              </p>
              <p className="text-[10px] uppercase tracking-[0.2em] text-rose-700/70 font-semibold hidden sm:block">
                Maison de Beauté
              </p>
            </div>
          </Link>

          {/* Desktop Navigation */}
          <nav className="hidden lg:flex items-center gap-7 text-sm font-medium text-[#4A3B40]">
            <a
              href="#services"
              className="hover:text-rose-600 transition-colors"
            >
              Rituals &amp; Menu
            </a>
            <a
              href="#stylists"
              className="hover:text-rose-600 transition-colors"
            >
              Master Stylists
            </a>
            <a
              href="#gallery"
              className="hover:text-rose-600 transition-colors"
            >
              Lookbook
            </a>
            <a
              href="#reviews"
              className="hover:text-rose-600 transition-colors"
            >
              Reviews
            </a>
            <a
              href="#locations"
              className="hover:text-rose-600 transition-colors"
            >
              Studios
            </a>
          </nav>

          {/* Actions */}
          <div className="flex items-center gap-2 sm:gap-3 shrink-0">
            {branches.length > 1 && (
              <div className="hidden xl:flex items-center gap-1.5 bg-white border border-rose-100 rounded-full px-3 py-1.5 shadow-sm">
                <MapPin className="w-3.5 h-3.5 text-rose-500 shrink-0" />
                <select
                  aria-label="Select salon branch"
                  value={selectedBranchId}
                  onChange={(e) => setSelectedBranchId(e.target.value)}
                  className="bg-transparent text-xs font-semibold text-[#1D1518] focus:outline-none cursor-pointer"
                >
                  {branches.map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.name}
                    </option>
                  ))}
                </select>
              </div>
            )}

            {isAuthenticated && customer ? (
              <div className="flex items-center gap-2">
                <Link
                  href="/account"
                  className="inline-flex items-center gap-2 rounded-full bg-rose-50 border border-rose-200/80 px-3 py-1.5 text-xs font-semibold text-rose-800 hover:bg-rose-100 transition-colors"
                >
                  <Wallet className="w-3.5 h-3.5 text-rose-600" />
                  <span className="hidden sm:inline">{customer.full_name.split(" ")[0]}</span>
                  <span className="px-1.5 py-0.5 rounded-full bg-white text-rose-700 font-bold shadow-sm">
                    {formatPrice(walletBalance)}
                  </span>
                </Link>
                <button
                  onClick={() => logout()}
                  title="Sign out"
                  className="hidden sm:inline-flex p-2 rounded-full border border-rose-100 bg-white text-[#6D5A60] hover:text-rose-600 hover:border-rose-200 transition-colors"
                >
                  <LogOut className="w-4 h-4" />
                </button>
              </div>
            ) : (
              <button
                onClick={() => openAuthModal("login")}
                className="inline-flex items-center gap-1.5 rounded-full border border-rose-200 bg-white px-3.5 py-2 text-xs sm:text-sm font-semibold text-[#1D1518] hover:border-rose-300 hover:bg-rose-50/70 transition-all shadow-sm"
              >
                <User className="w-3.5 h-3.5 text-rose-600" />
                <span>Sign In</span>
              </button>
            )}

            <button
              onClick={(e) => handleBookClick(e, bookBasePath)}
              className="hidden sm:inline-flex btn-shimmer items-center gap-2 rounded-full bg-gradient-to-r from-rose-600 to-pink-600 text-white px-5 py-2.5 text-sm font-semibold shadow-lg shadow-rose-500/25 hover:shadow-xl hover:shadow-rose-500/35 hover:-translate-y-0.5 transition-all"
            >
              <span>Book Now</span>
              <ArrowRight className="w-4 h-4" />
            </button>

            <button
              onClick={() => setMobileMenuOpen((v) => !v)}
              aria-label="Toggle menu"
              className="lg:hidden p-2 rounded-xl border border-rose-100 bg-white text-[#1D1518] shadow-sm"
            >
              {mobileMenuOpen ? (
                <X className="w-5 h-5" />
              ) : (
                <Menu className="w-5 h-5" />
              )}
            </button>
          </div>
        </div>

        {/* Mobile Slide Drawer */}
        {mobileMenuOpen && (
          <div className="lg:hidden border-t border-rose-100 bg-white/95 backdrop-blur-xl px-4 py-4 space-y-3 animate-rise-reveal">
            {branches.length > 0 && (
              <div className="flex items-center gap-2 rounded-xl bg-rose-50/70 border border-rose-100 px-3 py-2.5">
                <MapPin className="w-4 h-4 text-rose-600 shrink-0" />
                <select
                  value={selectedBranchId}
                  onChange={(e) => setSelectedBranchId(e.target.value)}
                  className="w-full bg-transparent text-sm font-semibold text-[#1D1518] focus:outline-none"
                >
                  {branches.map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.name} — {b.city}
                    </option>
                  ))}
                </select>
              </div>
            )}
            <div className="grid grid-cols-2 gap-2 text-sm font-medium">
              {[
                { label: "Rituals & Menu", href: "#services" },
                { label: "Master Stylists", href: "#stylists" },
                { label: "Lookbook", href: "#gallery" },
                { label: "Guest Reviews", href: "#reviews" },
              ].map((item) => (
                <a
                  key={item.href}
                  href={item.href}
                  onClick={() => setMobileMenuOpen(false)}
                  className="px-3 py-2.5 rounded-xl bg-[#FCF9F5] border border-rose-100/70 text-[#1D1518] hover:border-rose-300"
                >
                  {item.label}
                </a>
              ))}
            </div>
            {isAuthenticated && (
              <div className="flex items-center justify-between pt-2 border-t border-rose-100">
                <Link
                  href="/account"
                  onClick={() => setMobileMenuOpen(false)}
                  className="text-sm font-semibold text-rose-700"
                >
                  My Profile &amp; Wallet ({formatPrice(walletBalance)})
                </Link>
                <button
                  onClick={() => {
                    setMobileMenuOpen(false);
                    logout();
                  }}
                  className="text-xs font-semibold text-[#6D5A60]"
                >
                  Sign Out
                </button>
              </div>
            )}
          </div>
        )}
      </header>

      {/* ====================================================================
          HERO SECTION: LIGHT LUXURY + 3D PERSPECTIVE DECK + EXPRESS BOOKER
      ==================================================================== */}
      <section className="relative pt-8 pb-14 sm:pt-14 sm:pb-20 px-4 sm:px-6 overflow-hidden">
        <div className="max-w-7xl mx-auto grid lg:grid-cols-12 gap-10 lg:gap-12 items-center">
          {/* Left Column: Editorial Headline + Interactive Express Booking Box */}
          <div className="lg:col-span-6 space-y-6 animate-rise-reveal">
            <div className="inline-flex items-center gap-2 rounded-full bg-white border border-rose-200/80 px-3.5 py-1.5 shadow-sm">
              <Sparkles className="w-3.5 h-3.5 text-rose-500 animate-pulse" />
              <span className="text-[11px] sm:text-xs font-bold uppercase tracking-[0.14em] text-rose-700">
                Bespoke Hair, Skin &amp; Bridal Sanctuary
              </span>
            </div>

            <h1 className="font-editorial text-4xl sm:text-5xl lg:text-[3.6rem] font-bold leading-[1.06] text-[#1D1518]">
              Luminous Beauty,{" "}
              <span className="relative inline-block text-transparent bg-clip-text bg-gradient-to-r from-rose-600 via-pink-500 to-amber-600">
                Sculpted in Light
                <svg
                  aria-hidden="true"
                  viewBox="0 0 240 12"
                  className="absolute -bottom-1.5 left-0 w-full h-2.5 text-rose-300"
                  fill="none"
                >
                  <path
                    d="M2 9C60 2 180 2 238 9"
                    stroke="currentColor"
                    strokeWidth="3.5"
                    strokeLinecap="round"
                  />
                </svg>
              </span>
            </h1>

            <p className="text-base sm:text-lg text-[#5C4B51] max-w-xl leading-relaxed">
              Step into sunlit styling suites, botanical facial rooms, and master
              color artistry. Pick your ritual, lock your live chair slot on your
              phone in seconds, and walk straight in.
            </p>

            {/* 3D Floating Express Booking Card */}
            <Tilt3D intensity={6}>
              <form
                onSubmit={handleQuickHeroBook}
                className="rounded-3xl bg-white/95 border border-rose-100 p-4 sm:p-5 shadow-[0_24px_60px_-20px_rgba(190,64,98,0.22)] space-y-3"
              >
                <div className="flex items-center justify-between text-xs font-semibold text-rose-700">
                  <span className="inline-flex items-center gap-1.5">
                    <Flame className="w-3.5 h-3.5 text-rose-500" />
                    Express 30-Second Phone Booking
                  </span>
                  <span className="text-[#6D5A60] font-medium">
                    Instant Confirmation
                  </span>
                </div>

                <div className="grid sm:grid-cols-2 gap-2.5">
                  <div className="rounded-2xl bg-[#FCF9F5] border border-rose-100 px-3.5 py-2.5 focus-within:border-rose-400 transition-colors">
                    <label className="block text-[10px] font-bold uppercase tracking-wider text-[#7A666D] mb-0.5">
                      1. Choose Studio
                    </label>
                    <select
                      value={selectedBranchId}
                      onChange={(e) => setSelectedBranchId(e.target.value)}
                      className="w-full bg-transparent text-sm font-semibold text-[#1D1518] focus:outline-none"
                    >
                      {branches.length === 0 ? (
                        <option value="">Loading studios...</option>
                      ) : (
                        branches.map((b) => (
                          <option key={b.id} value={b.id}>
                            {b.name} ({b.city})
                          </option>
                        ))
                      )}
                    </select>
                  </div>

                  <div className="rounded-2xl bg-[#FCF9F5] border border-rose-100 px-3.5 py-2.5 focus-within:border-rose-400 transition-colors">
                    <label className="block text-[10px] font-bold uppercase tracking-wider text-[#7A666D] mb-0.5">
                      2. Pick Treatment
                    </label>
                    <select
                      value={heroServiceId}
                      onChange={(e) => setHeroServiceId(e.target.value)}
                      className="w-full bg-transparent text-sm font-semibold text-[#1D1518] focus:outline-none"
                    >
                      {allServices.length === 0 ? (
                        <option value="">Explore all rituals</option>
                      ) : (
                        allServices.map((s) => (
                          <option key={s.id} value={s.id}>
                            {s.name} — {formatPrice(s.base_price)}
                          </option>
                        ))
                      )}
                    </select>
                  </div>
                </div>

                <button
                  type="submit"
                  className="btn-shimmer w-full rounded-2xl bg-gradient-to-r from-rose-600 via-pink-600 to-rose-500 text-white py-3.5 px-6 font-bold text-sm sm:text-base flex items-center justify-center gap-2 shadow-lg shadow-rose-500/30 hover:shadow-xl hover:shadow-rose-500/40 active:scale-[0.99] transition-all"
                >
                  <Calendar className="w-4 h-4" />
                  <span>Check Live Stylist Slots</span>
                  <ArrowRight className="w-4 h-4" />
                </button>
              </form>
            </Tilt3D>

            {/* Trust Stats */}
            <div className="grid grid-cols-3 gap-3 pt-1">
              {[
                { value: "4.9★", label: "2,400+ Guest Reviews" },
                { value: "100%", label: "Live Slot Lock" },
                { value: "0 Min", label: "Reception Wait" },
              ].map((stat) => (
                <div
                  key={stat.label}
                  className="rounded-2xl bg-white/85 border border-rose-100/80 px-3 py-3 text-center shadow-sm"
                >
                  <p className="font-editorial text-lg sm:text-xl font-bold text-rose-600">
                    {stat.value}
                  </p>
                  <p className="text-[11px] font-medium text-[#6D5A60] leading-tight mt-0.5">
                    {stat.label}
                  </p>
                </div>
              ))}
            </div>
          </div>

          {/* Right Column: Interactive 3D Stacked Card Showcase */}
          <div className="lg:col-span-6 perspective-1200">
            <div className="relative mx-auto max-w-[520px] pt-4 pb-8">
              {/* Rotating Orbital Seal */}
              <div className="hidden sm:flex absolute -top-3 -right-3 z-30 w-24 h-24 rounded-full bg-white/95 border border-rose-200 shadow-xl items-center justify-center animate-float-3d">
                <div className="relative w-20 h-20 rounded-full border border-dashed border-rose-400/70 flex items-center justify-center animate-spin-orbital">
                  <Sparkles className="w-5 h-5 text-rose-500" />
                </div>
                <div className="absolute inset-0 flex flex-col items-center justify-center text-center">
                  <span className="text-[9px] font-extrabold uppercase tracking-widest text-rose-600">
                    Live
                  </span>
                  <span className="text-[10px] font-bold text-[#1D1518]">
                    Booking
                  </span>
                </div>
              </div>

              {/* 3D Layered Deck */}
              <div className="relative h-[400px] sm:h-[470px] preserve-3d">
                {HERO_DECK.map((item, idx) => {
                  const offset =
                    (idx - activeDeckIdx + HERO_DECK.length) % HERO_DECK.length;
                  const isFront = offset === 0;
                  const translateZ = -offset * 46;
                  const translateX = offset * 18;
                  const translateY = offset * 10;
                  const rotateY = offset === 0 ? 0 : -offset * 4;
                  const opacity = offset > 2 ? 0 : 1 - offset * 0.16;

                  return (
                    <div
                      key={item.id}
                      onClick={() => setActiveDeckIdx(idx)}
                      style={{
                        transform: `translate3d(${translateX}px, ${translateY}px, ${translateZ}px) rotateY(${rotateY}deg)`,
                        zIndex: HERO_DECK.length - offset,
                        opacity,
                        transition:
                          "transform 0.75s cubic-bezier(0.22, 1, 0.36, 1), opacity 0.6s ease",
                      }}
                      className={`absolute inset-0 rounded-[2rem] overflow-hidden border-2 border-white shadow-[0_30px_70px_-20px_rgba(30,15,20,0.25)] cursor-pointer ${
                        isFront ? "ring-1 ring-rose-200" : ""
                      }`}
                    >
                      <img
                        src={item.image}
                        alt={item.title}
                        className="w-full h-full object-cover transition-transform duration-700 hover:scale-105"
                      />
                      <div className="absolute inset-0 bg-gradient-to-t from-[#1D1518]/85 via-[#1D1518]/20 to-transparent" />

                      <div className="absolute top-4 left-4 right-4 flex items-center justify-between">
                        <span
                          className={`inline-flex items-center gap-1.5 rounded-full bg-gradient-to-r ${item.accent} backdrop-blur-md text-white px-3.5 py-1 text-xs font-bold shadow-md`}
                        >
                          <Crown className="w-3.5 h-3.5" />
                          {item.tag}
                        </span>
                        <span className="rounded-full bg-white/90 text-[#1D1518] px-3 py-1 text-[11px] font-bold shadow">
                          {item.badge}
                        </span>
                      </div>

                      <div className="absolute bottom-5 left-5 right-5 text-white">
                        <p className="font-editorial text-2xl sm:text-3xl font-bold leading-tight">
                          {item.title}
                        </p>
                        <p className="text-xs sm:text-sm text-white/85 mt-1">
                          {item.subtitle}
                        </p>
                      </div>
                    </div>
                  );
                })}
              </div>

              {/* Deck Switcher Thumbnails */}
              <div className="mt-5 grid grid-cols-4 gap-2.5">
                {HERO_DECK.map((item, idx) => {
                  const active = idx === activeDeckIdx;
                  return (
                    <button
                      key={item.id}
                      onClick={() => setActiveDeckIdx(idx)}
                      className={`group rounded-2xl p-1.5 bg-white border transition-all duration-300 text-left ${
                        active
                          ? "border-rose-500 shadow-md shadow-rose-500/15 -translate-y-1"
                          : "border-rose-100 opacity-75 hover:opacity-100"
                      }`}
                    >
                      <div className="h-11 sm:h-12 rounded-xl overflow-hidden mb-1">
                        <img
                          src={item.image}
                          alt={item.tag}
                          className="w-full h-full object-cover group-hover:scale-110 transition-transform duration-500"
                        />
                      </div>
                      <p className="text-[10px] sm:text-[11px] font-bold text-[#1D1518] truncate px-0.5">
                        {item.tag}
                      </p>
                    </button>
                  );
                })}
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* ====================================================================
          INFINITE LUXURY MARQUEE RIBBON
      ==================================================================== */}
      <div className="border-y border-rose-100 bg-white/80 backdrop-blur-sm py-3.5 overflow-hidden">
        <div className="animate-marquee flex items-center gap-8">
          {[...MARQUEE_RITUALS, ...MARQUEE_RITUALS].map((label, i) => (
            <div
              key={`${label}-${i}`}
              className="flex items-center gap-8 shrink-0"
            >
              <span className="font-editorial text-sm sm:text-base font-semibold text-[#3B2B30] tracking-wide">
                {label}
              </span>
              <Sparkles className="w-3.5 h-3.5 text-rose-400" />
            </div>
          ))}
        </div>
      </div>

      {/* ====================================================================
          AUTHENTICATED GUEST WALLET & COUPONS BANNER
      ==================================================================== */}
      {isAuthenticated && customer && (
        <section className="max-w-7xl mx-auto px-4 sm:px-6 pt-8">
          <Tilt3D intensity={4}>
            <div className="rounded-3xl bg-gradient-to-r from-white via-rose-50/70 to-amber-50/60 border border-rose-200/80 p-5 sm:p-6 shadow-md flex flex-col md:flex-row md:items-center justify-between gap-4">
              <div className="space-y-1">
                <p className="text-xs font-bold uppercase tracking-wider text-rose-600">
                  Welcome back, {customer.full_name}
                </p>
                <p className="font-editorial text-xl font-bold text-[#1D1518]">
                  You have {formatPrice(walletBalance)} in Salon Wallet Credits
                  {customer.upcoming_bookings_count > 0
                    ? ` • ${customer.upcoming_bookings_count} upcoming booking${
                        customer.upcoming_bookings_count > 1 ? "s" : ""
                      }`
                    : ""}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2.5">
                <Link
                  href="/account"
                  className="rounded-full bg-white border border-rose-200 px-4 py-2 text-xs sm:text-sm font-semibold text-[#1D1518] hover:bg-rose-50 transition-colors"
                >
                  View Wallet &amp; Bookings
                </Link>
                <button
                  onClick={(e) => handleBookClick(e, bookBasePath)}
                  className="btn-shimmer rounded-full bg-rose-600 text-white px-5 py-2 text-xs sm:text-sm font-semibold shadow-md shadow-rose-500/25"
                >
                  Redeem on Next Booking
                </button>
              </div>
            </div>
          </Tilt3D>
        </section>
      )}

      {/* ====================================================================
          3-STEP 3D EXPERIENCE STRIP
      ==================================================================== */}
      <section className="max-w-7xl mx-auto px-4 sm:px-6 py-14 sm:py-16">
        <RevealOnScroll>
          <div className="grid md:grid-cols-3 gap-5">
            {[
              {
                step: "01",
                icon: Sparkles,
                title: "Curate Your Ritual",
                desc: "Browse transparent pricing, durations, and botanical treatments tailored for hair, skin, and bridal.",
                tone: "bg-rose-50 text-rose-600 border-rose-100",
              },
              {
                step: "02",
                icon: Calendar,
                title: "Lock Real-Time Chair",
                desc: "See live specialist slots for today or this week and reserve from your phone with zero back-and-forth.",
                tone: "bg-amber-50 text-amber-700 border-amber-100",
              },
              {
                step: "03",
                icon: ShieldCheck,
                title: "Arrive & Glow",
                desc: "Apply wallet credits or VIP coupons automatically and enjoy zero waiting at our reception lounge.",
                tone: "bg-emerald-50 text-emerald-700 border-emerald-100",
              },
            ].map((item, idx) => (
              <Tilt3D key={item.step} intensity={7}>
                <div
                  style={{ transitionDelay: `${idx * 80}ms` }}
                  className="h-full rounded-3xl bg-white border border-rose-100/90 p-6 shadow-[0_14px_40px_-20px_rgba(30,15,20,0.12)] flex flex-col justify-between"
                >
                  <div>
                    <div className="flex items-center justify-between mb-4">
                      <span
                        className={`w-11 h-11 rounded-2xl border flex items-center justify-center ${item.tone}`}
                      >
                        <item.icon className="w-5 h-5" />
                      </span>
                      <span className="font-editorial text-3xl font-bold text-rose-200">
                        {item.step}
                      </span>
                    </div>
                    <h3 className="font-editorial text-xl font-bold text-[#1D1518] mb-2">
                      {item.title}
                    </h3>
                    <p className="text-sm text-[#5C4B51] leading-relaxed">
                      {item.desc}
                    </p>
                  </div>
                </div>
              </Tilt3D>
            ))}
          </div>
        </RevealOnScroll>
      </section>

      {/* ====================================================================
          INTERACTIVE SERVICES MENU (#services)
      ==================================================================== */}
      <section
        id="services"
        className="max-w-7xl mx-auto px-4 sm:px-6 py-10 sm:py-14"
      >
        <RevealOnScroll>
          <div className="flex flex-col lg:flex-row lg:items-end justify-between gap-5 mb-8">
            <div className="space-y-2">
              <span className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-[0.18em] text-rose-600">
                <Scissors className="w-3.5 h-3.5" /> Curated Salon Menu
              </span>
              <h2 className="font-editorial text-3xl sm:text-4xl font-bold text-[#1D1518]">
                Signature Treatments &amp; Pricing
              </h2>
              <p className="text-sm sm:text-base text-[#5C4B51] max-w-2xl">
                Tap any treatment card to jump directly into live slot selection
                for{" "}
                <span className="font-semibold text-[#1D1518]">
                  {selectedBranch?.name || "your studio"}
                </span>
                .
              </p>
            </div>

            {/* Search Input */}
            <div className="relative w-full lg:w-80">
              <Search className="w-4 h-4 text-[#8C757D] absolute left-4 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={serviceSearch}
                onChange={(e) => setServiceSearch(e.target.value)}
                placeholder="Search keratin, facial, bridal..."
                className="w-full rounded-full bg-white border border-rose-200/80 pl-10 pr-4 py-2.5 text-sm text-[#1D1518] placeholder:text-[#9A858C] shadow-sm focus:outline-none focus:border-rose-400"
              />
            </div>
          </div>

          {/* Quick Filters & Horizontal Category Strip */}
          <div className="space-y-3 mb-7">
            <div className="flex items-center gap-2 overflow-x-auto no-scrollbar pb-1">
              {[
                { key: "all", label: "All Treatments" },
                { key: "express", label: "Express (≤45m)" },
                { key: "under1500", label: "Under ₹1,500" },
                { key: "luxury", label: "Signature Luxury" },
              ].map((f) => (
                <button
                  key={f.key}
                  onClick={() =>
                    setQuickFilter(
                      f.key as "all" | "express" | "under1500" | "luxury"
                    )
                  }
                  className={`shrink-0 rounded-full px-4 py-1.5 text-xs font-semibold border transition-all ${
                    quickFilter === f.key
                      ? "bg-[#1D1518] text-white border-[#1D1518] shadow-sm"
                      : "bg-white text-[#5C4B51] border-rose-100 hover:border-rose-300"
                  }`}
                >
                  {f.label}
                </button>
              ))}
            </div>

            {categories.length > 0 && (
              <div className="flex items-center gap-2 overflow-x-auto no-scrollbar pb-1">
                <button
                  onClick={() => setSelectedCategory("all")}
                  className={`shrink-0 rounded-full px-4 py-2 text-xs sm:text-sm font-semibold transition-all ${
                    selectedCategory === "all"
                      ? "bg-rose-600 text-white shadow-md shadow-rose-500/25"
                      : "bg-white border border-rose-100 text-[#4A3B40] hover:bg-rose-50"
                  }`}
                >
                  All Categories ({allServices.length})
                </button>
                {categories.map((cat) => (
                  <button
                    key={cat.id}
                    onClick={() => setSelectedCategory(cat.id)}
                    className={`shrink-0 rounded-full px-4 py-2 text-xs sm:text-sm font-semibold transition-all ${
                      selectedCategory === cat.id
                        ? "bg-rose-600 text-white shadow-md shadow-rose-500/25"
                        : "bg-white border border-rose-100 text-[#4A3B40] hover:bg-rose-50"
                    }`}
                  >
                    {cat.name} ({cat.services.length})
                  </button>
                ))}
              </div>
            )}
          </div>

          {/* Service Cards Grid */}
          {loadingCatalog ? (
            <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-4">
              {[1, 2, 3, 4].map((n) => (
                <div
                  key={n}
                  className="h-48 rounded-3xl bg-white border border-rose-100 animate-pulse p-5"
                />
              ))}
            </div>
          ) : visibleServices.length === 0 ? (
            <div className="rounded-3xl bg-white border border-rose-100 p-10 text-center space-y-2">
              <p className="font-editorial text-xl font-bold text-[#1D1518]">
                No matching rituals found
              </p>
              <p className="text-sm text-[#6D5A60]">
                Try clearing your search or switching category filters.
              </p>
              <button
                onClick={() => {
                  setServiceSearch("");
                  setSelectedCategory("all");
                  setQuickFilter("all");
                }}
                className="mt-2 inline-flex rounded-full bg-rose-50 text-rose-700 px-4 py-2 text-xs font-bold"
              >
                Reset Filters
              </button>
            </div>
          ) : (
            <>
              <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-4 sm:gap-5">
                {visibleServices.map((svc) => {
                  const bookUrl = `${bookBasePath}?service=${encodeURIComponent(
                    svc.id
                  )}`;
                  return (
                    <Tilt3D key={svc.id} intensity={8}>
                      <div className="group h-full rounded-3xl bg-white border border-rose-100 p-5 shadow-[0_14px_35px_-18px_rgba(30,15,20,0.12)] hover:border-rose-300 flex flex-col justify-between transition-colors">
                        <div>
                          <div className="flex items-start justify-between gap-2 mb-3">
                            <span className="inline-flex items-center gap-1 rounded-full bg-rose-50 text-rose-700 px-2.5 py-1 text-[10px] font-bold uppercase tracking-wider">
                              {svc.category_name || "Signature"}
                            </span>
                            <span className="inline-flex items-center gap-1 text-xs font-semibold text-[#6D5A60]">
                              <Clock className="w-3.5 h-3.5 text-rose-400" />
                              {svc.duration_min}m
                            </span>
                          </div>
                          <h3 className="font-editorial text-lg font-bold text-[#1D1518] group-hover:text-rose-600 transition-colors">
                            {svc.name}
                          </h3>
                          {svc.description && (
                            <p className="text-xs text-[#6D5A60] mt-1.5 line-clamp-2 leading-relaxed">
                              {svc.description}
                            </p>
                          )}
                        </div>

                        <div className="pt-4 mt-4 border-t border-rose-50 flex items-center justify-between gap-2">
                          <div>
                            <p className="text-[10px] uppercase tracking-wider text-[#8C757D] font-semibold">
                              Starting at
                            </p>
                            <p className="text-lg font-extrabold text-[#1D1518]">
                              {formatPrice(svc.base_price)}
                            </p>
                          </div>
                          <button
                            onClick={(e) => handleBookClick(e, bookUrl)}
                            className="btn-shimmer inline-flex items-center gap-1.5 rounded-full bg-rose-600 text-white px-4 py-2 text-xs font-bold shadow-md shadow-rose-500/20 hover:bg-rose-700 transition-colors"
                          >
                            <span>Book</span>
                            <ArrowRight className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      </div>
                    </Tilt3D>
                  );
                })}
              </div>

              {filteredServices.length > 8 && (
                <div className="mt-7 text-center">
                  <button
                    onClick={() => setShowAllMobileServices((v) => !v)}
                    className="inline-flex items-center gap-2 rounded-full bg-white border border-rose-200 px-6 py-2.5 text-sm font-semibold text-[#1D1518] hover:bg-rose-50 shadow-sm transition-colors"
                  >
                    {showAllMobileServices
                      ? "Show Fewer Treatments"
                      : `Show All ${filteredServices.length} Treatments`}
                  </button>
                </div>
              )}
            </>
          )}
        </RevealOnScroll>
      </section>

      {/* ====================================================================
          MASTER STYLISTS SPOTLIGHT (#stylists)
      ==================================================================== */}
      <section
        id="stylists"
        className="max-w-7xl mx-auto px-4 sm:px-6 py-12 sm:py-16"
      >
        <RevealOnScroll>
          <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4 mb-8">
            <div>
              <span className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-[0.18em] text-rose-600">
                <Award className="w-3.5 h-3.5" /> Creative Directors &amp; Pros
              </span>
              <h2 className="font-editorial text-3xl sm:text-4xl font-bold text-[#1D1518] mt-1">
                Meet Your Salon Specialists
              </h2>
            </div>
            <button
              onClick={(e) => handleBookClick(e, bookBasePath)}
              className="self-start sm:self-auto inline-flex items-center gap-1.5 text-sm font-bold text-rose-600 hover:text-rose-700"
            >
              <span>View All Live Schedules</span>
              <ArrowRight className="w-4 h-4" />
            </button>
          </div>

          {staff.length === 0 ? (
            <div className="rounded-3xl bg-white border border-rose-100 p-8 text-center text-sm text-[#6D5A60]">
              Our master stylists are ready for bookings—tap Book Now to pick any
              available specialist.
            </div>
          ) : (
            <div className="flex md:grid md:grid-cols-3 lg:grid-cols-4 gap-4 overflow-x-auto no-scrollbar pb-2">
              {staff.map((member) => {
                const url = `${bookBasePath}?staff=${encodeURIComponent(
                  member.staff_id
                )}`;
                return (
                  <Tilt3D
                    key={member.staff_id}
                    intensity={8}
                    className="min-w-[250px] md:min-w-0"
                  >
                    <div className="rounded-3xl bg-white border border-rose-100 p-5 shadow-[0_14px_35px_-18px_rgba(30,15,20,0.12)] flex flex-col justify-between h-full">
                      <div>
                        <div className="flex items-center gap-3.5 mb-4">
                          <div className="w-14 h-14 rounded-2xl bg-gradient-to-br from-rose-100 to-amber-100 border border-rose-200 flex items-center justify-center overflow-hidden shrink-0">
                            {member.photo_url ? (
                              <img
                                src={member.photo_url}
                                alt={member.display_name}
                                className="w-full h-full object-cover"
                              />
                            ) : (
                              <span className="font-editorial text-xl font-bold text-rose-700">
                                {member.display_name.charAt(0)}
                              </span>
                            )}
                          </div>
                          <div className="min-w-0">
                            <h3 className="font-editorial text-lg font-bold text-[#1D1518] truncate">
                              {member.display_name}
                            </h3>
                            <p className="text-xs font-medium text-[#6D5A60] truncate">
                              {member.designation || "Senior Stylist"}
                            </p>
                          </div>
                        </div>

                        <div className="inline-flex items-center gap-2 rounded-full bg-emerald-50 border border-emerald-200/70 px-3 py-1 text-[11px] font-semibold text-emerald-700 mb-4">
                          <span className="relative flex h-2 w-2">
                            <span className="animate-pulse-halo absolute inline-flex h-full w-full rounded-full bg-emerald-400" />
                            <span className="relative inline-flex rounded-full h-2 w-2 bg-emerald-500" />
                          </span>
                          Accepting Online Slots
                        </div>
                      </div>

                      <button
                        onClick={(e) => handleBookClick(e, url)}
                        className="btn-shimmer w-full rounded-2xl bg-[#FCF9F5] border border-rose-200 hover:bg-rose-600 hover:text-white hover:border-rose-600 text-[#1D1518] py-2.5 px-4 text-xs font-bold transition-all flex items-center justify-center gap-1.5"
                      >
                        <span>Book with {member.display_name.split(" ")[0]}</span>
                        <ArrowRight className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </Tilt3D>
                );
              })}
            </div>
          )}
        </RevealOnScroll>
      </section>

      {/* ====================================================================
          INTERACTIVE 3D LOOKBOOK GALLERY (#gallery)
      ==================================================================== */}
      <section
        id="gallery"
        className="max-w-7xl mx-auto px-4 sm:px-6 py-12 sm:py-16"
      >
        <RevealOnScroll>
          <div className="flex flex-col md:flex-row md:items-end justify-between gap-4 mb-8">
            <div>
              <span className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-[0.18em] text-rose-600">
                <Heart className="w-3.5 h-3.5" /> Visual Lookbook
              </span>
              <h2 className="font-editorial text-3xl sm:text-4xl font-bold text-[#1D1518] mt-1">
                Inside the Salon360 Experience
              </h2>
            </div>

            <div className="flex items-center gap-2 overflow-x-auto no-scrollbar pb-1">
              {[
                "All",
                "Salon Interior",
                "Hair Artistry",
                "Spa & Skin",
                "Bridal & Nails",
              ].map((cat) => (
                <button
                  key={cat}
                  onClick={() => setGalleryFilter(cat)}
                  className={`shrink-0 rounded-full px-4 py-1.5 text-xs font-semibold border transition-all ${
                    galleryFilter === cat
                      ? "bg-rose-600 text-white border-rose-600 shadow-sm"
                      : "bg-white text-[#5C4B51] border-rose-100 hover:border-rose-300"
                  }`}
                >
                  {cat}
                </button>
              ))}
            </div>
          </div>

          <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-5">
            {filteredGallery.map((item) => {
              const globalIdx = LOOKBOOK_GALLERY.findIndex(
                (g) => g.id === item.id
              );
              return (
                <Tilt3D key={item.id} intensity={9}>
                  <button
                    type="button"
                    onClick={() => setLightboxIdx(globalIdx)}
                    className="group w-full text-left rounded-3xl overflow-hidden bg-white border border-rose-100 shadow-[0_18px_40px_-20px_rgba(30,15,20,0.18)]"
                  >
                    <div className="relative h-64 overflow-hidden">
                      <img
                        src={item.image}
                        alt={item.title}
                        className="w-full h-full object-cover group-hover:scale-110 transition-transform duration-700"
                      />
                      <div className="absolute inset-0 bg-gradient-to-t from-[#1D1518]/75 via-transparent to-transparent" />
                      <span className="absolute top-3 left-3 rounded-full bg-white/95 text-[#1D1518] px-3 py-1 text-[10px] font-bold uppercase tracking-wider shadow">
                        {item.category}
                      </span>
                      <div className="absolute bottom-3 left-3 right-3 text-white">
                        <p className="font-editorial text-lg font-bold">
                          {item.title}
                        </p>
                        <p className="text-[11px] text-white/85">
                          {item.duration}
                        </p>
                      </div>
                    </div>
                  </button>
                </Tilt3D>
              );
            })}
          </div>
        </RevealOnScroll>
      </section>

      {/* ====================================================================
          GUEST REVIEWS (#reviews)
      ==================================================================== */}
      <section
        id="reviews"
        className="max-w-7xl mx-auto px-4 sm:px-6 py-12 sm:py-16"
      >
        <RevealOnScroll>
          <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4 mb-8">
            <div>
              <span className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-[0.18em] text-rose-600">
                <Star className="w-3.5 h-3.5 fill-rose-500 text-rose-500" /> Guest
                Love
              </span>
              <h2 className="font-editorial text-3xl sm:text-4xl font-bold text-[#1D1518] mt-1">
                Verified Salon Stories
              </h2>
            </div>

            <div className="flex items-center gap-2 overflow-x-auto no-scrollbar">
              {["All", "Hair", "Spa & Skin", "Bridal"].map((cat) => (
                <button
                  key={cat}
                  onClick={() => setReviewFilter(cat)}
                  className={`shrink-0 rounded-full px-4 py-1.5 text-xs font-semibold border transition-all ${
                    reviewFilter === cat
                      ? "bg-[#1D1518] text-white border-[#1D1518]"
                      : "bg-white text-[#5C4B51] border-rose-100 hover:border-rose-300"
                  }`}
                >
                  {cat}
                </button>
              ))}
            </div>
          </div>

          <div className="grid md:grid-cols-3 gap-5">
            {filteredReviews.map((rev) => (
              <Tilt3D key={rev.name} intensity={6}>
                <div className="h-full rounded-3xl bg-white border border-rose-100 p-6 shadow-[0_14px_35px_-18px_rgba(30,15,20,0.1)] flex flex-col justify-between">
                  <div>
                    <div className="flex items-center gap-1 text-amber-500 mb-3">
                      {Array.from({ length: rev.rating }).map((_, i) => (
                        <Star key={i} className="w-4 h-4 fill-amber-400" />
                      ))}
                    </div>
                    <p className="text-sm text-[#3B2B30] leading-relaxed italic">
                      &ldquo;{rev.quote}&rdquo;
                    </p>
                  </div>
                  <div className="pt-4 mt-4 border-t border-rose-50 flex items-center justify-between">
                    <div>
                      <p className="font-bold text-sm text-[#1D1518]">
                        {rev.name}
                      </p>
                      <p className="text-xs text-[#6D5A60]">{rev.service}</p>
                    </div>
                    <span className="rounded-full bg-rose-50 text-rose-700 px-2.5 py-1 text-[10px] font-bold">
                      Verified Guest
                    </span>
                  </div>
                </div>
              </Tilt3D>
            ))}
          </div>
        </RevealOnScroll>
      </section>

      {/* ====================================================================
          STUDIO LOCATIONS & FINAL CTA (#locations)
      ==================================================================== */}
      <section
        id="locations"
        className="max-w-7xl mx-auto px-4 sm:px-6 py-12 sm:py-16"
      >
        <RevealOnScroll>
          <div className="rounded-[2.25rem] bg-gradient-to-br from-white via-rose-50/70 to-amber-50/60 border border-rose-200/80 p-6 sm:p-10 shadow-[0_24px_60px_-24px_rgba(190,64,98,0.2)]">
            <div className="grid lg:grid-cols-12 gap-8 items-center">
              <div className="lg:col-span-7 space-y-4">
                <span className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-[0.18em] text-rose-600">
                  <MapPin className="w-3.5 h-3.5" /> Visit Our Studios
                </span>
                <h2 className="font-editorial text-3xl sm:text-4xl font-bold text-[#1D1518]">
                  Ready for Your Next Glow?
                </h2>
                <p className="text-sm sm:text-base text-[#5C4B51] max-w-xl">
                  Choose your nearest Salon360 studio, pick a service, and lock
                  your preferred time slot from your phone in under 30 seconds.
                </p>

                <div className="grid sm:grid-cols-2 gap-3 pt-2">
                  {branches.map((b) => {
                    const active = b.id === selectedBranchId;
                    return (
                      <button
                        key={b.id}
                        type="button"
                        onClick={() => setSelectedBranchId(b.id)}
                        className={`text-left rounded-2xl p-4 border transition-all ${
                          active
                            ? "bg-white border-rose-400 shadow-md"
                            : "bg-white/70 border-rose-100 hover:bg-white"
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <p className="font-bold text-sm text-[#1D1518]">
                            {b.name}
                          </p>
                          {active && (
                            <Check className="w-4 h-4 text-rose-600 shrink-0" />
                          )}
                        </div>
                        <p className="text-xs text-[#6D5A60] mt-1">
                          {b.address}, {b.city}
                        </p>
                        {b.phone && (
                          <p className="inline-flex items-center gap-1 text-xs font-semibold text-rose-700 mt-2">
                            <Phone className="w-3 h-3" /> {b.phone}
                          </p>
                        )}
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="lg:col-span-5">
                <Tilt3D intensity={7}>
                  <div className="rounded-3xl bg-white border border-rose-100 p-6 sm:p-7 shadow-xl space-y-4 text-center">
                    <div className="w-14 h-14 rounded-2xl bg-gradient-to-br from-rose-500 to-pink-600 text-white flex items-center justify-center mx-auto shadow-lg shadow-rose-500/25 animate-float-3d">
                      <Calendar className="w-7 h-7" />
                    </div>
                    <h3 className="font-editorial text-2xl font-bold text-[#1D1518]">
                      Reserve Your Chair Online
                    </h3>
                    <p className="text-xs sm:text-sm text-[#6D5A60]">
                      Live availability • Wallet &amp; coupon support • Instant
                      receipt
                    </p>
                    <button
                      onClick={(e) => handleBookClick(e, bookBasePath)}
                      className="btn-shimmer w-full rounded-2xl bg-gradient-to-r from-rose-600 to-pink-600 text-white py-3.5 px-6 font-bold text-sm sm:text-base shadow-lg shadow-rose-500/30 flex items-center justify-center gap-2"
                    >
                      <span>Open Live Booking Calendar</span>
                      <ArrowRight className="w-4 h-4" />
                    </button>
                  </div>
                </Tilt3D>
              </div>
            </div>
          </div>
        </RevealOnScroll>
      </section>

      {/* ====================================================================
          LIGHTBOX MODAL
      ==================================================================== */}
      {lightboxIdx !== null && LOOKBOOK_GALLERY[lightboxIdx] && (
        <div
          className="fixed inset-0 z-50 bg-[#1D1518]/70 backdrop-blur-md flex items-center justify-center p-4"
          onClick={() => setLightboxIdx(null)}
        >
          <div
            className="relative max-w-2xl w-full rounded-3xl bg-white overflow-hidden shadow-2xl animate-rise-reveal"
            onClick={(e) => e.stopPropagation()}
          >
            <button
              onClick={() => setLightboxIdx(null)}
              aria-label="Close preview"
              className="absolute top-3 right-3 z-10 w-9 h-9 rounded-full bg-white/95 text-[#1D1518] flex items-center justify-center shadow"
            >
              <X className="w-4 h-4" />
            </button>

            <div className="relative h-72 sm:h-96">
              <img
                src={LOOKBOOK_GALLERY[lightboxIdx].image}
                alt={LOOKBOOK_GALLERY[lightboxIdx].title}
                className="w-full h-full object-cover"
              />
              <button
                onClick={() =>
                  setLightboxIdx(
                    (lightboxIdx - 1 + LOOKBOOK_GALLERY.length) %
                      LOOKBOOK_GALLERY.length
                  )
                }
                aria-label="Previous image"
                className="absolute left-3 top-1/2 -translate-y-1/2 w-10 h-10 rounded-full bg-white/90 text-[#1D1518] flex items-center justify-center shadow"
              >
                <ChevronLeft className="w-5 h-5" />
              </button>
              <button
                onClick={() =>
                  setLightboxIdx((lightboxIdx + 1) % LOOKBOOK_GALLERY.length)
                }
                aria-label="Next image"
                className="absolute right-3 top-1/2 -translate-y-1/2 w-10 h-10 rounded-full bg-white/90 text-[#1D1518] flex items-center justify-center shadow"
              >
                <ChevronRight className="w-5 h-5" />
              </button>
            </div>

            <div className="p-5 sm:p-6 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
              <div>
                <span className="text-[11px] font-bold uppercase tracking-wider text-rose-600">
                  {LOOKBOOK_GALLERY[lightboxIdx].category}
                </span>
                <h3 className="font-editorial text-xl font-bold text-[#1D1518]">
                  {LOOKBOOK_GALLERY[lightboxIdx].title}
                </h3>
                <p className="text-xs sm:text-sm text-[#6D5A60] mt-1">
                  {LOOKBOOK_GALLERY[lightboxIdx].caption}
                </p>
              </div>
              <button
                onClick={(e) => {
                  setLightboxIdx(null);
                  handleBookClick(e, bookBasePath);
                }}
                className="btn-shimmer shrink-0 rounded-full bg-rose-600 text-white px-5 py-2.5 text-sm font-bold shadow-md"
              >
                Book This Experience
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ====================================================================
          FOOTER (PADDED ABOVE MOBILE STICKY BAR)
      ==================================================================== */}
      <footer className="border-t border-rose-100 bg-white/80 py-8 pb-24 md:pb-8 px-4 sm:px-6">
        <div className="max-w-7xl mx-auto flex flex-col sm:flex-row items-center justify-between gap-4 text-xs text-[#6D5A60]">
          <div className="flex items-center gap-2">
            <Scissors className="w-4 h-4 text-rose-600" />
            <span className="font-editorial font-bold text-sm text-[#1D1518]">
              Salon360
            </span>
            <span>• Luxury Hair, Skin &amp; Bridal Sanctuary</span>
          </div>
          <div className="flex items-center gap-5">
            <a href="#services" className="hover:text-rose-600">
              Menu
            </a>
            <a href="#stylists" className="hover:text-rose-600">
              Stylists
            </a>
            <Link href="/account" className="hover:text-rose-600">
              Guest Wallet
            </Link>
            <button
              onClick={(e) => handleBookClick(e, bookBasePath)}
              className="font-semibold text-rose-600"
            >
              Book Online
            </button>
          </div>
        </div>
      </footer>

      {/* ====================================================================
          PHONE-FIRST STICKY BOTTOM BOOKING BAR
      ==================================================================== */}
      <div className="md:hidden fixed bottom-0 inset-x-0 z-40 glass-light border-t border-rose-200/80 px-4 py-3 shadow-[0_-10px_30px_rgba(30,15,20,0.08)]">
        <div className="flex items-center justify-between gap-3">
          <div className="min-w-0">
            <p className="text-[10px] font-bold uppercase tracking-wider text-rose-600 truncate">
              {selectedBranch?.name || "Salon360 Studio"}
            </p>
            <p className="text-xs font-bold text-[#1D1518] truncate">
              Live slots open today
            </p>
          </div>
          <button
            onClick={(e) => handleBookClick(e, bookBasePath)}
            className="btn-shimmer shrink-0 rounded-full bg-gradient-to-r from-rose-600 to-pink-600 text-white px-5 py-2.5 text-xs font-bold shadow-lg shadow-rose-500/25 flex items-center gap-1.5"
          >
            <Calendar className="w-3.5 h-3.5" />
            <span>Book Slot</span>
          </button>
        </div>
      </div>
    </div>
  );
}
