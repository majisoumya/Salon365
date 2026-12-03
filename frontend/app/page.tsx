"use client";

import React, { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  ArrowRight,
  Calendar,
  Clock,
  Heart,
  MapPin,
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
  },
  {
    src: "/images/gallery-hair.jpg",
    title: "Signature Cuts & Gloss Blowdry",
    subtitle: "Precision shaping, dimensional colour, and bond-repairing finishes.",
    badge: "Hair Artistry",
  },
  {
    src: "/images/gallery-spa.jpg",
    title: "Botanical Skin & Scalp Rituals",
    subtitle: "Restorative facial therapy, aroma steam, and cold-pressed serums.",
    badge: "Spa & Skin",
  },
  {
    src: "/images/gallery-bridal.jpg",
    title: "Bridal Suite & Nail Atelier",
    subtitle: "Quiet champagne seating for bridal trials, editorial makeup, and gel artistry.",
    badge: "Bridal & Nails",
  },
];

const CUSTOMER_REVIEWS = [
  {
    name: "Ananya Verma",
    service: "Signature Haircut & Gloss Blowdry",
    rating: 5,
    dateLabel: "2 weeks ago",
    quote:
      "Booked my afternoon appointment online in less than a minute. Zero wait time when I arrived, and my stylist matched the exact volume and layered shape I wanted.",
  },
  {
    name: "Meera Nair",
    service: "Botanical Hydra-Glow Facial",
    rating: 5,
    dateLabel: "1 month ago",
    quote:
      "The treatment rooms feel genuinely serene—quiet linen beds, warm eucalyptus steam, and no pushy upsells. My skin felt calm and luminous for days.",
  },
  {
    name: "Riya Kapoor",
    service: "Bridal Trial & Colour Consultation",
    rating: 5,
    dateLabel: "3 weeks ago",
    quote:
      "Loved being able to see real transparent pricing and hold my stylist slot right away. Everything ran smoothly from WhatsApp reminder to checkout.",
  },
  {
    name: "Kabir Malhotra",
    service: "Precision Cut & Scalp Therapy",
    rating: 5,
    dateLabel: "1 month ago",
    quote:
      "Spotless studio and punctual scheduling. Rescheduling by 2 hours was effortless with credit carried forward automatically—best salon experience in the city.",
  },
];

export default function CustomerLandingPage() {
  const { customer, openAuthModal, getAuthHeaders } = useCustomerAuth();
  const [branches, setBranches] = useState<PublicBranch[]>([]);
  const [selectedBranchId, setSelectedBranchId] = useState<string>("");
  const [categories, setCategories] = useState<CatalogCategory[]>([]);
  const [services, setServices] = useState<CatalogService[]>([]);
  const [staffMembers, setStaffMembers] = useState<PublicStaff[]>([]);
  const [customerCoupons, setCustomerCoupons] = useState<CustomerCoupon[]>([]);
  const [selectedCategoryId, setSelectedCategoryId] = useState<string>("all");
  const [searchQuery, setSearchQuery] = useState<string>("");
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
      const searchOk =
        !q ||
        svc.name.toLowerCase().includes(q) ||
        svc.category_name.toLowerCase().includes(q) ||
        (svc.description && svc.description.toLowerCase().includes(q));
      return catOk && searchOk;
    });
  }, [services, selectedCategoryId, searchQuery]);

  const defaultBookingHref = activeBranch?.public_slug
    ? `/b/${activeBranch.public_slug}/book`
    : "/book";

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

  return (
    <div className="min-h-screen flex flex-col bg-background text-foreground">
      {/* Customer Navigation Header */}
      <header className="sticky top-0 z-40 border-b border-border/80 bg-card/85 backdrop-blur-md">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between gap-4">
          <Link href="/" className="flex items-center gap-3 shrink-0">
            <div className="w-10 h-10 rounded-xl bg-primary text-primary-foreground flex items-center justify-center font-extrabold text-sm shadow-subtle">
              S360
            </div>
            <div>
              <span className="font-extrabold text-base tracking-tight block leading-none">
                Salon360 Atelier
              </span>
              <span className="text-[11px] text-muted-foreground">
                Hair • Botanical Skin • Bridal Studio
              </span>
            </div>
          </Link>

          <nav className="hidden md:flex items-center gap-7 text-sm font-medium text-muted-foreground">
            <a href="#services" className="hover:text-foreground transition-colors">
              Services
            </a>
            <a href="#gallery" className="hover:text-foreground transition-colors">
              Gallery
            </a>
            <a href="#reviews" className="hover:text-foreground transition-colors">
              Reviews
            </a>
            <a href="#locations" className="hover:text-foreground transition-colors">
              Locations
            </a>
          </nav>

          <div className="flex items-center gap-2.5 shrink-0">
            {customer ? (
              <Link
                href="/account"
                className="inline-flex items-center gap-2 pl-1.5 pr-3 py-1.5 rounded-xl border border-border bg-card hover:bg-muted/70 transition-colors"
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
                  <span className="text-xs font-bold text-foreground block max-w-[120px] truncate">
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
                className="inline-flex items-center gap-1.5 px-3.5 py-2.5 rounded-xl border border-border bg-card text-foreground font-semibold text-xs sm:text-sm hover:bg-muted/70 transition-colors"
              >
                <User className="w-4 h-4 text-primary" />
                <span>Sign In</span>
              </button>
            )}

            <Link
              href={defaultBookingHref}
              onClick={(e) => handleBookClick(e, defaultBookingHref)}
              className="inline-flex items-center gap-2 px-4 sm:px-5 py-2.5 rounded-xl bg-primary text-primary-foreground font-semibold text-xs sm:text-sm shadow-subtle hover:opacity-95 transition-all shrink-0"
            >
              <Calendar className="w-4 h-4" />
              <span>Book Appointment</span>
            </Link>
          </div>
        </div>
      </header>

      <main className="flex-1">
        {/* Hero Section */}
        <section className="relative overflow-hidden border-b border-border/70">
          <div className="max-w-6xl mx-auto px-4 sm:px-6 py-12 md:py-20 grid grid-cols-1 lg:grid-cols-12 gap-10 items-center">
            <div className="lg:col-span-6 space-y-6">
              <div className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-full bg-accent text-accent-foreground text-xs font-semibold">
                <Sparkles className="w-3.5 h-3.5" />
                Curated Salon Rituals &amp; Instant Live Slot Booking
              </div>

              <h1 className="text-4xl sm:text-5xl font-extrabold tracking-tight leading-[1.1] text-foreground">
                Elevated Hair, Skin &amp; Bridal Care — Reserved Around Your Time.
              </h1>

              <p className="text-base text-muted-foreground leading-relaxed max-w-xl">
                Explore our complete studio service menu, browse our treatment spaces, read verified
                guest reviews, and lock your preferred stylist slot online with instant calendar &amp;
                WhatsApp confirmation.
              </p>

              <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-3 pt-1">
                <Link
                  href={defaultBookingHref}
                  onClick={(e) => handleBookClick(e, defaultBookingHref)}
                  className="inline-flex items-center justify-center gap-2 px-6 py-3.5 rounded-xl bg-primary text-primary-foreground font-semibold text-sm shadow-card hover:opacity-95 transition-all"
                >
                  <span>Book Your Appointment</span>
                  <ArrowRight className="w-4 h-4" />
                </Link>
                <a
                  href="#services"
                  className="inline-flex items-center justify-center gap-2 px-6 py-3.5 rounded-xl border border-border bg-card text-foreground font-semibold text-sm hover:bg-muted/70 transition-all"
                >
                  <Scissors className="w-4 h-4 text-primary" />
                  <span>Explore All Services</span>
                </a>
              </div>

              <div className="grid grid-cols-3 gap-4 pt-4 border-t border-border/70">
                <div>
                  <div className="flex items-center gap-1 text-lg font-extrabold text-foreground">
                    <span>4.9</span>
                    <Star className="w-4 h-4 fill-amber-400 text-amber-400" />
                  </div>
                  <p className="text-xs text-muted-foreground">Guest Satisfaction</p>
                </div>
                <div>
                  <div className="text-lg font-extrabold text-foreground">
                    {services.length > 0 ? `${services.length}+` : "Full Menu"}
                  </div>
                  <p className="text-xs text-muted-foreground">Curated Treatments</p>
                </div>
                <div>
                  <div className="text-lg font-extrabold text-foreground">8 Min</div>
                  <p className="text-xs text-muted-foreground">Instant Slot Hold</p>
                </div>
              </div>
            </div>

            <div className="lg:col-span-6">
              <div className="relative rounded-3xl overflow-hidden border border-border shadow-elevation bg-card">
                <img
                  src="/images/hero-salon.jpg"
                  alt="Salon360 Atelier sunlit luxury styling interior"
                  className="w-full h-[320px] sm:h-[430px] object-cover"
                />
                <div className="absolute inset-x-4 bottom-4 rounded-2xl bg-card/90 backdrop-blur-md border border-border/80 p-4 flex items-center justify-between gap-4 shadow-card">
                  <div>
                    <p className="text-[11px] uppercase tracking-wider font-semibold text-primary">
                      {activeBranch ? `${activeBranch.name} • ${activeBranch.city}` : "Open 7 Days"}
                    </p>
                    <p className="text-sm font-bold text-foreground">
                      Real-time stylist availability with zero wait
                    </p>
                  </div>
                  <Link
                    href={defaultBookingHref}
                    onClick={(e) => handleBookClick(e, defaultBookingHref)}
                    className="shrink-0 inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-primary text-primary-foreground text-xs font-semibold hover:opacity-95 transition-opacity"
                  >
                    Reserve <ArrowRight className="w-3.5 h-3.5" />
                  </Link>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Authenticated Guest Wallet, Profile & Booking Tracker Strip */}
        {customer && (
          <section className="border-b border-border/70 bg-card/60">
            <div className="max-w-6xl mx-auto px-4 sm:px-6 py-5 flex flex-col lg:flex-row lg:items-center justify-between gap-4">
              <div className="flex items-center gap-3.5">
                {customer.profile_image_url ? (
                  <img
                    src={customer.profile_image_url}
                    alt={customer.full_name}
                    className="w-12 h-12 rounded-2xl object-cover border border-border shadow-subtle"
                  />
                ) : (
                  <div className="w-12 h-12 rounded-2xl bg-primary/10 text-primary flex items-center justify-center font-extrabold text-lg">
                    {customer.full_name.charAt(0).toUpperCase()}
                  </div>
                )}
                <div>
                  <p className="text-sm font-extrabold text-foreground">
                    Welcome back, {customer.full_name}
                  </p>
                  <div className="flex flex-wrap items-center gap-3 text-xs text-muted-foreground mt-0.5">
                    <span className="inline-flex items-center gap-1 font-bold text-emerald-700 dark:text-emerald-400">
                      <Wallet className="w-3.5 h-3.5" />
                      Wallet Balance: ₹{Number(customer.wallet_balance || 0).toLocaleString("en-IN")}
                    </span>
                    <span>•</span>
                    <span>
                      {customer.upcoming_bookings_count} upcoming • {customer.total_bookings} total bookings
                    </span>
                  </div>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2.5">
                {customerCoupons.slice(0, 2).map((coupon) => (
                  <Link
                    key={coupon.id}
                    href={`/book?promo=${encodeURIComponent(coupon.code)}${
                      activeBranch ? `&branchId=${encodeURIComponent(activeBranch.id)}` : ""
                    }`}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-accent text-accent-foreground border border-primary/20 text-xs font-bold hover:opacity-90 transition-opacity"
                  >
                    <Tag className="w-3.5 h-3.5" />
                    <span>{coupon.code}</span>
                    <span className="font-normal">
                      (
                      {coupon.adjustment_type === "percent"
                        ? `${coupon.adjustment_value}% OFF`
                        : `₹${coupon.adjustment_value} OFF`}
                      )
                    </span>
                  </Link>
                ))}
                <Link
                  href="/account"
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl border border-border bg-background hover:bg-muted text-xs font-bold transition-colors"
                >
                  <span>My Profile, Wallet &amp; Track Bookings</span>
                  <ArrowRight className="w-3.5 h-3.5" />
                </Link>
              </div>
            </div>
          </section>
        )}

        {/* All Company Services Section */}
        <section id="services" className="py-16 md:py-20 max-w-6xl mx-auto px-4 sm:px-6 space-y-8">
          <div className="flex flex-col md:flex-row md:items-end justify-between gap-6">
            <div className="space-y-2 max-w-2xl">
              <span className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-primary">
                <Scissors className="w-3.5 h-3.5" /> Complete Service Menu
              </span>
              <h2 className="text-3xl sm:text-4xl font-extrabold tracking-tight">
                Our Signature Salon Treatments
              </h2>
              <p className="text-sm text-muted-foreground">
                Browse transparent pricing and treatment durations across every category. Select any
                service to reserve your slot directly.
              </p>
            </div>

            {/* Branch Switcher */}
            {branches.length > 0 && (
              <div className="flex items-center gap-2 bg-card border border-border rounded-xl px-3.5 py-2 shadow-subtle self-start md:self-auto">
                <MapPin className="w-4 h-4 text-primary shrink-0" />
                <span className="text-xs font-medium text-muted-foreground">Studio:</span>
                <select
                  aria-label="Select salon branch"
                  value={selectedBranchId}
                  onChange={(e) => setSelectedBranchId(e.target.value)}
                  className="bg-transparent text-xs sm:text-sm font-semibold text-foreground outline-none cursor-pointer"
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

          {/* Search & Category Filters */}
          <div className="flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-4">
            <div className="flex items-center gap-2 overflow-x-auto pb-1">
              <button
                type="button"
                onClick={() => setSelectedCategoryId("all")}
                className={`px-3.5 py-1.5 rounded-full text-xs font-semibold whitespace-nowrap border transition-colors ${
                  selectedCategoryId === "all"
                    ? "bg-primary text-primary-foreground border-primary"
                    : "bg-card text-muted-foreground border-border hover:text-foreground"
                }`}
              >
                All Services ({services.length})
              </button>
              {categories.map((cat) => (
                <button
                  key={cat.id}
                  type="button"
                  onClick={() => setSelectedCategoryId(cat.id)}
                  className={`px-3.5 py-1.5 rounded-full text-xs font-semibold whitespace-nowrap border transition-colors ${
                    selectedCategoryId === cat.id
                      ? "bg-primary text-primary-foreground border-primary"
                      : "bg-card text-muted-foreground border-border hover:text-foreground"
                  }`}
                >
                  {cat.name}
                </button>
              ))}
            </div>

            <div className="relative w-full sm:w-64">
              <Search className="w-4 h-4 text-muted-foreground absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search cuts, facials, spa..."
                className="w-full pl-9 pr-3 py-2 text-xs sm:text-sm rounded-xl border border-border bg-card text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-primary"
              />
            </div>
          </div>

          {/* Services Grid */}
          {isLoadingBranches || isLoadingCatalog ? (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
              {[1, 2, 3, 4, 5, 6].map((n) => (
                <div
                  key={n}
                  className="h-48 rounded-2xl border border-border bg-card/70 animate-pulse p-6"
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
                No services matched your search filter.
              </p>
              <button
                type="button"
                onClick={() => {
                  setSelectedCategoryId("all");
                  setSearchQuery("");
                }}
                className="text-xs font-semibold text-primary hover:underline"
              >
                Reset category and search filters
              </button>
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
              {filteredServices.map((svc) => {
                const bookingLink = activeBranch
                  ? `/book?branchId=${encodeURIComponent(activeBranch.id)}&serviceId=${encodeURIComponent(svc.service_id)}`
                  : `/book?serviceId=${encodeURIComponent(svc.service_id)}`;
                return (
                  <div
                    key={svc.service_id}
                    className="group rounded-2xl border border-border bg-card p-5 shadow-subtle hover:shadow-card transition-all flex flex-col justify-between gap-4"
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
                            Deposit required at booking
                          </span>
                        )}
                      </div>

                      <Link
                        href={bookingLink}
                        onClick={(e) => handleBookClick(e, bookingLink)}
                        className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-primary text-primary-foreground text-xs font-semibold hover:opacity-95 transition-opacity"
                      >
                        Book Now <ArrowRight className="w-3.5 h-3.5" />
                      </Link>
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          {/* Master Stylists Strip if available */}
          {staffMembers.length > 0 && (
            <div className="rounded-2xl border border-border bg-card/80 p-5 sm:p-6 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
              <div className="space-y-1">
                <div className="inline-flex items-center gap-1.5 text-xs font-bold text-primary">
                  <UserCheck className="w-4 h-4" /> Specialists Available at {activeBranch?.name}
                </div>
                <p className="text-xs text-muted-foreground">
                  Choose a preferred specialist or select &ldquo;First Available&rdquo; during checkout.
                </p>
              </div>
              <div className="flex flex-wrap gap-2">
                {staffMembers.slice(0, 6).map((st) => (
                  <span
                    key={st.staff_id}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-secondary text-secondary-foreground text-xs font-medium border border-border/70"
                  >
                    <span className="w-2 h-2 rounded-full bg-emerald-500" />
                    {st.display_name}
                    {st.designation ? ` · ${st.designation}` : ""}
                  </span>
                ))}
              </div>
            </div>
          )}
        </section>

        {/* Salon Lookbook & Studio Gallery */}
        <section id="gallery" className="py-16 md:py-20 bg-secondary/40 border-y border-border/70">
          <div className="max-w-6xl mx-auto px-4 sm:px-6 space-y-8">
            <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
              <div className="space-y-2">
                <span className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-primary">
                  <Heart className="w-3.5 h-3.5" /> Studio &amp; Lookbook
                </span>
                <h2 className="text-3xl sm:text-4xl font-extrabold tracking-tight">
                  Inside Salon360 Atelier
                </h2>
                <p className="text-sm text-muted-foreground max-w-xl">
                  Thoughtfully designed styling lounges, calm skin-therapy suites, and bridal
                  dressing spaces crafted for unhurried self-care.
                </p>
              </div>
              <Link
                href={defaultBookingHref}
                onClick={(e) => handleBookClick(e, defaultBookingHref)}
                className="inline-flex items-center gap-1.5 text-sm font-semibold text-primary hover:underline"
              >
                Schedule a studio visit <ArrowRight className="w-4 h-4" />
              </Link>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-6">
              {GALLERY_ITEMS.map((item) => (
                <div
                  key={item.src}
                  className="group rounded-3xl overflow-hidden border border-border bg-card shadow-subtle hover:shadow-card transition-all"
                >
                  <div className="relative overflow-hidden aspect-[4/3]">
                    <img
                      src={item.src}
                      alt={item.title}
                      className="w-full h-full object-cover group-hover:scale-[1.03] transition-transform duration-500"
                    />
                    <span className="absolute top-4 left-4 px-3 py-1 rounded-full text-[11px] font-bold bg-card/90 text-foreground backdrop-blur-sm border border-border/70">
                      {item.badge}
                    </span>
                  </div>
                  <div className="p-5 flex items-center justify-between gap-4">
                    <div className="space-y-1">
                      <h3 className="font-bold text-base text-foreground">{item.title}</h3>
                      <p className="text-xs text-muted-foreground leading-relaxed">{item.subtitle}</p>
                    </div>
                    <Link
                      href={defaultBookingHref}
                      onClick={(e) => handleBookClick(e, defaultBookingHref)}
                      className="shrink-0 w-9 h-9 rounded-full border border-border bg-background flex items-center justify-center text-foreground hover:bg-primary hover:text-primary-foreground hover:border-primary transition-colors"
                      aria-label={`Book appointment for ${item.title}`}
                    >
                      <ArrowRight className="w-4 h-4" />
                    </Link>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* Customer Reviews & Testimonials */}
        <section id="reviews" className="py-16 md:py-20 max-w-6xl mx-auto px-4 sm:px-6 space-y-8">
          <div className="flex flex-col md:flex-row md:items-end justify-between gap-4">
            <div className="space-y-2">
              <span className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-primary">
                <Star className="w-3.5 h-3.5 fill-primary" /> Guest Reviews
              </span>
              <h2 className="text-3xl sm:text-4xl font-extrabold tracking-tight">
                Loved by Returning Guests
              </h2>
              <p className="text-sm text-muted-foreground max-w-xl">
                Real client feedback on hair artistry, calm treatment rooms, and seamless online
                appointment scheduling.
              </p>
            </div>

            <div className="inline-flex items-center gap-3 px-4 py-2.5 rounded-2xl border border-border bg-card shadow-subtle self-start md:self-auto">
              <div className="flex items-center gap-0.5 text-amber-400">
                {[1, 2, 3, 4, 5].map((star) => (
                  <Star key={star} className="w-4 h-4 fill-amber-400" />
                ))}
              </div>
              <div className="text-xs">
                <span className="font-extrabold text-foreground">4.9 / 5.0</span>
                <span className="text-muted-foreground"> average client rating</span>
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            {CUSTOMER_REVIEWS.map((review) => (
              <article
                key={review.name}
                className="rounded-2xl border border-border bg-card p-6 shadow-subtle flex flex-col justify-between gap-4"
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
                  <p className="text-sm text-foreground leading-relaxed">
                    &ldquo;{review.quote}&rdquo;
                  </p>
                </div>

                <div className="pt-3 border-t border-border/70 flex items-center justify-between">
                  <div>
                    <p className="text-xs font-bold text-foreground">{review.name}</p>
                    <p className="text-[11px] text-muted-foreground">{review.service}</p>
                  </div>
                  <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-emerald-700 dark:text-emerald-400">
                    <ShieldCheck className="w-3.5 h-3.5" /> Verified Visit
                  </span>
                </div>
              </article>
            ))}
          </div>
        </section>

        {/* Branch Locations & Booking CTA */}
        <section id="locations" className="py-16 border-t border-border/70 bg-card/50">
          <div className="max-w-6xl mx-auto px-4 sm:px-6 space-y-10">
            <div className="space-y-2 text-center max-w-2xl mx-auto">
              <span className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-primary">
                <MapPin className="w-3.5 h-3.5" /> Visit Our Studios
              </span>
              <h2 className="text-3xl font-extrabold tracking-tight">
                Choose Your Nearest Salon360 Branch
              </h2>
              <p className="text-sm text-muted-foreground">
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
                      className="rounded-2xl border border-border bg-card p-6 shadow-subtle flex flex-col justify-between gap-4"
                    >
                      <div className="space-y-2">
                        <div className="flex items-center justify-between gap-2">
                          <h3 className="font-bold text-base text-foreground">{branch.name}</h3>
                          <span className="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-accent text-accent-foreground">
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
                        className="inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl bg-primary text-primary-foreground text-xs font-semibold hover:opacity-95 transition-opacity"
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
            <div className="rounded-3xl bg-primary text-primary-foreground p-8 md:p-12 flex flex-col md:flex-row items-center justify-between gap-6 shadow-elevation">
              <div className="space-y-2 text-center md:text-left">
                <h2 className="text-2xl md:text-3xl font-extrabold tracking-tight">
                  Ready for Your Next Salon Session?
                </h2>
                <p className="text-sm text-primary-foreground/85 max-w-xl">
                  Pick your treatment, choose a stylist and open time slot, and confirm in minutes
                  with instant WhatsApp &amp; calendar confirmation.
                </p>
              </div>
              <Link
                href={defaultBookingHref}
                onClick={(e) => handleBookClick(e, defaultBookingHref)}
                className="shrink-0 inline-flex items-center gap-2 px-6 py-3.5 rounded-xl bg-white text-slate-900 font-bold text-sm shadow-card hover:bg-white/95 transition-colors"
              >
                <span>Book Appointment Now</span>
                <ArrowRight className="w-4 h-4" />
              </Link>
            </div>
          </div>
        </section>
      </main>

      {/* Pure Customer Footer — zero staff/admin/login or debug links */}
      <footer className="border-t border-border bg-card py-8">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 flex flex-col sm:flex-row items-center justify-between gap-4 text-xs text-muted-foreground">
          <p>© 2026 Salon360 Atelier. Luxury Hair, Skin &amp; Bridal Studio.</p>
          <div className="flex flex-wrap items-center gap-5 font-medium">
            <a href="#services" className="hover:text-foreground transition-colors">
              Services
            </a>
            <a href="#gallery" className="hover:text-foreground transition-colors">
              Gallery
            </a>
            <a href="#reviews" className="hover:text-foreground transition-colors">
              Reviews
            </a>
            <a href="#locations" className="hover:text-foreground transition-colors">
              Locations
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
    </div>
  );
}
