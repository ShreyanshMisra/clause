import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import { Backdrop } from "@/components/Backdrop";
import { GithubLink } from "@/components/GithubLink";
import { LegalDisclaimer } from "@/components/LegalDisclaimer";
import "./globals.css";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

const SITE_URL = process.env.NEXT_PUBLIC_SITE_URL || "https://clauselegal.vercel.app";
const DESCRIPTION =
  "Clause flags clauses in Massachusetts residential leases that break tenant law, with exact PDF highlights, grounded statute citations, and estimated recovery. Personal details are stripped before AI analysis.";

export const metadata: Metadata = {
  metadataBase: new URL(SITE_URL),
  title: { default: "Clause · Know what you're signing", template: "%s · Clause" },
  description: DESCRIPTION,
  applicationName: "Clause",
  openGraph: {
    type: "website",
    url: "/",
    siteName: "Clause",
    title: "Clause · Know what you're signing",
    description: DESCRIPTION,
  },
  twitter: {
    card: "summary_large_image",
    title: "Clause · Know what you're signing",
    description: DESCRIPTION,
  },
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}
    >
      <body className="min-h-full flex flex-col">
        <Backdrop />
        {children}
        <GithubLink />
        <LegalDisclaimer />
      </body>
    </html>
  );
}
