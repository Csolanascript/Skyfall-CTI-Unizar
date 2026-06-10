"use client";

import { useCallback } from "react";
import { useRouter } from "next/navigation";
import { motion } from "framer-motion";
import { Database, ExternalLink } from "lucide-react";

function playHoverPing() {
  try {
    const AudioContextRef = window.AudioContext || (window as Window & { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!AudioContextRef) {
      return;
    }

    const ctx = new AudioContextRef();
    const oscillator = ctx.createOscillator();
    const gain = ctx.createGain();

    oscillator.type = "square";
    oscillator.frequency.setValueAtTime(880, ctx.currentTime);

    gain.gain.setValueAtTime(0.0001, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.025, ctx.currentTime + 0.01);
    gain.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + 0.08);

    oscillator.connect(gain);
    gain.connect(ctx.destination);

    oscillator.start(ctx.currentTime);
    oscillator.stop(ctx.currentTime + 0.09);

    window.setTimeout(() => {
      void ctx.close();
    }, 120);
  } catch {
    // Hover sound is purely decorative.
  }
}

export default function LaunchAdvancedConsoleButton() {
  const router = useRouter();

  const onClick = useCallback(() => {
    router.push("/explorer");
  }, [router]);

  return (
    <motion.button
      type="button"
      onClick={onClick}
      onHoverStart={playHoverPing}
      whileHover={{ scale: 1.02, y: -1 }}
      whileTap={{ scale: 0.985 }}
      className="group relative inline-flex items-center gap-2 overflow-hidden rounded-lg border border-cyber-green/70 bg-cyber-panelSoft px-3 py-2 font-mono text-xs font-semibold uppercase tracking-[0.12em] text-cyber-green shadow-[0_0_0_1px_rgba(34,197,94,0.2),0_0_18px_rgba(34,197,94,0.16)] transition"
      aria-label="Launch advanced Neo4j console"
    >
      <span className="pointer-events-none absolute inset-0 bg-gradient-to-r from-transparent via-cyber-green/10 to-transparent opacity-0 transition duration-200 group-hover:opacity-100" />
      <Database size={14} className="relative" />
      <span className="relative">LAUNCH_ADVANCED_CONSOLE</span>
      <ExternalLink size={13} className="relative" />
    </motion.button>
  );
}
