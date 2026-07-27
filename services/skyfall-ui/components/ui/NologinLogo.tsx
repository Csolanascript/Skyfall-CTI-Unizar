"use client";

import { useTheme } from "@/lib/theme";

interface Props {
  height?: number;
  style?: React.CSSProperties;
}

export default function NologinLogo({ height = 26, style }: Props) {
  const { isDark } = useTheme();
  // eslint-disable-next-line @next/next/no-img-element
  return (
    <img
      src="/unizar-logo.png"
      alt="Universidad de Zaragoza"
      style={{
        height,
        objectFit: "contain",
        flexShrink: 0,
        display: "block",
        // The Unizar logo has dark blue color that works on light backgrounds.
        // On dark backgrounds we invert it to make it visible.
        filter: isDark ? "brightness(0) invert(1)" : "none",
        ...style,
      }}
    />
  );
}
