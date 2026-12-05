import type { Metadata } from "next";
import { Cormorant_Garamond, Plus_Jakarta_Sans } from "next/font/google";
import "./globals.css";
import { CustomerAuthProvider } from "@/lib/customer-auth-context";
import { CustomerAuthModal } from "@/components/customer/customer-auth-modal";

const serifFont = Cormorant_Garamond({
  subsets: ["latin"],
  weight: ["400", "500", "600", "700"],
  variable: "--font-serif",
  display: "swap",
});

const sansFont = Plus_Jakarta_Sans({
  subsets: ["latin"],
  weight: ["400", "500", "600", "700"],
  variable: "--font-sans",
  display: "swap",
});

export const metadata: Metadata = {
  title: "Salon360 — Bespoke Hair, Skin & Bridal Sanctuary",
  description:
    "Discover quiet luxury at Salon360. Explore our curated hair styling, botanical skin rituals, nail artistry, and bridal services, and book your appointment online.",
  keywords: [
    "Salon360",
    "luxury hair salon",
    "beauty salon booking",
    "bridal makeup",
    "botanical facial",
    "hair styling",
  ],
  openGraph: {
    title: "Salon360 — Bespoke Hair, Skin & Bridal Sanctuary",
    description:
      "Elevate your everyday ritual. Explore transparent salon treatments, meet our master stylists, and reserve your appointment online.",
    type: "website",
    locale: "en_IN",
    siteName: "Salon360",
  },
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html
      lang="en"
      className={`scroll-smooth ${serifFont.variable} ${sansFont.variable}`}
    >
      <body className="min-h-screen antialiased flex flex-col bg-[#FAF7F2] text-[#231F20] font-sans">
        <CustomerAuthProvider>
          {children}
          <CustomerAuthModal />
        </CustomerAuthProvider>
      </body>
    </html>
  );
}
