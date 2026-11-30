import Link from "next/link";
import { Calendar, Bot, ShieldCheck, Sparkles, Clock, ArrowRight } from "lucide-react";

export default function HomePage() {
  return (
    <main className="flex-1 flex flex-col justify-between p-6 md:p-12 max-w-5xl mx-auto w-full">
      {/* Brand Header */}
      <header className="flex items-center justify-between border-b border-border pb-6">
        <div className="flex items-center space-x-3">
          <div className="w-10 h-10 rounded-xl bg-primary flex items-center justify-center text-primary-foreground font-bold shadow-md">
            S360
          </div>
          <div>
            <h1 className="text-xl font-bold tracking-tight">Salon360</h1>
            <p className="text-xs text-muted-foreground">AI-Powered Management System</p>
          </div>
        </div>
        <div className="flex items-center space-x-2">
          <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300">
            <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 mr-1.5 animate-pulse"></span>
            System Online
          </span>
        </div>
      </header>

      {/* Hero Section */}
      <section className="py-12 md:py-16 text-center space-y-6">
        <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full text-xs font-semibold bg-accent text-accent-foreground">
          <Sparkles className="w-3.5 h-3.5" /> Multi-Branch Ready • Zero Double-Bookings
        </div>
        <h2 className="text-3xl md:text-5xl font-extrabold tracking-tight max-w-2xl mx-auto">
          Elevate Your Salon with Real-Time AI Intelligence
        </h2>
        <p className="text-muted-foreground text-sm md:text-base max-w-xl mx-auto leading-relaxed">
          Autonomous WhatsApp receptionist, seamless mobile appointment booking, auditable
          wallet ledger, and consolidated multi-branch operational control.
        </p>

        {/* Action Buttons */}
        <div className="flex flex-col sm:flex-row items-center justify-center gap-4 pt-4">
          <Link
            href="/b/flagship/book"
            className="w-full sm:w-auto inline-flex items-center justify-center px-6 py-3 rounded-lg bg-primary text-primary-foreground font-semibold shadow hover:opacity-95 transition-all text-sm gap-2"
          >
            <span>Book Appointment</span>
            <ArrowRight className="w-4 h-4" />
          </Link>
          <Link
            href="/dashboard"
            className="w-full sm:w-auto inline-flex items-center justify-center px-6 py-3 rounded-lg border border-border bg-card text-foreground font-semibold shadow-sm hover:bg-muted transition-all text-sm"
          >
            Owner & Staff Portal
          </Link>
        </div>
      </section>

      {/* Feature Pillar Highlights */}
      <section className="grid grid-cols-1 md:grid-cols-3 gap-6 py-8">
        <div className="p-6 rounded-2xl border border-border bg-card shadow-sm space-y-3">
          <div className="w-9 h-9 rounded-lg bg-accent flex items-center justify-center text-accent-foreground">
            <Calendar className="w-5 h-5" />
          </div>
          <h3 className="font-semibold text-base">Instant Online Booking</h3>
          <p className="text-xs text-muted-foreground leading-relaxed">
            Mobile-first customer booking in 5 taps. Real-time availability computed across shifts, breaks, and leave.
          </p>
        </div>

        <div className="p-6 rounded-2xl border border-border bg-card shadow-sm space-y-3">
          <div className="w-9 h-9 rounded-lg bg-accent flex items-center justify-center text-accent-foreground">
            <Bot className="w-5 h-5" />
          </div>
          <h3 className="font-semibold text-base">24/7 AI Receptionist</h3>
          <p className="text-xs text-muted-foreground leading-relaxed">
            Natural WhatsApp chat handling bookings, policy explanations, and advance payments without hallucinations.
          </p>
        </div>

        <div className="p-6 rounded-2xl border border-border bg-card shadow-sm space-y-3">
          <div className="w-9 h-9 rounded-lg bg-accent flex items-center justify-center text-accent-foreground">
            <ShieldCheck className="w-5 h-5" />
          </div>
          <h3 className="font-semibold text-base">Guaranteed Integrity</h3>
          <p className="text-xs text-muted-foreground leading-relaxed">
            PostgreSQL GiST exclusion prevents double-booking. Append-only ledger tracks every advance and wallet credit.
          </p>
        </div>
      </section>

      {/* Footer */}
      <footer className="border-t border-border pt-6 flex flex-col sm:flex-row items-center justify-between text-xs text-muted-foreground gap-4">
        <div>© 2026 Salon360 Management Platform. Production-grade architecture.</div>
        <div className="flex items-center gap-4">
          <a href="/api/v1/health" target="_blank" className="hover:underline flex items-center gap-1">
            <Clock className="w-3.5 h-3.5" /> API Health
          </a>
          <a href="/docs" target="_blank" className="hover:underline">
            API Documentation
          </a>
        </div>
      </footer>
    </main>
  );
}
