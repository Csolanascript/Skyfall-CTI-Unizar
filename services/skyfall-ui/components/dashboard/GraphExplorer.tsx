"use client";

import dynamic from "next/dynamic";
import { useMemo, useState } from "react";
import { Copy, ExternalLink } from "lucide-react";

import type { StixGraphData, StixNode, StixNodeType } from "@/lib/stix-types";

const ForceGraph2D = dynamic(() => import("react-force-graph-2d"), { ssr: false });

/* ── Colours ─────────────────────────────────────────────────────────── */
const TYPE_COLORS: Record<string, string> = {
  malware:          "#ef4444",
  indicator:        "#22c55e",
  "intrusion-set":  "#f97316",
  campaign:         "#3b82f6",
  tool:             "#a855f7",
  "attack-pattern": "#f59e0b",
  infrastructure:   "#06b6d4",
  identity:         "#94a3b8",
};

const TYPE_GLOW: Record<string, string> = {
  malware:          "rgba(239,68,68,0.55)",
  indicator:        "rgba(34,197,94,0.55)",
  "intrusion-set":  "rgba(249,115,22,0.55)",
  campaign:         "rgba(59,130,246,0.55)",
  tool:             "rgba(168,85,247,0.55)",
  "attack-pattern": "rgba(245,158,11,0.55)",
  infrastructure:   "rgba(6,182,212,0.55)",
  identity:         "rgba(148,163,184,0.55)",
};

/* ── Neo4j query builder ────────────────────────────────────────────── */
const NEO4J_BROWSER_URL =
  process.env.NEXT_PUBLIC_NEO4J_BROWSER_URI
    ? `/explorer`
    : `/explorer`;

function buildCypherQuery(type: StixNodeType | "all", limit: number): string {
  if (type === "all") {
    return `MATCH (n)-[r]->(m)\nRETURN n, r, m\nLIMIT ${limit}`;
  }
  return `MATCH (n:${type.replace(/-/g, "_")})-[r]->(m)\nRETURN n, r, m\nLIMIT ${limit}`;
}

/* ── Legend pill ────────────────────────────────────────────────────── */
function LegendPill({ type, color }: { type: string; color: string }) {
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide"
      style={{ borderColor: `${color}55`, background: `${color}18`, color }}>
      <span className="inline-block h-1.5 w-1.5 rounded-full" style={{ background: color }} />
      {type}
    </span>
  );
}

/* ── Props ──────────────────────────────────────────────────────────── */
interface GraphExplorerProps {
  data: StixGraphData;
  onNodeSelect: (node: StixNode) => void;
}

type SimNode = StixNode & { x?: number; y?: number };

const TYPE_OPTIONS = ["all", ...Object.keys(TYPE_COLORS)] as const;
type FilterType = typeof TYPE_OPTIONS[number];

/* ── Component ──────────────────────────────────────────────────────── */
export default function GraphExplorer({ data, onNodeSelect }: GraphExplorerProps) {
  const [filter, setFilter] = useState<FilterType>("all");
  const [limit, setLimit] = useState<number>(120);
  const [copied, setCopied] = useState(false);

  const graphData = useMemo(() => {
    const nodes = data.nodes
      .filter((n) => filter === "all" || n.type === filter)
      .slice(0, limit);
    const nodeIds = new Set(nodes.map((n) => n.id));
    const links = data.links.filter(
      (l) => nodeIds.has(l.source as string) && nodeIds.has(l.target as string),
    );
    return { nodes, links };
  }, [data, filter, limit]);

  const cypherQuery = useMemo(
    () => buildCypherQuery(filter as StixNodeType | "all", limit),
    [filter, limit],
  );

  const neo4jLink = useMemo(() => {
    const encoded = encodeURIComponent(cypherQuery);
    return `/explorer?query=${encoded}`;
  }, [cypherQuery]);

  const copyQuery = () => {
    navigator.clipboard.writeText(cypherQuery).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    });
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
      {/* ── Toolbar ──────────────────────────────────────────── */}
      <div style={{
        display: "flex",
        flexWrap: "wrap",
        alignItems: "center",
        gap: "0.6rem",
        padding: "0.65rem 0.9rem",
        background: "rgba(8,16,33,0.82)",
        border: "1px solid rgba(125,151,188,0.2)",
        borderRadius: "0.75rem",
        backdropFilter: "blur(8px)",
      }}>
        <span style={{ fontSize: "0.68rem", letterSpacing: "0.14em", textTransform: "uppercase", color: "#9fb0c8", marginRight: "0.25rem" }}>
          Filter
        </span>
        {TYPE_OPTIONS.map((t) => (
          <button
            key={t}
            onClick={() => setFilter(t)}
            style={{
              padding: "0.2rem 0.65rem",
              borderRadius: "999px",
              border: `1px solid ${filter === t ? (TYPE_COLORS[t] ?? "rgba(67,177,255,0.8)") : "rgba(125,151,188,0.2)"}`,
              background: filter === t ? `${TYPE_COLORS[t] ?? "rgba(67,177,255,0.15)"}22` : "transparent",
              color: filter === t ? (TYPE_COLORS[t] ?? "#43b1ff") : "#9fb0c8",
              fontSize: "0.7rem",
              fontWeight: 600,
              textTransform: "uppercase",
              letterSpacing: "0.07em",
              cursor: "pointer",
              transition: "all 0.18s ease",
            }}
          >
            {t}
          </button>
        ))}

        <div style={{ marginLeft: "auto", display: "flex", alignItems: "center", gap: "0.5rem" }}>
          <span style={{ fontSize: "0.68rem", color: "#9fb0c8" }}>Limit</span>
          {[60, 120, 300].map((l) => (
            <button
              key={l}
              onClick={() => setLimit(l)}
              style={{
                padding: "0.2rem 0.55rem",
                borderRadius: "6px",
                border: `1px solid ${limit === l ? "rgba(67,177,255,0.6)" : "rgba(125,151,188,0.2)"}`,
                background: limit === l ? "rgba(67,177,255,0.12)" : "transparent",
                color: limit === l ? "#43b1ff" : "#9fb0c8",
                fontSize: "0.7rem",
                fontWeight: 600,
                cursor: "pointer",
              }}
            >
              {l}
            </button>
          ))}
          <span style={{ fontSize: "0.7rem", color: "#9fb0c8" }}>
            — showing <strong style={{ color: "#e6edf8" }}>{graphData.nodes.length}</strong> nodes / <strong style={{ color: "#e6edf8" }}>{graphData.links.length}</strong> links
          </span>
        </div>
      </div>

      {/* ── Graph canvas ─────────────────────────────────────── */}
      <div style={{
        height: "60vh",
        minHeight: "420px",
        width: "100%",
        overflow: "hidden",
        borderRadius: "0.85rem",
        border: "1px solid rgba(67,177,255,0.22)",
        background: "#020617",
        boxShadow: "0 0 32px rgba(59,130,246,0.18)",
        position: "relative",
      }}>
        <ForceGraph2D
          graphData={graphData}
          cooldownTicks={120}
          d3AlphaDecay={0.018}
          d3VelocityDecay={0.28}
          nodeRelSize={6}
          linkColor={() => "rgba(148,163,184,0.18)"}
          linkWidth={0.8}
          linkDirectionalArrowLength={4}
          linkDirectionalArrowRelPos={1}
          backgroundColor="#020617"
          enableNodeDrag
          nodeLabel={(n) => {
            const node = n as StixNode;
            return `${node.name} (${node.type})`;
          }}
          nodeCanvasObject={(node, ctx, globalScale) => {
            const n = node as SimNode;
            const label = n.name;
            const color = TYPE_COLORS[n.type] || "#94a3b8";
            const glow  = TYPE_GLOW[n.type]  || "rgba(148,163,184,0.4)";

            const R = Math.max(5, 7 / Math.sqrt(globalScale));
            const fontSize = Math.max(10, 11 / globalScale);

            // Glow halo
            ctx.beginPath();
            ctx.arc(n.x || 0, n.y || 0, R * 2.1, 0, 2 * Math.PI, false);
            const grad = ctx.createRadialGradient(n.x || 0, n.y || 0, R * 0.5, n.x || 0, n.y || 0, R * 2.1);
            grad.addColorStop(0, glow);
            grad.addColorStop(1, "transparent");
            ctx.fillStyle = grad;
            ctx.fill();

            // Node circle
            ctx.beginPath();
            ctx.arc(n.x || 0, n.y || 0, R, 0, 2 * Math.PI, false);
            ctx.fillStyle = color;
            ctx.fill();
            ctx.strokeStyle = "rgba(255,255,255,0.2)";
            ctx.lineWidth = 0.5;
            ctx.stroke();

            // Label with background pill
            ctx.font = `${fontSize}px Inter, sans-serif`;
            const textW = ctx.measureText(label).width;
            const pad = fontSize * 0.35;
            const lx = (n.x || 0) + R + 3;
            const ly = n.y || 0;

            // pill bg
            ctx.beginPath();
            ctx.roundRect(lx - pad, ly - fontSize * 0.6, textW + pad * 2, fontSize * 1.2, 3);
            ctx.fillStyle = "rgba(5,11,22,0.72)";
            ctx.fill();

            // text
            ctx.fillStyle = "#e2e8f0";
            ctx.textAlign = "left";
            ctx.textBaseline = "middle";
            ctx.fillText(label, lx, ly);
          }}
          nodeCanvasObjectMode={() => "replace"}
          onNodeClick={(node) => onNodeSelect(node as StixNode)}
          onNodeRightClick={(node) => onNodeSelect(node as StixNode)}
        />

        {/* Legend overlay */}
        <div style={{
          position: "absolute",
          bottom: "0.75rem",
          left: "0.75rem",
          display: "flex",
          flexWrap: "wrap",
          gap: "0.35rem",
          maxWidth: "420px",
          pointerEvents: "none",
        }}>
          {Object.entries(TYPE_COLORS).map(([t, c]) => (
            <LegendPill key={t} type={t} color={c} />
          ))}
        </div>
      </div>

      {/* ── Cypher query panel ───────────────────────────────── */}
      <div style={{
        background: "rgba(8,16,33,0.85)",
        border: "1px solid rgba(67,177,255,0.25)",
        borderRadius: "0.85rem",
        overflow: "hidden",
        backdropFilter: "blur(10px)",
      }}>
        {/* Header */}
        <div style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          padding: "0.55rem 0.9rem",
          borderBottom: "1px solid rgba(67,177,255,0.15)",
          background: "rgba(67,177,255,0.05)",
        }}>
          <span style={{
            fontFamily: "monospace",
            fontSize: "0.7rem",
            textTransform: "uppercase",
            letterSpacing: "0.14em",
            color: "#43b1ff",
            fontWeight: 700,
          }}>
            ⬡ Neo4j Cypher — Equivalent Query
          </span>
          <div style={{ display: "flex", gap: "0.5rem" }}>
            <button
              onClick={copyQuery}
              title="Copy to clipboard"
              style={{
                display: "inline-flex",
                alignItems: "center",
                gap: "0.35rem",
                padding: "0.3rem 0.7rem",
                borderRadius: "6px",
                border: "1px solid rgba(67,177,255,0.35)",
                background: copied ? "rgba(76,232,157,0.15)" : "rgba(67,177,255,0.1)",
                color: copied ? "#4ce89d" : "#43b1ff",
                fontSize: "0.7rem",
                fontWeight: 700,
                cursor: "pointer",
                transition: "all 0.18s",
              }}
            >
              <Copy size={11} />
              {copied ? "Copied!" : "Copy"}
            </button>
            <a
              href={NEO4J_BROWSER_URL}
              target="_blank"
              rel="noreferrer"
              title="Open Neo4j Browser"
              style={{
                display: "inline-flex",
                alignItems: "center",
                gap: "0.35rem",
                padding: "0.3rem 0.7rem",
                borderRadius: "6px",
                border: "1px solid rgba(168,85,247,0.4)",
                background: "rgba(168,85,247,0.1)",
                color: "#a855f7",
                fontSize: "0.7rem",
                fontWeight: 700,
                textDecoration: "none",
                transition: "all 0.18s",
              }}
            >
              <ExternalLink size={11} />
              Open in Neo4j Browser
            </a>
          </div>
        </div>

        {/* Query code */}
        <pre style={{
          margin: 0,
          padding: "0.85rem 1rem",
          fontFamily: "'JetBrains Mono', 'Fira Code', monospace",
          fontSize: "0.82rem",
          lineHeight: 1.65,
          color: "#e2e8f0",
          overflowX: "auto",
          background: "transparent",
          whiteSpace: "pre-wrap",
          wordBreak: "break-word",
        }}>
          {/* Syntax highlight manually */}
          {cypherQuery.split("\n").map((line, i) => {
            const highlighted = line
              .replace(/(MATCH|RETURN|LIMIT|WHERE|WITH|OPTIONAL)/g, '<span style="color:#43b1ff;font-weight:700">$1</span>')
              .replace(/(\(n\)|\(m\)|\(n:[^)]+\))/g, '<span style="color:#22c55e">$1</span>')
              .replace(/(\[r\])/g, '<span style="color:#f97316">$1</span>')
              .replace(/(-\[r\]->)/g, '<span style="color:#f97316">$1</span>')
              .replace(/(\d+)$/, '<span style="color:#f59e0b">$1</span>');
            return (
              <span key={i} dangerouslySetInnerHTML={{ __html: highlighted + "\n" }} />
            );
          })}
        </pre>

        {/* Footer hint */}
        <div style={{
          padding: "0.45rem 1rem",
          borderTop: "1px solid rgba(125,151,188,0.1)",
          background: "rgba(2,6,17,0.4)",
          display: "flex",
          alignItems: "center",
          gap: "0.5rem",
        }}>
          <span style={{ fontSize: "0.68rem", color: "#9fb0c8" }}>
            💡 Tip: Click <strong style={{ color: "#a855f7" }}>Open in Neo4j Browser</strong> to run this query interactively. You can also paste it into the Neo4j Cypher editor at <code style={{ color: "#43b1ff", fontSize: "0.68rem" }}>/explorer</code>.
          </span>
        </div>
      </div>
    </div>
  );
}
