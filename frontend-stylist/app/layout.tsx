import type { Metadata } from "next";
import "./globals.css";
import { PortalAuthProvider } from "@salon360/portal-shared";

export const metadata: Metadata = {
  title: "Salon360 Stylist Portal",
  description: "Personal daily schedule, service progress, and commission earnings",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="antialiased">
        <PortalAuthProvider
          allowedRoles={["stylist"]}
          defaultRedirectPath="/schedule"
        >
          {children}
        </PortalAuthProvider>
      </body>
    </html>
  );
}
