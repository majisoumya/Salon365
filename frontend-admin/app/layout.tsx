import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Salon360 Admin & Staff Portal",
  description: "Authorized staff, stylist, branch manager, and owner operations portal for Salon360.",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <body className="min-h-screen antialiased flex flex-col">{children}</body>
    </html>
  );
}
