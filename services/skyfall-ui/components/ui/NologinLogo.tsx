"use client";

import { useTheme } from "@/lib/theme";

interface Props {
  height?: number;
  style?: React.CSSProperties;
}

export default function NologinLogo({ height = 26, style }: Props) {
  const { isDark } = useTheme();
  const src = isDark ? "/nologin-logo-dark.png" : "/nologin-logo-light.png";
  // eslint-disable-next-line @next/next/no-img-element
  return (
    <img
      src={src}
      alt="NoLogin"
      style={{ height, objectFit: "contain", flexShrink: 0, display: "block", ...style }}
    />
  );
}
