"use client";

import type { CSSProperties } from "react";
import { useTheme, CURTAIN_DURATION, CURTAIN_EASING } from "@/lib/theme";

export function CurtainOverlay() {
  const { curtainPhase, curtainColor } = useTheme();

  const style: CSSProperties = {
    position: "fixed",
    inset: 0,
    background: curtainColor,
    transformOrigin: "top",
    transform: curtainPhase === "falling" ? "scaleY(1)" : "scaleY(0)",
    transition: curtainPhase !== "idle" ? `transform ${CURTAIN_DURATION}ms ${CURTAIN_EASING}` : "none",
    zIndex: 99999,
    pointerEvents: "none",
  };

  return <div aria-hidden="true" style={style} />;
}
