"use client";

import { useEffect, useState, useCallback } from "react";
import { ExternalLink, Rss, RefreshCw, ArrowLeft, Search, X } from "lucide-react";
import Link from "next/link";
import { useTheme } from "@/lib/theme";
import Breadcrumb from "@/components/ui/Breadcrumb";
import NologinLogo from "@/components/ui/NologinLogo";

interface NewsItem {
  title: string;
  link: string;
  source: string;
  source_color: string;
  date: string;
  iso_date: string;
  summary: string;
}

function Brackets({ color, size = 8 }: { color: string; size?: number }) {
  const corner = (top: boolean, right: boolean): React.CSSProperties => ({
    position: "absolute", width: size, height: size,
    ...(top ? { top: -1 } : { bottom: -1 }),
    ...(right ? { right: -1 } : { left: -1 }),
    borderTop: top ? `1px solid ${color}` : undefined,
    borderBottom: !top ? `1px solid ${color}` : undefined,
    borderLeft: !right ? `1px solid ${color}` : undefined,
    borderRight: right ? `1px solid ${color}` : undefined,
  });
  return (
    <>
      <div style={corner(true, false)} />
      <div style={corner(true, true)} />
      <div style={corner(false, false)} />
      <div style={corner(false, true)} />
    </>
  );
}

function NewsCard({ item, C }: { item: NewsItem; C: ReturnType<typeof useTheme>["C"] }) {
  const [hov, setHov] = useState(false);
  return (
    <a
      href={item.link}
      target="_blank"
      rel="noopener noreferrer"
      onMouseEnter={() => setHov(true)}
      onMouseLeave={() => setHov(false)}
      style={{
        display: "flex", flexDirection: "column", gap: 10,
        padding: "16px 18px", textDecoration: "none",
        border: `1px solid ${hov ? item.source_color + "55" : C.border}`,
        background: hov ? `${item.source_color}06` : C.surface,
        position: "relative", transition: "border-color 150ms, background 150ms",
        boxSizing: "border-box", cursor: "pointer",
      }}
    >
      <Brackets color={hov ? item.source_color : C.border} size={7} />

      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
        <span style={{
          fontSize: 8, fontWeight: 700, letterSpacing: "0.18em",
          color: item.source_color, padding: "2px 7px",
          border: `1px solid ${item.source_color}44`,
          background: `${item.source_color}11`,
          whiteSpace: "nowrap", flexShrink: 0,
        }}>
          {item.source.toUpperCase()}
        </span>
        <span style={{ fontSize: 8, color: C.muted, letterSpacing: "0.08em", whiteSpace: "nowrap" }}>
          {item.date}
        </span>
      </div>

      <div style={{
        fontSize: 11, fontWeight: 700, letterSpacing: "0.04em",
        color: hov ? "#fff" : C.white, lineHeight: 1.45,
        transition: "color 150ms",
      }}>
        {item.title}
      </div>

      {item.summary && (
        <div style={{
          fontSize: 9, color: C.muted, lineHeight: 1.6,
          letterSpacing: "0.03em", flexGrow: 1,
        }}>
          {item.summary}
        </div>
      )}

      <div style={{
        display: "flex", alignItems: "center", gap: 5, marginTop: 2,
        fontSize: 8, letterSpacing: "0.14em",
        color: hov ? item.source_color : C.muted,
        transition: "color 150ms",
      }}>
        <ExternalLink size={9} />
        READ FULL ARTICLE
      </div>
    </a>
  );
}

const ALL_SOURCES = ["All", "BleepingComputer", "The Hacker News", "Krebs on Security", "Dark Reading", "SecurityWeek"];

export default function NewsPage() {
  const { C, isDark, toggle } = useTheme();
  const [items, setItems] = useState<NewsItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [query, setQuery] = useState("");
  const [source, setSource] = useState("All");
  const [clock, setClock] = useState("");

  useEffect(() => {
    const tick = () => setClock(new Date().toISOString().replace("T", " ").slice(0, 19) + " UTC");
    tick();
    const t = setInterval(tick, 1000);
    return () => clearInterval(t);
  }, []);

  const load = useCallback(async (bust = false) => {
    try {
      const url = bust
        ? `/api/dashboard/news/all?bust=${Date.now()}`
        : "/api/dashboard/news/all";
      const resp = await fetch(url, { cache: "no-store" });
      if (!resp.ok) throw new Error("fetch failed");
      const data = await resp.json();
      setItems(data.items || []);
      setError(false);
    } catch {
      setError(true);
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  function handleRefresh() {
    setRefreshing(true);
    load(true);
  }

  const filtered = items.filter((item) => {
    const matchSource = source === "All" || item.source === source;
    const q = query.trim().toLowerCase();
    const matchQuery = !q ||
      item.title.toLowerCase().includes(q) ||
      item.summary.toLowerCase().includes(q) ||
      item.source.toLowerCase().includes(q);
    return matchSource && matchQuery;
  });

  const sourceColors: Record<string, string> = {
    "BleepingComputer": "#FF4500",
    "The Hacker News": "#00BFFF",
    "Krebs on Security": "#00FF7F",
    "Dark Reading": "#FF8C00",
    "SecurityWeek": "#9370DB",
  };

  return (
    <div style={{
      background: C.bg, color: C.white, minHeight: "100vh",
      fontFamily: C.mono, fontSize: 13, position: "relative",
      display: "flex", flexDirection: "column",
    }}>
      {/* Scanlines */}
      {isDark && (
        <div style={{
          position: "fixed", inset: 0, pointerEvents: "none", zIndex: 9998,
          background: "repeating-linear-gradient(0deg,transparent,transparent 3px,rgba(0,0,0,0.07) 3px,rgba(0,0,0,0.07) 4px)",
        }} />
      )}

      {/* Header */}
      <header style={{
        borderBottom: `1px solid ${C.redDim}`, padding: "10px 28px 0",
        display: "flex", flexDirection: "column",
        background: C.surface, position: "sticky", top: 0, zIndex: 200, flexShrink: 0,
      }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", paddingBottom: 10 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
            <div style={{ width: 3, height: 22, background: C.red, boxShadow: C.redGlow, flexShrink: 0 }} />
            <NologinLogo height={26} />
            <div style={{ width: 1, height: 22, background: C.border, flexShrink: 0 }} />
            <div>
              <div style={{ fontSize: 14, fontWeight: 900, letterSpacing: "0.38em", color: C.white }}>
                THREAT_NEWS
              </div>
              <div style={{ fontSize: 8, color: C.muted, letterSpacing: "0.18em" }}>
                // CYBERSECURITY_INTELLIGENCE_FEED
              </div>
            </div>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 14, fontSize: 10, color: C.muted }}>
            <span style={{ color: C.green, letterSpacing: "0.12em" }}>● ONLINE</span>
            <span>{clock}</span>
            <button
              onClick={toggle}
              style={{
                background: "none", border: `1px solid ${C.redDim}`,
                color: C.muted, cursor: "pointer", padding: "4px 10px",
                display: "flex", alignItems: "center", gap: 5,
                fontFamily: C.mono, fontSize: 9, letterSpacing: "0.12em",
              }}
            >
              {isDark ? "LIGHT" : "DARK"}
            </button>
          </div>
        </div>
        <div style={{ paddingBottom: 7, paddingLeft: 17 }}>
          <Breadcrumb />
        </div>
      </header>

      <main style={{
        flex: 1, padding: "40px 28px", boxSizing: "border-box",
        maxWidth: 1200, width: "100%", margin: "0 auto",
        display: "flex", flexDirection: "column", gap: 28,
      }}>
        {/* Back + title row */}
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
          <div style={{ display: "flex", alignItems: "center", gap: 16 }}>
            <Link
              href="/"
              style={{
                display: "flex", alignItems: "center", gap: 6,
                fontSize: 9, letterSpacing: "0.14em", color: C.muted,
                textDecoration: "none", padding: "5px 10px",
                border: `1px solid ${C.border}`,
              }}
            >
              <ArrowLeft size={9} />
              BACK
            </Link>
            <div style={{ display: "flex", alignItems: "center", gap: 10, fontSize: 9, letterSpacing: "0.28em", color: C.muted }}>
              <span style={{ color: C.redDim }}>——</span>
              <Rss size={9} style={{ color: C.red }} />
              THREAT INTELLIGENCE NEWS — LAST 30 DAYS
              <span style={{ color: C.redDim }}>——</span>
            </div>
          </div>
          <button
            onClick={handleRefresh}
            disabled={refreshing || loading}
            style={{
              background: "none", border: `1px solid ${C.border}`, color: C.muted,
              cursor: "pointer", padding: "5px 12px", fontFamily: C.mono,
              fontSize: 8, letterSpacing: "0.12em", display: "flex", alignItems: "center", gap: 4,
              opacity: (refreshing || loading) ? 0.4 : 1, transition: "opacity 150ms",
            }}
          >
            <RefreshCw size={8} style={{ animation: refreshing ? "spin 1s linear infinite" : undefined }} />
            {refreshing ? "LOADING" : "REFRESH"}
          </button>
        </div>

        {/* Search + filter bar */}
        <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
          {/* Search input */}
          <div style={{
            display: "flex", alignItems: "center", gap: 8,
            border: `1px solid ${C.border}`, padding: "6px 12px",
            background: C.surface, flex: "1 1 260px", minWidth: 200, maxWidth: 400,
            position: "relative",
          }}>
            <Search size={10} style={{ color: C.muted, flexShrink: 0 }} />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="SEARCH HEADLINES..."
              style={{
                flex: 1, background: "transparent", border: "none", outline: "none",
                fontFamily: C.mono, fontSize: 10, color: C.white,
                letterSpacing: "0.06em",
              }}
            />
            {query && (
              <button
                onClick={() => setQuery("")}
                style={{ background: "none", border: "none", color: C.muted, cursor: "pointer", padding: 0 }}
              >
                <X size={10} />
              </button>
            )}
          </div>

          {/* Source filter pills */}
          <div style={{ display: "flex", gap: 0, flexWrap: "nowrap", overflowX: "auto" }}>
            {ALL_SOURCES.map((s) => {
              const active = source === s;
              const color = s === "All" ? C.red : (sourceColors[s] || C.red);
              return (
                <button
                  key={s}
                  onClick={() => setSource(s)}
                  style={{
                    padding: "5px 12px", fontSize: 8, fontWeight: 700, letterSpacing: "0.14em",
                    fontFamily: C.mono, cursor: "pointer", whiteSpace: "nowrap",
                    border: `1px solid ${active ? color : C.border}`,
                    borderRight: s !== "SecurityWeek" ? "none" : `1px solid ${active ? color : C.border}`,
                    background: active ? `${color}15` : "transparent",
                    color: active ? color : C.muted,
                    transition: "all 120ms",
                  }}
                >
                  {s === "All" ? "ALL SOURCES" : s.toUpperCase()}
                </button>
              );
            })}
          </div>

          {/* Count */}
          {!loading && (
            <span style={{ fontSize: 8, color: C.muted, letterSpacing: "0.1em", whiteSpace: "nowrap" }}>
              {filtered.length} ARTICLES
            </span>
          )}
        </div>

        {/* Loading skeletons */}
        {loading && (
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(280px, 1fr))", gap: 12 }}>
            {Array.from({ length: 12 }).map((_, i) => (
              <div key={i} style={{
                height: 180, border: `1px solid ${C.border}`, background: C.surface,
                position: "relative", overflow: "hidden",
              }}>
                <div style={{
                  position: "absolute", inset: 0,
                  background: `linear-gradient(90deg, transparent, ${isDark ? "rgba(255,255,255,0.03)" : "rgba(0,0,0,0.04)"}, transparent)`,
                  animation: "shimmer 1.5s infinite",
                }} />
              </div>
            ))}
          </div>
        )}

        {/* Error */}
        {!loading && error && (
          <div style={{
            padding: "40px", border: `1px solid ${C.redDim}`, background: "rgba(232,84,25,0.04)",
            color: C.muted, fontSize: 10, letterSpacing: "0.1em", textAlign: "center",
          }}>
            // FEED UNAVAILABLE — network error or RSS source unreachable
          </div>
        )}

        {/* Grid */}
        {!loading && !error && filtered.length > 0 && (
          <div style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fill, minmax(280px, 1fr))",
            gap: 12, alignItems: "start",
          }}>
            {filtered.map((item, idx) => (
              <NewsCard key={idx} item={item} C={C} />
            ))}
          </div>
        )}

        {/* Empty */}
        {!loading && !error && filtered.length === 0 && (
          <div style={{
            padding: "40px", border: `1px solid ${C.border}`,
            color: C.muted, fontSize: 10, letterSpacing: "0.1em", textAlign: "center",
          }}>
            // NO ARTICLES MATCH YOUR FILTERS
          </div>
        )}
      </main>

      <footer style={{
        borderTop: `1px solid ${C.redDim}`, padding: "12px 28px",
        display: "flex", justifyContent: "space-between", alignItems: "center",
        background: C.surface, flexShrink: 0,
      }}>
        <span style={{ fontSize: 8, color: C.muted, letterSpacing: "0.18em" }}>
          SKYFALL_CTI // THREAT_INTELLIGENCE_COMMAND_CENTER
        </span>
        <NologinLogo height={26} />
      </footer>

      <style>{`
        @keyframes shimmer { 0%{transform:translateX(-100%)} 100%{transform:translateX(100%)} }
        @keyframes spin { 0%{transform:rotate(0deg)} 100%{transform:rotate(360deg)} }
      `}</style>
    </div>
  );
}
