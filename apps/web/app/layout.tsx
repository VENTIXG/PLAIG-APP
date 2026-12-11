import type { Metadata, Viewport } from "next";
import { PwaBoot } from "@/components/Pwa";
import { QueryProvider } from "@/lib/query";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "AcademicGuard", template: "%s · AcademicGuard" },
  description: "Similarity, AI-writing and integrity analysis for human review",
  applicationName: "AcademicGuard",
  robots: { index: false, follow: false },
  // iPhone and iPad: "Add to Home Screen" opens the app in its own window (manifest: app/manifest.ts)
  appleWebApp: { capable: true, title: "AcademicGuard", statusBarStyle: "default" },
  formatDetection: { telephone: false },
};

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#f3f4f6" },
    { media: "(prefers-color-scheme: dark)", color: "#0f1318" },
  ],
};

// Applies the last theme before first paint (the server-side preference is re-applied after
// sign-in). Static string, no user data.
const THEME_BOOT = `try{var t=localStorage.getItem("ag-theme")||"system";var d=t==="dark"||(t==="system"&&matchMedia("(prefers-color-scheme: dark)").matches);document.documentElement.dataset.theme=d?"dark":"light";var l=localStorage.getItem("ag-lang");if(l==="el"||l==="en")document.documentElement.lang=l}catch(e){}`;

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" data-theme="light" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_BOOT }} />
      </head>
      <body>
        <PwaBoot />
        <QueryProvider>{children}</QueryProvider>
      </body>
    </html>
  );
}
