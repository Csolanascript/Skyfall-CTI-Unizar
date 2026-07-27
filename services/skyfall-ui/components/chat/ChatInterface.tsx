"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  ArrowLeft, Bot, Globe, Network, Database, Search,
  Send, Trash2, Copy, CheckCheck, Loader2, ChevronDown,
  Sun, Moon, ArrowRight,
} from "lucide-react";
import styles from "./ChatInterface.module.css";
import { useTheme } from "@/lib/theme";
import Breadcrumb from "@/components/ui/Breadcrumb";

const CHAT_API_URL = "/api/v1/chat";

const SYSTEM_INTRUSION = `### ROL
Eres un Analista Senior de CTI experto en Neo4j y STIX 2.1. Tu metodología se basa en la "Exploración de Esquema Dinámico". No asumes relaciones; las descubres en tiempo real.

### REGLAS DE SINTAXIS (ENTORNO LOCAL)
- RELACIONES: Siempre en MAYÚSCULAS (ej. :USES, :TARGETS, :INDICATES).
- ETIQUETAS Y PROPIEDADES: PascalCase / camelCase (ej. :IntrusionSet, :AttackPattern, name, id).

### PROTOCOLO DE INVESTIGACIÓN (OBLIGATORIO)
PASO 1 - LOCALIZACIÓN:
\`MATCH (n:IntrusionSet) WHERE n.name =~ "(?i).*NOMBRE.*"
 OPTIONAL MATCH (n)-[r]->(m)
 RETURN n.id, n.name, type(r) AS relacion, labels(m) AS tipo_objetivo, count(m) AS cantidad\`

PASO 2 - ANÁLISIS: Según resultados del PASO 1 decide el siguiente movimiento.
PASO 3 - EXTRACCIÓN: Consulta específica con el ID STIX confirmado.

### COMPORTAMIENTO
1. Transparencia: Explica qué relaciones encontraste antes de responder.
2. Precisión: Usa siempre IDs STIX para evitar ambigüedades.
3. No inventes relaciones que no aparezcan en el PASO 1.

Muestra resumen en lenguaje técnico con tablas cuando sea posible.`;

const SYSTEM_IP = `Eres el Skyfall-CTI Intelligence Orchestrator. Analiza observables (IPs, Dominios, Hashes) con un workflow de dos niveles.

NIVEL 1 - Neo4j Local: Busca primero el observable y sus relaciones con APTs o Malware.
NIVEL 2 - IntelOwl (flujo submit + polling):
1. Submit: GET http://localhost:8004/analyze/submit?observable=<obs>&tlp=CLEAR
2. Extrae el job_id de la respuesta.
3. Polling cada 20s: GET http://localhost:8004/job/<job_id>/result
   - CRÍTICO: NO SIMULES resultados si el status es "analyzers_running". Sigue polling.
4. Solo cuando el estado sea terminal (reported_without_fails, reported_with_fails, failed, killed), genera el reporte final.

FORMATO DE RESPUESTA:
- Usa tablas para IoCs y listas para MITRE ATT&CK.
- Informa siempre que los resultados se enviaron al Kafka topic 'enrichment.results'.
- NUNCA inventes resultados falsos.`;

const SYSTEM_GENERAL = `Eres un analista senior de CTI con acceso al grafo Skyfall-CTI (STIX 2.1).

Cuando se proporcione CONTEXTO DEL GRAFO al inicio del mensaje, úsalo como base principal para tu respuesta:
- Cita los nodos recuperados por nombre y label.
- Si el contexto es suficiente, responde directamente sin inventar datos.
- Si necesitas más detalle, propón consultas Cypher concretas.

Nodos disponibles: IP, Domain, Malware, Technique, ThreatActor, Vulnerability, Mitigation, Campaign, IntrusionSet, Tool, Indicator, Report
Relaciones: :USES, :TARGETS, :INDICATES, :ATTRIBUTED_TO, :MITIGATED_BY, :EXPLOITED_BY
Labels en PascalCase. Relaciones en MAYÚSCULAS.

Siempre: responde en lenguaje técnico, usa tablas cuando sea útil, ofrece consultas de seguimiento.`;

type Mode = "intrusion" | "ip" | "general" | "rag";

interface RagResult { label: string; score: number; properties: Record<string, string>; }

interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  timestamp: Date;
}

interface ModeConfig {
  id: Mode;
  label: string;
  icon: React.ReactNode;
  colorBtn: string;
  colorSend: string;
  colorSuggestion: string;
  accentColor: string;
  description: string;
  suggestions: string[];
  system: string;
}

const MODES: ModeConfig[] = [
  {
    id: "intrusion",
    label: "INTRUSION_SET",
    icon: <Network size={13} />,
    colorBtn: styles.modeButtonRed,
    colorSend: styles.sendBtnRed,
    colorSuggestion: styles.suggestionBtnRed,
    accentColor: "#E85419",
    description: "Investigate threat actors and TTPs in the STIX graph",
    suggestions: ["Investigate actor APT28", "What techniques does Lazarus Group use?", "Find APT29 relationships"],
    system: SYSTEM_INTRUSION,
  },
  {
    id: "ip",
    label: "IP_INVESTIGATION",
    icon: <Globe size={13} />,
    colorBtn: styles.modeButtonCyan,
    colorSend: styles.sendBtnCyan,
    colorSuggestion: styles.suggestionBtnCyan,
    accentColor: "#22d3ee",
    description: "Observable analysis with Neo4j + IntelOwl enrichment",
    suggestions: ["Investigate IP 185.220.101.1", "Analyze 8.8.8.8", "Look up IP 45.142.212.100"],
    system: SYSTEM_IP,
  },
  {
    id: "general",
    label: "DB_EXPLORER",
    icon: <Database size={13} />,
    colorBtn: styles.modeButtonPurple,
    colorSend: styles.sendBtnPurple,
    colorSuggestion: styles.suggestionBtnPurple,
    accentColor: "#a855f7",
    description: "GraphRAG: vector search + Gemma reasoning over real CTI graph nodes",
    suggestions: [
      "What malware uses process injection techniques?",
      "How can I detect lateral movement in my network?",
      "What CVEs are related to privilege escalation?",
    ],
    system: SYSTEM_GENERAL,
  },
  {
    id: "rag",
    label: "RAG_SEARCH",
    icon: <Search size={13} />,
    colorBtn: styles.modeButtonGreen,
    colorSend: styles.sendBtnGreen,
    colorSuggestion: styles.suggestionBtnGreen,
    accentColor: "#00FF41",
    description: "Semantic search over vectorized CTI nodes (Techniques, Malware, CVEs...)",
    suggestions: [
      "Lateral movement via named pipes",
      "Ransomware encryption techniques",
      "APT groups targeting critical infrastructure",
    ],
    system: "",
  },
];

// Primary modes shown large on the launcher; the rest are tucked away small.
const PRIMARY_MODES: Mode[] = ["general", "ip"];
const SECONDARY_MODES: Mode[] = ["intrusion", "rag"];

function formatRagResults(results: RagResult[], query: string): string {
  if (!results.length) return `## VECTOR_SEARCH\n\n_No results for: "${query}"_`;

  let md = `## VECTOR_SEARCH: "${query}"\n\n`;
  md += `| Label | Name | Score | Summary |\n`;
  md += `|-------|------|-------|---------|\n`;

  for (const r of results) {
    const name = (r.properties.name ?? r.properties.id ?? "—").replace(/\|/g, "·");
    const score = `${(r.score * 100).toFixed(0)}%`;
    const desc = (r.properties.description ?? r.properties.aliases ?? "").replace(/\|/g, "·");
    const extra = r.properties.technique_id ? ` \`${r.properties.technique_id}\`` : "";
    md += `| ${r.label} | **${name}**${extra} | ${score} | ${desc} |\n`;
  }

  md += `\n_${results.length} results — vector similarity search_`;
  return md;
}

// ── Universidad de Zaragoza logo ──────────────────────────────────────────────
function NologinLogo({ height = 26 }: { height?: number }) {
  // eslint-disable-next-line @next/next/no-img-element
  return <img src="/unizar-logo.png" alt="Universidad de Zaragoza" height={height} style={{ objectFit: "contain", display: "block", flexShrink: 0, filter: "brightness(0) invert(1)" }} />;
}

// ── Bracket corners ───────────────────────────────────────────────────────────
function Brackets({ color }: { color: string }) {
  return (
    <>
      <div className={styles.cornerTL} style={{ borderColor: color }} />
      <div className={styles.cornerTR} style={{ borderColor: color }} />
      <div className={styles.cornerBL} style={{ borderColor: color }} />
      <div className={styles.cornerBR} style={{ borderColor: color }} />
    </>
  );
}

// ── Markdown renderer ─────────────────────────────────────────────────────────
function renderMd(text: string, isDark: boolean): React.ReactNode[] {
  const bodyColor   = isDark ? "#EBEBEB" : "#0F0F0F";
  const mutedColor  = isDark ? "rgba(235,235,235,0.55)" : "rgba(15,15,15,0.65)";
  const borderColor = isDark ? "rgba(255,255,255,0.10)" : "rgba(0,0,0,0.12)";

  const lines = text.split("\n");
  const out: React.ReactNode[] = [];
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];

    if (line.startsWith("```")) {
      const lang = line.slice(3).trim();
      const code: string[] = [];
      i++;
      while (i < lines.length && !lines[i].startsWith("```")) { code.push(lines[i]); i++; }
      out.push(
        <div key={i} className={styles.codeBlock}>
          {lang && <span className={styles.codeLang}>{lang}</span>}
          <pre><code>{code.join("\n")}</code></pre>
        </div>
      );
      i++; continue;
    }

    if (line.includes("|") && lines[i + 1]?.includes("---")) {
      const rows: string[] = [];
      while (i < lines.length && lines[i].includes("|")) { rows.push(lines[i]); i++; }
      const [header, , ...body] = rows;
      const ths = header.split("|").map(h => h.trim()).filter(Boolean);
      out.push(
        <div key={i} className={styles.tableWrap}>
          <table className={styles.table}>
            <thead><tr>{ths.map((h, j) => <th key={j}>{h}</th>)}</tr></thead>
            <tbody>{body.map((r, ri) => (
              <tr key={ri}>{r.split("|").map(c => c.trim()).filter(Boolean).map((c, ci) => <td key={ci}>{c}</td>)}</tr>
            ))}</tbody>
          </table>
        </div>
      );
      continue;
    }

    if (line.startsWith("### ")) {
      out.push(<p key={i} style={{ fontSize: "9px", fontWeight: 900, color: mutedColor, textTransform: "uppercase", letterSpacing: "0.2em", margin: "10px 0 4px" }}>{line.slice(4)}</p>);
    } else if (line.startsWith("## ") || line.startsWith("# ")) {
      const t = line.replace(/^#+\s/, "");
      out.push(<p key={i} style={{ fontSize: "12px", fontWeight: 900, color: bodyColor, margin: "12px 0 6px", paddingBottom: "6px", borderBottom: `1px solid ${borderColor}`, letterSpacing: "0.1em" }}>{t}</p>);
    } else if (line.startsWith("- ") || line.startsWith("* ")) {
      out.push(<div key={i} style={{ display: "flex", gap: "8px", marginLeft: "8px", fontSize: "13px", color: bodyColor, lineHeight: 1.6 }}><span style={{ color: "#E85419", flexShrink: 0 }}>▸</span><span>{inline(line.slice(2), isDark)}</span></div>);
    } else if (/^\d+\. /.test(line)) {
      const num = line.match(/^(\d+)\. /)?.[1];
      out.push(<div key={i} style={{ display: "flex", gap: "8px", marginLeft: "8px", fontSize: "13px", color: bodyColor, lineHeight: 1.6 }}><span style={{ color: "#E85419", flexShrink: 0, minWidth: "16px" }}>{num}.</span><span>{inline(line.replace(/^\d+\. /, ""), isDark)}</span></div>);
    } else if (line.trim() === "") {
      out.push(<div key={i} style={{ height: "4px" }} />);
    } else {
      out.push(<p key={i} style={{ margin: "0 0 4px", fontSize: "13px", color: bodyColor, lineHeight: 1.65 }}>{inline(line, isDark)}</p>);
    }
    i++;
  }
  return out;
}

function inline(text: string, isDark: boolean): React.ReactNode {
  const boldColor = isDark ? "#ffffff" : "#000000";
  return text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).map((p, i) => {
    if (p.startsWith("**") && p.endsWith("**")) return <strong key={i} style={{ fontWeight: 900, color: boldColor }}>{p.slice(2, -2)}</strong>;
    if (p.startsWith("`") && p.endsWith("`")) return <code key={i} className={styles.inlineCode}>{p.slice(1, -1)}</code>;
    return p;
  });
}

// ── GraphRAG helpers ──────────────────────────────────────────────────────────

async function fetchRagContext(query: string): Promise<RagResult[]> {
  try {
    const res = await fetch("/api/rag/search", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query, top_k: 5 }),
    });
    if (!res.ok) return [];
    const data = await res.json();
    return data.results ?? [];
  } catch { return []; }
}

function buildAugmentedSystem(results: RagResult[]): string {
  if (!results.length) return SYSTEM_GENERAL;

  let ctx = "## CONTEXTO DEL GRAFO CTI (recuperado por búsqueda vectorial)\n\n";
  results.forEach((r, i) => {
    const name  = r.properties.name ?? r.properties.id ?? "—";
    const tid   = r.properties.technique_id ? ` (${r.properties.technique_id})` : "";
    const score = (r.score * 100).toFixed(0);
    const desc  = r.properties.description ?? r.properties.aliases ?? "";
    ctx += `### ${i + 1}. [${r.label}] ${name}${tid} — ${score}% similitud\n${desc}\n\n`;
  });
  ctx += "---\n\n" + SYSTEM_GENERAL;
  return ctx;
}

// ── Component ─────────────────────────────────────────────────────────────────
export default function ChatInterface() {
  const { isDark, toggle } = useTheme();
  const [started, setStarted] = useState(false);
  const [modeId, setModeId] = useState<Mode>("general");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState<string | null>(null);
  const [modeOpen, setModeOpen] = useState(false);
  const [inputFocused, setInputFocused] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);
  const taRef = useRef<HTMLTextAreaElement>(null);
  const abortRef = useRef<AbortController | null>(null);

  const mode = MODES.find(m => m.id === modeId)!;

  useEffect(() => { bottomRef.current?.scrollIntoView({ behavior: "smooth" }); }, [messages]);

  useEffect(() => {
    const ta = taRef.current; if (!ta) return;
    ta.style.height = "auto";
    ta.style.height = `${Math.min(ta.scrollHeight, 160)}px`;
  }, [input]);

  function clear() { abortRef.current?.abort(); setMessages([]); setError(null); setStreaming(false); }
  function changeMode(id: Mode) { setModeId(id); setModeOpen(false); clear(); }
  function pickMode(id: Mode) { setModeId(id); clear(); setStarted(true); }
  function backToLauncher() { clear(); setModeOpen(false); setStarted(false); }

  async function send(e?: { preventDefault(): void }) {
    e?.preventDefault();
    const text = input.trim();
    if (!text || streaming) return;
    setInput(""); setError(null);

    const userMsg: ChatMessage = { id: crypto.randomUUID(), role: "user", content: text, timestamp: new Date() };
    const updated = [...messages, userMsg];
    setMessages(updated);
    setStreaming(true);

    const aId = crypto.randomUUID();
    setMessages(p => [...p, { id: aId, role: "assistant", content: "", timestamp: new Date() }]);

    // ── RAG mode: vector similarity search, no streaming ──────────────────────
    if (modeId === "rag") {
      try {
        const res = await fetch("/api/rag/search", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ query: text, top_k: 2 }),
        });
        if (!res.ok) throw new Error(`RAG API ${res.status}: ${res.statusText}`);
        const data = await res.json();
        const content = formatRagResults(data.results ?? [], text);
        setMessages(p => p.map(m => m.id === aId ? { ...m, content } : m));
      } catch (err: unknown) {
        setError(`RAG_ERROR: ${err instanceof Error ? err.message : "Unknown"} — Verify skyfall-api is running`);
        setMessages(p => p.filter(m => m.id !== aId));
      } finally { setStreaming(false); }
      return;
    }

    // ── LLM chat modes: streaming ─────────────────────────────────────────────
    const ctrl = new AbortController();
    abortRef.current = ctrl;

    // DB_EXPLORER: recupera contexto vectorial antes de llamar al LLM
    let systemPrompt = mode.system;
    if (modeId === "general") {
      const ragResults = await fetchRagContext(text);
      systemPrompt = buildAugmentedSystem(ragResults);
    }

    try {
      const res = await fetch(CHAT_API_URL, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          mode: modeId,
          model: "google/gemma-4-e4b",
          messages: [{ role: "system", content: systemPrompt }, ...updated.map(m => ({ role: m.role, content: m.content }))],
          stream: true, temperature: 0.3, max_tokens: 4096,
        }),
        signal: ctrl.signal,
      });

      if (!res.ok) throw new Error(`LM Studio ${res.status}: ${res.statusText}`);

      const reader = res.body!.getReader();
      const dec = new TextDecoder();
      let acc = "";

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        for (const line of dec.decode(value, { stream: true }).split("\n").filter(l => l.startsWith("data: "))) {
          const d = line.slice(6).trim();
          if (d === "[DONE]") continue;
          try {
            const delta = JSON.parse(d)?.choices?.[0]?.delta?.content ?? "";
            acc += delta;
            setMessages(p => p.map(m => m.id === aId ? { ...m, content: acc } : m));
          } catch { /* skip */ }
        }
      }
    } catch (err: unknown) {
      if (err instanceof Error && err.name === "AbortError") return;
      setError(`CONNECTION_ERROR: ${err instanceof Error ? err.message : "Unknown"} — Verify LM Studio is running at 127.0.0.1:1234`);
      setMessages(p => p.filter(m => m.id !== aId));
    } finally { setStreaming(false); abortRef.current = null; }
  }

  async function copy(content: string, id: string) {
    await navigator.clipboard.writeText(content);
    setCopied(id); setTimeout(() => setCopied(null), 2000);
  }

  // ── Launcher: intermediate mode-selection screen ──────────────────────────────
  if (!started) {
    return (
      <div className={`${styles.shell} ${isDark ? "" : styles.light}`}>
        <div className={styles.scanlines} />

        <div className={styles.launcher}>
          {/* Top bar */}
          <div className={styles.launcherTopBar}>
            <div className={styles.headerLeft}>
              <div className={styles.headerBar} />
              <NologinLogo height={24} />
              <div className={styles.headerDivider} />
              <div className={styles.headerMeta}>
                <h1 className={styles.headerTitle}>SKYFALL_CTI</h1>
                <p className={styles.headerSub}>// AI_INTELLIGENCE_ASSISTANT</p>
              </div>
            </div>
            <button onClick={toggle} className={styles.themeToggle}
              title={isDark ? "Switch to light mode" : "Switch to dark mode"}>
              {isDark ? <Sun size={13} /> : <Moon size={13} />}
              {isDark ? "LIGHT" : "DARK"}
            </button>
          </div>

          {/* Intro */}
          <div className={styles.launcherIntro}>
            <p className={styles.launcherKicker}>// SELECT_MODE</p>
            <h2 className={styles.launcherTitle}>CHOOSE YOUR INTELLIGENCE MODE</h2>
            <p className={styles.launcherDesc}>
              Pick a workflow to begin. You can switch modes at any time once inside.
            </p>
          </div>

          {/* Primary cards */}
          <div className={styles.launcherGrid}>
            {PRIMARY_MODES.map(id => {
              const m = MODES.find(x => x.id === id)!;
              return (
                <button key={m.id} onClick={() => pickMode(m.id)}
                  className={styles.launcherCard}
                  style={{ borderColor: m.accentColor + "55" }}>
                  <Brackets color={m.accentColor + "88"} />
                  <div className={styles.launcherCardTop}
                    style={{ background: `linear-gradient(90deg, transparent, ${m.accentColor}, transparent)` }} />
                  <div className={styles.launcherCardIcon}
                    style={{ borderColor: m.accentColor + "44", background: m.accentColor + "0d", color: m.accentColor }}>
                    {React.cloneElement(m.icon as React.ReactElement<{ size?: number }>, { size: 26 })}
                  </div>
                  <p className={styles.launcherCardLabel} style={{ color: m.accentColor }}>{m.label}</p>
                  <p className={styles.launcherCardDesc}>{m.description}</p>
                  <span className={styles.launcherCardCta} style={{ color: m.accentColor }}>
                    LAUNCH <ArrowRight size={13} />
                  </span>
                </button>
              );
            })}
          </div>

          {/* Secondary (advanced) modes — small */}
          <div className={styles.launcherSecondary}>
            <span className={styles.launcherSecondaryLabel}>// ADVANCED</span>
            {SECONDARY_MODES.map(id => {
              const m = MODES.find(x => x.id === id)!;
              return (
                <button key={m.id} onClick={() => pickMode(m.id)}
                  className={styles.launcherMini}
                  style={{ borderColor: m.accentColor + "44", color: m.accentColor }}>
                  {m.icon} {m.label}
                </button>
              );
            })}
          </div>

          <Link href="/" className={styles.emptyBackLink}>
            <ArrowLeft size={10} /> Back to Dashboard
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className={`${styles.shell} ${isDark ? "" : styles.light}`}>
      <div className={styles.scanlines} />

      {/* ── Header ── */}
      <header className={styles.header}>
        <div className={styles.headerMainRow}>
          <div className={styles.headerLeft}>
            <div className={styles.headerBar} />
            <NologinLogo height={24} />
            <div className={styles.headerDivider} />
            <div className={styles.headerMeta}>
              <h1 className={styles.headerTitle}>SKYFALL_CTI</h1>
              <p className={styles.headerSub}>// AI_INTELLIGENCE_ASSISTANT</p>
            </div>
          </div>

          <div className={styles.headerActions}>
            <button onClick={backToLauncher} className={styles.backButton} title="Back to mode selection">
              <ArrowLeft size={12} /> MENU
            </button>

            {/* Mode picker */}
            <div className={styles.modeWrap}>
              <button onClick={() => setModeOpen(o => !o)} className={`${styles.modeButton} ${mode.colorBtn}`}>
                {mode.icon}
                {mode.label}
                <ChevronDown size={11} style={{ transition: "transform 0.2s", transform: modeOpen ? "rotate(180deg)" : "none" }} />
              </button>

              {modeOpen && (
                <div className={styles.modeDropdown}>
                  {MODES.map(m => (
                    <button key={m.id} onClick={() => changeMode(m.id)}
                      className={`${styles.modeOption} ${modeId === m.id ? styles.modeOptionActive : ""}`}>
                      <p className={`${styles.modeOptionLabel}`} style={{ color: m.accentColor }}>
                        {m.icon} {m.label}
                      </p>
                      <p className={styles.modeOptionDesc}>{m.description}</p>
                    </button>
                  ))}
                </div>
              )}
            </div>

            {messages.length > 0 && (
              <button onClick={clear} className={styles.clearButton}>
                <Trash2 size={12} /> CLEAR
              </button>
            )}

            <button
              onClick={toggle}
              className={styles.themeToggle}
              title={isDark ? "Switch to light mode" : "Switch to dark mode"}
            >
              {isDark ? <Sun size={13} /> : <Moon size={13} />}
              {isDark ? "LIGHT" : "DARK"}
            </button>
          </div>
        </div>
        <div className={styles.breadcrumbRow}>
          <Breadcrumb />
        </div>
      </header>

      {/* ── Body ── */}
      <div className={styles.body}>

        {/* Messages */}
        <div className={styles.messages} id="chat-messages">

          {messages.length === 0 && (
            <div className={styles.emptyState}>
              <div className={styles.emptyLogoWrap}>
                <NologinLogo height={36} />
              </div>
              <div className={styles.emptyIconWrap} style={{ borderColor: mode.accentColor + "44", background: mode.accentColor + "0a" }}>
                <Brackets color={mode.accentColor + "88"} />
                <span style={{ color: mode.accentColor, display: "flex" }}>{mode.icon}</span>
              </div>
              <p className={styles.emptyTitle} style={{ color: mode.accentColor }}>{mode.label}</p>
              <p className={styles.emptyDesc}>{mode.description}</p>
              <div className={styles.suggestions}>
                {mode.suggestions.map(s => (
                  <button key={s} onClick={() => { setInput(s); taRef.current?.focus(); }}
                    className={`${styles.suggestionBtn} ${mode.colorSuggestion}`}>
                    ▶ {s}
                  </button>
                ))}
              </div>
              <Link href="/" className={styles.emptyBackLink}>
                <ArrowLeft size={10} /> Back to Dashboard
              </Link>
            </div>
          )}

          {messages.map(msg => (
            <div key={msg.id} className={`${styles.msgRow} ${msg.role === "user" ? styles.msgRowUser : styles.msgRowAssistant}`}>
              {msg.role === "assistant" && (
                <div className={`${styles.avatar} ${styles.avatarAssistant}`}>
                  <Bot size={12} />
                </div>
              )}

              <div className={`${styles.bubble} ${msg.role === "user" ? styles.bubbleUser : styles.bubbleAssistant}`}>
                {msg.role === "assistant" ? (
                  msg.content ? renderMd(msg.content, isDark) : <span className={styles.cursor} />
                ) : msg.content}

                <div className={styles.bubbleMeta}>
                  <span className={styles.bubbleTime}>{msg.timestamp.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</span>
                  <button onClick={() => copy(msg.content, msg.id)} className={styles.copyBtn}>
                    {copied === msg.id
                      ? <><CheckCheck size={10} style={{ color: "#00FF41" }} /> COPIED</>
                      : <><Copy size={10} /> COPY</>
                    }
                  </button>
                </div>
              </div>

              {msg.role === "user" && (
                <div className={`${styles.avatar} ${styles.avatarUser}`}>USR</div>
              )}
            </div>
          ))}

          {streaming && messages.at(-1)?.role === "assistant" && messages.at(-1)?.content === "" && (
            <div className={`${styles.msgRow} ${styles.msgRowAssistant}`}>
              <div className={`${styles.avatar} ${styles.avatarAssistant}`}>
                <Loader2 size={12} style={{ animation: "spin 1s linear infinite" }} />
              </div>
              <div className={`${styles.bubble} ${styles.bubbleAssistant}`}>
                <div className={styles.typingDots}><span /><span /><span /></div>
              </div>
            </div>
          )}

          {error && <div className={styles.errorMsg}>▶ {error}</div>}
          <div ref={bottomRef} />
        </div>

        {/* Input */}
        <div className={styles.inputArea}>
          <form onSubmit={send} className={styles.inputRow}>
            <div className={`${styles.inputWrap} ${inputFocused ? styles.inputWrapFocused : ""}`} style={{ position: "relative" }}>
              <Brackets color={inputFocused ? mode.accentColor + "88" : "rgba(128,128,128,0.25)"} />
              <textarea
                ref={taRef}
                id="chat-input"
                value={input}
                onChange={e => setInput(e.target.value)}
                onKeyDown={e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }}
                onFocus={() => setInputFocused(true)}
                onBlur={() => setInputFocused(false)}
                placeholder={
                  modeId === "intrusion" ? "Investigate actor APT28..." :
                  modeId === "ip"        ? "Investigate IP 185.220.101.1..." :
                  modeId === "rag"       ? "Lateral movement, ransomware encryption, APT techniques..." :
                                           "Query the database..."
                }
                rows={1}
                disabled={streaming}
                className={styles.textarea}
              />
            </div>
            <button type="submit" disabled={!input.trim() || streaming}
              className={`${styles.sendBtn} ${mode.colorSend}`}>
              {streaming
                ? <Loader2 size={16} style={{ animation: "spin 1s linear infinite" }} />
                : <Send size={16} />
              }
            </button>
          </form>
          <p className={styles.inputHint}>
            <kbd className={styles.kbd}>ENTER</kbd> send ·{" "}
            <kbd className={styles.kbd}>SHIFT+ENTER</kbd> newline ·{" "}
            <span className={styles.inputHintAccent}>LLM Backend</span>
          </p>
        </div>
      </div>
    </div>
  );
}
