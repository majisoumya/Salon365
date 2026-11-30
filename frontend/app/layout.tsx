import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Salon360 — AI-Powered Salon Management Platform",
  description: "Next-generation booking, WhatsApp receptionist, and salon operations platform.",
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
