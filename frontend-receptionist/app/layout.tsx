import type { Metadata } from "next";
import "./globals.css";
import { PortalAuthProvider } from "@salon360/portal-shared";

export const metadata: Metadata = {
  title: "Salon360 Receptionist Portal",
  description: "Front-desk check-in, bookings, client profiles, counter payments, and inbox",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="antialiased">
        <PortalAuthProvider
          allowedRoles={["receptionist"]}
          defaultRedirectPath="/desk"
        >
          {children}
        </PortalAuthProvider>
      </body>
    </html>
  );
}
