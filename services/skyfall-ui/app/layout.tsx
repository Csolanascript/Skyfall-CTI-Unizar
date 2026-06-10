import type { Metadata } from "next";
import { Inter, JetBrains_Mono } from "next/font/google";
import { ThemeProvider } from "@/lib/theme";
import { CurtainOverlay } from "@/components/ui/curtain-overlay";
import { PixelGridBackground } from "@/components/ui/pixel-grid-background";

import "./globals.css";

const inter = Inter({ subsets: ["latin"], variable: "--font-inter" });
const jetBrains = JetBrains_Mono({ subsets: ["latin"], variable: "--font-jetbrains" });

export const metadata: Metadata = {
  title: "Skyfall CTI - Cyber Ops Dashboard",
  description: "High-performance STIX 2.1 graph monitoring and threat intelligence interface",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className="dark">
      <body className={`${inter.variable} ${jetBrains.variable} bg-cyber-bg text-cyber-text antialiased`}>
        <ThemeProvider>
          <PixelGridBackground />
          <CurtainOverlay />
          {children}
        </ThemeProvider>
      </body>
    </html>
  );
}
