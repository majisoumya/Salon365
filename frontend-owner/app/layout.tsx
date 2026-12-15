import type { Metadata } from "next";
import "./globals.css";
import { AdminThemeProvider } from "@/lib/theme-context";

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
    <html lang="en" className="dark" suppressHydrationWarning>
      <body className="min-h-screen antialiased flex flex-col bg-background text-foreground">
        <AdminThemeProvider>{children}</AdminThemeProvider>
      </body>
    </html>
  );
}
