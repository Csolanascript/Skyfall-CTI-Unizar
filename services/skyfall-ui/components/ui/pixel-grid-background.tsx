"use client";

import { usePathname } from "next/navigation";

export function PixelGridBackground() {
  const pathname = usePathname();
  if (pathname?.startsWith("/landing")) return null;

  return (
    <div
      aria-hidden="true"
      style={{
        position: "fixed",
        inset: 0,
        zIndex: 1,
        pointerEvents: "none",
        backgroundImage: `
          linear-gradient(rgba(255,255,255,0.035) 1px, transparent 1px),
          linear-gradient(90deg, rgba(255,255,255,0.035) 1px, transparent 1px)
        `,
        backgroundSize: "8px 8px",
      }}
    />
  );
}
