import type { Metadata } from "next";
import "./globals.css";

import AppShell from "./app-shell";

export const metadata: Metadata = {
  title: "LeadScore · CRM Lead Qualifier Agent",
  description: "A portfolio demo of an agentic CRM lead qualification workflow.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body>
        <AppShell>{children}</AppShell>
      </body>
    </html>
  );
}
