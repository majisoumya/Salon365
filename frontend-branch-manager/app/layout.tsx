import type { Metadata } from "next";
import "./globals.css";
import { PortalAuthProvider } from "@salon360/portal-shared";

export const metadata: Metadata = {
  title: "Salon360 Branch Manager Portal",
  description: "Branch operations, appointments, staff schedules, and register oversight",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="antialiased">
        <PortalAuthProvider
          allowedRoles={["branch_manager"]}
          defaultRedirectPath="/dashboard"
        >
          {children}
        </PortalAuthProvider>
      </body>
    </html>
  );
}
