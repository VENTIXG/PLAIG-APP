import type { MetadataRoute } from "next";

// Web app manifest (served at /manifest.webmanifest and linked from every page by Next.js). It makes the
// interface installable as an app window on Chrome and Edge (Windows, macOS, Linux, ChromeOS, Android) and on
// Safari (iPhone and iPad: Share > Add to Home Screen; macOS: File > Add to Dock). The installed app is the
// same web interface: it needs the AcademicGuard server, and analyses never run on the device.
export default function manifest(): MetadataRoute.Manifest {
  return {
    id: "/",
    name: "AcademicGuard",
    short_name: "AcademicGuard",
    description: "Similarity, AI-writing and integrity analysis for human review",
    lang: "en",
    dir: "ltr",
    start_url: "/",
    scope: "/",
    display: "standalone",
    background_color: "#f3f4f6",
    theme_color: "#f3f4f6",
    categories: ["education", "productivity"],
    prefer_related_applications: false,
    icons: [
      { src: "/icons/icon-192.png", sizes: "192x192", type: "image/png", purpose: "any" },
      { src: "/icons/icon-512.png", sizes: "512x512", type: "image/png", purpose: "any" },
      { src: "/icons/icon-maskable-192.png", sizes: "192x192", type: "image/png", purpose: "maskable" },
      { src: "/icons/icon-maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
    ],
    shortcuts: [
      { name: "New analysis", url: "/analyses/new", icons: [{ src: "/icons/icon-192.png", sizes: "192x192", type: "image/png" }] },
      { name: "Analysis history", url: "/documents", icons: [{ src: "/icons/icon-192.png", sizes: "192x192", type: "image/png" }] },
    ],
  };
}
