import type { Metadata } from "next";
import "./globals.css";
import { CustomerAuthProvider } from "@/lib/customer-auth-context";
import { CustomerAuthModal } from "@/components/customer/customer-auth-modal";

export const metadata: Metadata = {
  title: "Salon360 — Luxury Hair, Beauty & Spa Booking",
  description:
    "Explore our signature hair styling, botanical spa rituals, and bridal artistry, manage your guest wallet & coupons, and reserve or track salon appointments online.",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en" className="scroll-smooth">
      <body className="min-h-screen antialiased flex flex-col bg-background text-foreground">
        <CustomerAuthProvider>
          {children}
          <CustomerAuthModal />
        </CustomerAuthProvider>
      </body>
    </html>
  );
}
