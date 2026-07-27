"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import React, { FormEvent, ReactNode, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { gsap } from "gsap";
import { useGSAP } from "@gsap/react";
import {
  Activity,
  AlertTriangle,
  ArrowLeft,
  BarChart3,
  Database,
  CheckCircle2,
  Clock3,
  Copy,
  Download,
  ExternalLink,
  FileText,
  Fingerprint,
  Gauge,
  Globe,
  History,
  Info,
  Link2,
  Loader2,
  MapPinned,
  Moon,
  Network,
  Radar,
  ScanSearch,
  ShieldCheck,
  Sparkles,
  Sun,
  Target,
  Waypoints,
  X,
} from "lucide-react";
import IOCGlobeMap from "@/components/intelowl/IOCGlobeMap";
import IOCGraphModal from "@/components/explore/IOCGraphModal";
import styles from "./ObservableAnalyzerPage.module.css";
import { useTheme } from "@/lib/theme";
import Breadcrumb from "@/components/ui/Breadcrumb";

gsap.registerPlugin(useGSAP);

type AnalyzerMode = "ip" | "hash" | "domain";
type ResultTab = "external" | "local";

const ForceGraph2D = dynamic(() => import("react-force-graph-2d"), {
  ssr: false,
}) as unknown as React.ComponentType<Record<string, unknown>>;

type AnalyzeResponse = {
  job_id?: number;
  status?: string;
  result?: Record<string, unknown> | null;
  stix_bundle?: Record<string, unknown> | null;
  resolved_ips?: Record<string, unknown>[] | null;
};

interface ObservableAnalyzerPageProps {
  mode: AnalyzerMode;
  title: string;
  subtitle: string;
  placeholder: string;
}

interface AnalyzerReportSummary {
  name: string;
  status: string;
  processTime: number | null;
  errors: string[];
}

interface AnalyzerReportDetail extends AnalyzerReportSummary {
  id: number | null;
  type: string | null;
  startTime: string | null;
  endTime: string | null;
  description: string | null;
  parameters: Record<string, unknown> | null;
  report: unknown;
  dataModel: Record<string, unknown> | null;
  raw: Record<string, unknown>;
}

interface AnalysisHistoryEntry {
  id: string;
  mode: AnalyzerMode;
  observable: string;
  tlp: string;
  createdAt: string;
  status: string;
  jobId: number | null;
  analyzersTotal: number;
  analyzersSuccess: number;
  analyzersFailed: number;
}



interface IntelCategoryCount {
  name: string;
  count: number;
}

interface IntelTargetCountry {
  country: string;
  value: number;
  percent: number;
}

interface IntelReferenceLink {
  label: string;
  href: string;
  source: string;
}

interface StixSighting {
  id: string;
  source: string;
  description: string;
  firstSeen: string | null;
  lastSeen: string | null;
  count: number;
  reputation: string | null;
  scores: { aggressiveness: number; threat: number; trust: number; anomaly: number; total: number } | null;
  behaviors: string[];
  vtMaliciousEngines: string[];
  vtSuspiciousEngines: string[];
  vtMaliciousCount: number;
  vtSuspiciousCount: number;
}

interface StixAttackPattern {
  id: string;
  name: string;
  mitreId: string | null;
  description: string | null;
  source: string;
}

interface StixNote {
  id: string;
  abstract: string;
  content: string;
  source: string;
}

interface StixInfrastructure {
  id: string;
  name: string;
  description: string | null;
  asn: number | null;
  network: string | null;
  source: string;
}

interface OtxPulseIndicator {
  id: string;
  value: string;
  iocType: string;
  pulseName: string;
  pulseId: string;
  tags: string[];
  isActive: boolean;
  whoisLink: string | null;
  country: string | null;
  countryCode: string | null;
  city: string | null;
  asn: string | null;
  pulseCount: number;
}

interface OtxPulseReport {
  id: string;
  name: string;
  description: string | null;
  pulseId: string;
  indicatorCount: number;
}

interface HashYaraRule {
  ruleName: string;
  author: string | null;
  description: string | null;
  tags: string[];
}

interface HashVendorIntelEntry {
  vendor: string;
  verdict: string | null;
  malwareName: string | null;
  link: string | null;
  score: number | null;
  tags: string[];
}

interface HashPeSection {
  name: string;
  entropy: number | null;
  virtualAddress: number | null;
  virtualSize: number | null;
  rawSize: number | null;
}

interface HashPeImport {
  library: string;
  count: number;
}

interface ResolvedIpGeoPoint {
  ip: string;
  lat: number;
  lng: number;
  country?: string;
  countryCode?: string;
  isp?: string;
  asn?: number;
}

interface InvestigationGraphNode {
  id: string;
  label: string;
  group: string;
  path: string;
  details: string;
  val: number;
  properties?: Record<string, unknown>;
  x?: number;
  y?: number;
}

interface InvestigationGraphLink {
  source: string;
  target: string;
  label: string;
  color?: string;
}

interface InvestigationGraphData {
  nodes: InvestigationGraphNode[];
  links: InvestigationGraphLink[];
  truncated: boolean;
}

interface LocalGraphNode {
  id: string;
  labels: string[];
  properties: Record<string, unknown>;
}

interface LocalGraphRelationship {
  id: string;
  source: string;
  target: string;
  relationship_type: string;
  properties: Record<string, unknown>;
}

interface LocalGraphPayload {
  nodes: LocalGraphNode[];
  relationships: LocalGraphRelationship[];
}

interface LocalGraphLookupState {
  status: "idle" | "loading" | "success" | "error";
  message: string | null;
  graph: LocalGraphPayload | null;
}

interface DashboardSummaryData {
  jobId: number | null;
  status: string;
  observableValue: string;
  bundleId: string | null;
  indicatorId: string | null;
  processTime: number | null;
  receivedAt: string | null;
  finishedAt: string | null;
  analyzersRequested: number;
  analyzerReports: AnalyzerReportSummary[];
  analyzerSuccess: number;
  analyzerFailed: number;
  stixObjectCount: number;
  playbook: string | null;
  warningsCount: number;
  errorsCount: number;
  countryCode: string | null;
  isp: string | null;
  asn: number | null;
  resolutions: string[];
  confidence: number | null;
  vtMalicious: number | null;
  vtTotalEngines: number | null;
  abuseConfidenceScore: number | null;
  totalReports: number | null;
  distinctUsers: number | null;
  usageType: string | null;
  domain: string | null;
  asOwner: string | null;
  network: string | null;
  geoCity: string | null;
  geoRegion: string | null;
  timezone: string | null;
  latitude: number | null;
  longitude: number | null;
  behaviorLabels: string[];
  mitreTechniques: string[];
  abuseCategories: IntelCategoryCount[];
  targetCountries: IntelTargetCountry[];
  intelligenceLinks: IntelReferenceLink[];
  riskScore: number;
  riskLevel: "LOW" | "MEDIUM" | "HIGH";
  riskReasons: string[];
  stixSightings: StixSighting[];
  stixAttackPatterns: StixAttackPattern[];
  stixNotes: StixNote[];
  stixInfrastructure: StixInfrastructure[];
  otxIndicators: OtxPulseIndicator[];
  otxPulseReports: OtxPulseReport[];
  crowdsecBlocklists: string[];
  crowdsecBackgroundNoise: string | null;
  crowdsecDaysAge: number | null;
  crowdsecScoreOverall: Record<string, number> | null;
  vtMaliciousEngines: string[];
  vtSuspiciousEngines: string[];
  abuseIsWhitelisted: boolean | null;
  abuseIsTor: boolean | null;
  domainStatus: string | null;
  resolvedIpGeoPoints: ResolvedIpGeoPoint[];
  urlscanScreenshot: string | null;
  urlscanScreenshots: string[];
  urlscanReportUrl: string | null;
  hashYaraRules: HashYaraRule[];
  hashVendorIntel: HashVendorIntelEntry[];
  hashFileType: string | null;
  hashFileArch: string | null;
  hashFileSize: number | null;
  hashOriginCountry: string | null;
  hashDeliveryMethod: string | null;
  hashPeSections: HashPeSection[];
  hashPeImports: HashPeImport[];
  hashMd5: string | null;
  hashSha1: string | null;
  hashSha256: string | null;
  hashTriageScore: number | null;
  hashTriageTags: string[];
  hashKasperskyVerdict: string | null;
}

const HASH_PATTERN = /^(?:[A-Fa-f0-9]{32}|[A-Fa-f0-9]{40}|[A-Fa-f0-9]{64}|[A-Fa-f0-9]{128})$/;
const IPV4_PATTERN = /^(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)(?:\.(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)){3}$/;
const MAX_GRAPH_NODES = 4500;
const LOCAL_GRAPH_QUERY_LIMIT = 160;
const GRAPH_NODE_PALETTE = [
  "#60a5fa",
  "#34d399",
  "#fbbf24",
  "#f472b6",
  "#22d3ee",
  "#a78bfa",
  "#fb7185",
  "#4ade80",
  "#f59e0b",
];
const LOCAL_IP_PROPERTY_KEYS = [
  "value",
  "observable",
  "observable_name",
  "ip",
  "ipv4",
  "ipv6",
  "address",
  "ioc",
  "indicator",
  "x_opencti_value",
];
const LOCAL_HASH_PROPERTY_KEYS = [
  "value",
  "observable",
  "observable_name",
  "hash",
  "md5",
  "sha1",
  "sha256",
  "sha512",
  "sha3_256",
  "ioc",
  "indicator",
  "x_opencti_value",
];
const LOCAL_DOMAIN_PROPERTY_KEYS = [
  "value",
  "observable",
  "observable_name",
  "domain",
  "domain_name",
  "hostname",
  "fqdn",
  "name",
  "ioc",
  "indicator",
  "x_opencti_value",
];
const ANALYSIS_HISTORY_STORAGE_KEY = "skyfall:intelowl:analysis-history:v1";
const MAX_ANALYSIS_HISTORY = 10;

function truncateText(value: string, max = 92): string {
  if (value.length <= max) {
    return value;
  }
  return `${value.slice(0, max - 1)}…`;
}

function toNodeDetail(value: unknown): string {
  if (value === null) {
    return "null";
  }
  if (typeof value === "string") {
    return truncateText(value, 420);
  }
  if (typeof value === "number" || typeof value === "boolean") {
    return String(value);
  }
  if (Array.isArray(value)) {
    return `Array(${value.length})`;
  }
  if (typeof value === "object") {
    return `Object(${Object.keys(value as Record<string, unknown>).length})`;
  }
  return String(value);
}

function hashText(value: string): number {
  let hash = 0;
  for (let index = 0; index < value.length; index += 1) {
    hash = (hash << 5) - hash + value.charCodeAt(index);
    hash |= 0;
  }
  return Math.abs(hash);
}

function pickGraphNodeColor(group: string): string {
  return GRAPH_NODE_PALETTE[hashText(group || "unknown") % GRAPH_NODE_PALETTE.length];
}

function pickLocalNodeLabel(properties: Record<string, unknown>, fallback: string): string {
  const candidates = [
    properties.name,
    properties.value,
    properties.observable_name,
    properties.observable,
    properties.indicator,
    properties.ip,
    properties.hash,
    properties.sha256,
    properties.sha1,
    properties.md5,
    properties.domain,
    properties.url,
  ];

  for (const candidate of candidates) {
    if (typeof candidate === "string" && candidate.trim().length > 0) {
      return candidate;
    }
  }

  return fallback;
}

function toLocalNodeDetails(properties: Record<string, unknown>, fallback: string): string {
  const entries = Object.entries(properties)
    .slice(0, 6)
    .map(([key, value]) => `${key}=${truncateText(toNodeDetail(value), 48)}`);

  if (entries.length === 0) {
    return fallback;
  }

  return entries.join(" | ");
}

function buildLocalGraphLookupQuery(mode: AnalyzerMode, observableValue: string): {
  query: string;
  params: Record<string, unknown>;
} {
  const candidateKeys = mode === "ip" ? LOCAL_IP_PROPERTY_KEYS : mode === "domain" ? LOCAL_DOMAIN_PROPERTY_KEYS : LOCAL_HASH_PROPERTY_KEYS;
  const trimmed = observableValue.trim();

  return {
    query: `
WITH $candidate_keys AS candidateKeys, $observable AS observable, $observable_lc AS observableLc
MATCH (n)
WHERE any(
  key IN candidateKeys
  WHERE n[key] IS NOT NULL
    AND (toString(n[key]) = observable OR toLower(toString(n[key])) = observableLc)
)
WITH n
LIMIT 1
OPTIONAL MATCH (n)-[r]-(m)
RETURN n, r, m
`,
    params: {
      candidate_keys: candidateKeys,
      observable: trimmed,
      observable_lc: trimmed.toLowerCase(),
    },
  };
}

function parseLocalGraphPayload(payload: unknown): LocalGraphPayload {
  const graph = asObject(payload);
  if (!graph) {
    return { nodes: [], relationships: [] };
  }

  const nodes: LocalGraphNode[] = [];
  const relationships: LocalGraphRelationship[] = [];

  asArray(graph.nodes).forEach((entry) => {
    const node = asObject(entry);
    const id = asString(node?.id);
    if (!id) {
      return;
    }

    const labels = asArray(node?.labels).filter((label): label is string => typeof label === "string");
    const properties = asObject(node?.properties) ?? {};

    nodes.push({
      id,
      labels,
      properties,
    });
  });

  asArray(graph.relationships).forEach((entry) => {
    const relationship = asObject(entry);
    const source = asString(relationship?.source);
    const target = asString(relationship?.target);
    if (!source || !target) {
      return;
    }

    const relationshipType = asString(relationship?.relationship_type) ?? "RELATED_TO";
    const relationshipId = asString(relationship?.id) ?? `${source}->${target}:${relationshipType}`;

    relationships.push({
      id: relationshipId,
      source,
      target,
      relationship_type: relationshipType,
      properties: asObject(relationship?.properties) ?? {},
    });
  });

  return { nodes, relationships };
}

function formatNodePropertyValue(value: unknown): string {
  if (typeof value === "string") {
    return value;
  }
  return JSON.stringify(value, null, 2);
}

function stringifyForDisplay(value: unknown): string {
  if (value === undefined) {
    return "undefined";
  }
  if (typeof value === "string") {
    return value;
  }
  const json = JSON.stringify(value, null, 2);
  if (json) {
    return json;
  }
  return String(value);
}

function prettifyReportFieldLabel(value: string): string {
  return value
    .replace(/([a-z0-9])([A-Z])/g, "$1 $2")
    .replace(/[_-]+/g, " ")
    .replace(/\s+/g, " ")
    .trim()
    .replace(/\b\w/g, (char) => char.toUpperCase());
}

function toCompactReportPrimitive(value: string | number | boolean | null): string {
  if (value === null) {
    return "null";
  }
  if (typeof value === "string") {
    const compact = value.replace(/\s+/g, " ").trim();
    return truncateText(compact || "(empty)", 56);
  }
  return String(value);
}

function renderAnalyzerReportValue(value: unknown, depth = 0): ReactNode {
  if (depth > 5) {
    return <pre className={styles.analyzerJsonPre}>{stringifyForDisplay(value)}</pre>;
  }

  if (value === undefined || value === null) {
    return <p className={styles.sectionMuted}>No data returned.</p>;
  }

  if (typeof value === "string") {
    const trimmed = value.trim();
    if (!trimmed) {
      return <p className={styles.sectionMuted}>Empty string output.</p>;
    }
    return <p className={styles.analyzerPrettyText}>{value}</p>;
  }

  if (typeof value === "number" || typeof value === "boolean") {
    return <p className={styles.analyzerPrettyScalar}>{String(value)}</p>;
  }

  if (Array.isArray(value)) {
    if (value.length === 0) {
      return <p className={styles.sectionMuted}>No entries in this list.</p>;
    }

    const arePrimitives = value.every(
      (entry) =>
        entry === null ||
        typeof entry === "string" ||
        typeof entry === "number" ||
        typeof entry === "boolean"
    );

    if (arePrimitives) {
      return (
        <div className={styles.analyzerPrettyBadgeRow}>
          {value.map((entry, index) => (
            <span key={`primitive-entry-${index}`} className={styles.analyzerPrettyBadge}>
              {toCompactReportPrimitive(entry as string | number | boolean | null)}
            </span>
          ))}
        </div>
      );
    }

    return (
      <div className={styles.analyzerPrettyArray}>
        {value.map((entry, index) => (
          <article key={`complex-entry-${index}`} className={styles.analyzerPrettyArrayItem}>
            <p className={styles.analyzerPrettyArrayTitle}>Entry {index + 1}</p>
            {renderAnalyzerReportValue(entry, depth + 1)}
          </article>
        ))}
      </div>
    );
  }

  const objectValue = asObject(value);
  if (objectValue) {
    const entries = Object.entries(objectValue);
    if (entries.length === 0) {
      return <p className={styles.sectionMuted}>Object without visible fields.</p>;
    }

    return (
      <div className={styles.analyzerPrettyGrid}>
        {entries.map(([key, entryValue]) => (
          <article key={key} className={styles.analyzerPrettyField}>
            <p className={styles.analyzerPrettyFieldLabel}>{prettifyReportFieldLabel(key)}</p>
            <div className={styles.analyzerPrettyFieldValue}>
              {renderAnalyzerReportValue(entryValue, depth + 1)}
            </div>
          </article>
        ))}
      </div>
    );
  }

  return <p className={styles.analyzerPrettyText}>{stringifyForDisplay(value)}</p>;
}

function nodeMatchesObservable(
  node: LocalGraphNode,
  mode: AnalyzerMode,
  observableValue: string
): boolean {
  const expected = observableValue.trim().toLowerCase();
  if (!expected) {
    return false;
  }

  const candidateKeys = mode === "ip" ? LOCAL_IP_PROPERTY_KEYS : mode === "domain" ? LOCAL_DOMAIN_PROPERTY_KEYS : LOCAL_HASH_PROPERTY_KEYS;
  for (const key of candidateKeys) {
    const raw = node.properties[key];
    if (typeof raw !== "string") {
      continue;
    }
    if (raw.trim().toLowerCase() === expected) {
      return true;
    }
  }
  return false;
}

function buildLocalAdjacencyGraphData(
  localGraph: LocalGraphPayload | null,
  mode: AnalyzerMode,
  observableValue: string
): InvestigationGraphData {
  if (!localGraph || localGraph.nodes.length === 0) {
    return { nodes: [], links: [], truncated: false };
  }

  const nodes: InvestigationGraphNode[] = localGraph.nodes.map((node) => {
    const primaryLabel = node.labels[0] ?? "Node";
    const nodeValue = pickLocalNodeLabel(node.properties, node.id);
    const isRoot = nodeMatchesObservable(node, mode, observableValue);

    return {
      id: `local:${node.id}`,
      label: `${primaryLabel}: ${truncateText(nodeValue, 38)}`,
      group: `local-${primaryLabel}`,
      path: `local-db.node.${node.id}`,
      details: toLocalNodeDetails(node.properties, `${primaryLabel} (${node.id})`),
      val: isRoot ? 9 : 6,
      properties: node.properties,
    };
  });

  const links: InvestigationGraphLink[] = [];
  const knownLinks = new Set<string>();
  localGraph.relationships.forEach((relationship) => {
    const source = `local:${relationship.source}`;
    const target = `local:${relationship.target}`;
    const label = relationship.relationship_type || "RELATED_TO";
    const unique = `${source}->${target}::${label}::${relationship.id}`;
    if (knownLinks.has(unique)) {
      return;
    }
    knownLinks.add(unique);
    links.push({
      source,
      target,
      label,
      color: "rgba(166, 210, 255, 0.64)",
    });
  });

  const byId = new Map(nodes.map((node) => [node.id, node]));
  const roots = nodes.filter((node) => {
    const rawId = node.id.replace(/^local:/, "");
    const source = localGraph.nodes.find((candidate) => candidate.id === rawId);
    return source ? nodeMatchesObservable(source, mode, observableValue) : false;
  });
  const root = roots[0] ?? nodes[0];
  if (root) {
    root.x = 0;
    root.y = 0;
  }

  const levelOne = new Set<string>();
  links.forEach((link) => {
    if (link.source === root?.id && typeof link.target === "string") {
      levelOne.add(link.target);
    }
    if (link.target === root?.id && typeof link.source === "string") {
      levelOne.add(link.source);
    }
  });

  const neighbors = Array.from(levelOne).map((nodeId) => byId.get(nodeId)).filter((node): node is InvestigationGraphNode => Boolean(node));
  neighbors.forEach((node, index) => {
    const angle = (Math.PI * 2 * index) / Math.max(neighbors.length, 1);
    node.x = Math.cos(angle) * 190;
    node.y = Math.sin(angle) * 190;
  });

  const secondary = nodes.filter((node) => node !== root && !levelOne.has(node.id));
  secondary.forEach((node, index) => {
    const angle = (Math.PI * 2 * index) / Math.max(secondary.length, 1);
    node.x = Math.cos(angle) * 340;
    node.y = Math.sin(angle) * 340;
  });

  return {
    nodes,
    links,
    truncated: false,
  };
}

function isLikelyIPv6(value: string): boolean {
  if (!value.includes(":")) {
    return false;
  }

  const chunks = value.split(":");
  if (chunks.length < 3 || chunks.length > 8) {
    return false;
  }

  let emptyChunks = 0;
  for (const chunk of chunks) {
    if (chunk.length === 0) {
      emptyChunks += 1;
      continue;
    }
    if (!/^[A-Fa-f0-9]{1,4}$/.test(chunk)) {
      return false;
    }
  }

  return emptyChunks <= 2;
}

function isValidObservable(mode: AnalyzerMode, value: string): boolean {
  if (mode === "ip") {
    return IPV4_PATTERN.test(value) || isLikelyIPv6(value);
  }
  if (mode === "domain") {
    return /^[a-zA-Z0-9][a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$/.test(value);
  }
  return HASH_PATTERN.test(value);
}

function hashAlgorithmHint(hashValue: string): string {
  switch (hashValue.length) {
    case 32:
      return "MD5";
    case 40:
      return "SHA1";
    case 64:
      return "SHA256";
    case 128:
      return "SHA512";
    default:
      return "Unknown";
  }
}

function getErrorMessage(payload: unknown, fallback: string): string {
  if (!payload) {
    return fallback;
  }

  if (typeof payload === "string") {
    return payload;
  }

  if (typeof payload === "object") {
    const maybeObject = payload as Record<string, unknown>;
    if (typeof maybeObject.detail === "string") {
      return maybeObject.detail;
    }
    if (Array.isArray(maybeObject.detail)) {
      return JSON.stringify(maybeObject.detail);
    }
  }

  return fallback;
}

function getResultStatus(result: AnalyzeResponse | null): string {
  if (!result) {
    return "n/a";
  }

  const nestedStatus = result.result && typeof result.result.status === "string" ? result.result.status : null;
  return nestedStatus || result.status || "unknown";
}

function getJobId(result: AnalyzeResponse | null): number | null {
  if (!result) {
    return null;
  }

  if (typeof result.job_id === "number") {
    return result.job_id;
  }

  const nestedJobId = result.result?.job_id;
  if (typeof nestedJobId === "number") {
    return nestedJobId;
  }

  const nestedId = result.result?.id;
  if (typeof nestedId === "number") {
    return nestedId;
  }

  return null;
}

function asObject(value: unknown): Record<string, unknown> | null {
  if (value && typeof value === "object" && !Array.isArray(value)) {
    return value as Record<string, unknown>;
  }
  return null;
}

function asArray(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}

function asString(value: unknown): string | null {
  return typeof value === "string" ? value : null;
}

function asNumber(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function asStringArray(value: unknown): string[] {
  if (!Array.isArray(value)) {
    return [];
  }
  return value.filter((item): item is string => typeof item === "string");
}

function isValidHttpUrl(value: string | null): value is string {
  if (!value) {
    return false;
  }

  try {
    const parsed = new URL(value);
    return parsed.protocol === "https:" || parsed.protocol === "http:";
  } catch {
    return false;
  }
}

function toDisplayCountryLabel(countryCodeOrName: string): string {
  if (!countryCodeOrName) {
    return "Unknown";
  }
  if (countryCodeOrName.length === 2) {
    return countryCodeOrName.toUpperCase();
  }
  return countryCodeOrName;
}

function formatPercent(value: number): string {
  return `${value.toFixed(value >= 10 ? 0 : 1)}%`;
}

function getAnalyzerReportEntry(
  resultObject: Record<string, unknown> | null,
  analyzerName: string
): Record<string, unknown> | null {
  const reports = asArray(resultObject?.analyzer_reports);
  for (const entry of reports) {
    const reportEntry = asObject(entry);
    if (asString(reportEntry?.name) === analyzerName) {
      return reportEntry;
    }
  }
  return null;
}

function parseCategoryCounts(categoryMap: Record<string, unknown> | null): IntelCategoryCount[] {
  if (!categoryMap) {
    return [];
  }

  return Object.entries(categoryMap)
    .map(([name, count]) => ({
      name,
      count: typeof count === "number" && Number.isFinite(count) ? count : 0,
    }))
    .filter((entry) => entry.count > 0)
    .sort((left, right) => right.count - left.count || left.name.localeCompare(right.name));
}

function parseTargetCountries(targetMap: Record<string, unknown> | null): IntelTargetCountry[] {
  if (!targetMap) {
    return [];
  }

  const rows = Object.entries(targetMap)
    .map(([country, value]) => ({
      country: toDisplayCountryLabel(country),
      value: typeof value === "number" && Number.isFinite(value) ? value : 0,
    }))
    .filter((entry) => entry.value > 0)
    .sort((left, right) => right.value - left.value || left.country.localeCompare(right.country));

  const total = rows.reduce((acc, entry) => acc + entry.value, 0);
  if (total <= 0) {
    return [];
  }

  return rows.map((entry) => ({
    ...entry,
    percent: (entry.value / total) * 100,
  }));
}

function collectIntelLinks(
  dataModel: Record<string, unknown> | null,
  abuseLink: string | null,
  vtLink: string | null,
  crowdsecLink: string | null
): IntelReferenceLink[] {
  const seen = new Set<string>();
  const links: IntelReferenceLink[] = [];

  const addLink = (label: string, href: string | null, source: string) => {
    if (!isValidHttpUrl(href) || seen.has(href)) {
      return;
    }
    seen.add(href);
    links.push({ label, href, source });
  };

  addLink("AbuseIPDB Intelligence", abuseLink, "AbuseIPDB");
  addLink("VirusTotal Intelligence", vtLink, "VirusTotal");
  addLink("CrowdSec CTI", crowdsecLink, "CrowdSec");

  asStringArray(dataModel?.external_references).forEach((href, index) => {
    addLink(`External Reference ${index + 1}`, href, "Data Model");
  });

  return links;
}

function buildInvestigationGraphData(
  result: AnalyzeResponse | null,
  localGraph: LocalGraphPayload | null = null
): InvestigationGraphData {
  if (!result) {
    return { nodes: [], links: [], truncated: false };
  }

  const nodes: InvestigationGraphNode[] = [];
  const links: InvestigationGraphLink[] = [];
  const nodeRegistry = new Map<string, InvestigationGraphNode>();
  const linkRegistry = new Set<string>();
  let truncated = false;

  const addNode = (
    id: string,
    label: string,
    group: string,
    path: string,
    details: string,
    val = 1,
    properties?: Record<string, unknown>
  ): boolean => {
    const existing = nodeRegistry.get(id);
    if (existing) {
      if (existing.details.length < details.length) {
        existing.details = details;
      }
      if (existing.label.length < label.length) {
        existing.label = label;
      }
      if (properties && Object.keys(properties).length > 0) {
        existing.properties = { ...(existing.properties ?? {}), ...properties };
      }
      return true;
    }

    if (nodes.length >= MAX_GRAPH_NODES) {
      truncated = true;
      return false;
    }

    const node: InvestigationGraphNode = {
      id,
      label: truncateText(label, 84),
      group,
      path,
      details,
      val,
      properties,
    };
    nodeRegistry.set(id, node);
    nodes.push(node);
    return true;
  };

  const addLink = (source: string, target: string, label: string, color?: string) => {
    const key = `${source}->${target}::${label}`;
    if (linkRegistry.has(key)) {
      return;
    }
    linkRegistry.add(key);
    links.push({ source, target, label, color });
  };

  addNode("response-root", "IntelOwl Response", "root", "response", "Root response object", 8);

  const walk = (
    value: unknown,
    parentId: string,
    key: string,
    path: string,
    depth: number
  ) => {
    if (depth > 14 || nodes.length >= MAX_GRAPH_NODES) {
      truncated = true;
      return;
    }

    const nodeId = `tree:${path}`;
    if (value === null || typeof value !== "object") {
      const primitive = toNodeDetail(value);
      if (!addNode(nodeId, `${key}: ${truncateText(primitive, 52)}`, "value", path, primitive, 1)) {
        return;
      }
      addLink(parentId, nodeId, key, "rgba(129, 186, 255, 0.45)");
      return;
    }

    if (Array.isArray(value)) {
      if (!addNode(nodeId, `${key} [${value.length}]`, "array", path, `${value.length} entries`, 2)) {
        return;
      }
      addLink(parentId, nodeId, key, "rgba(160, 200, 255, 0.4)");
      value.forEach((entry, index) => {
        walk(entry, nodeId, `[${index}]`, `${path}[${index}]`, depth + 1);
      });
      return;
    }

    const obj = value as Record<string, unknown>;
    const keys = Object.keys(obj);
    if (!addNode(nodeId, `${key} {${keys.length}}`, "object", path, `${keys.length} keys`, 2)) {
      return;
    }
    addLink(parentId, nodeId, key, "rgba(122, 162, 255, 0.4)");

    Object.entries(obj).forEach(([childKey, childValue]) => {
      const childPath = `${path}.${childKey}`;
      walk(childValue, nodeId, childKey, childPath, depth + 1);
    });
  };

  walk(result, "response-root", "response", "response", 0);

  const bundleObject = asObject(result.stix_bundle);
  const stixObjects = asArray(bundleObject?.objects);
  if (stixObjects.length > 0) {
    addNode(
      "semantic:stix-objects",
      `STIX Objects (${stixObjects.length})`,
      "semantic",
      "response.stix_bundle.objects",
      `Semantic STIX graph with ${stixObjects.length} objects`,
      7
    );
    addLink("response-root", "semantic:stix-objects", "stix_bundle", "rgba(80, 215, 168, 0.7)");

    stixObjects.forEach((entry, index) => {
      const objectEntry = asObject(entry);
      const stixId = asString(objectEntry?.id) ?? `stix-anon-${index}`;
      const stixType = asString(objectEntry?.type) ?? "unknown";
      const nodeId = `stix:${stixId}`;
      addNode(
        nodeId,
        `${stixType}: ${truncateText(stixId, 30)}`,
        `stix-${stixType}`,
        `response.stix_bundle.objects[${index}]`,
        `${stixType} (${stixId})`,
        4
      );
      addLink("semantic:stix-objects", nodeId, stixType, "rgba(95, 233, 177, 0.74)");

      const sourceRef = asString(objectEntry?.source_ref);
      const targetRef = asString(objectEntry?.target_ref);
      const relationshipType = asString(objectEntry?.relationship_type);
      if (sourceRef && targetRef) {
        const sourceNode = `stix:${sourceRef}`;
        const targetNode = `stix:${targetRef}`;
        addNode(sourceNode, truncateText(sourceRef, 44), "stix-ref", "stix-ref", sourceRef, 3);
        addNode(targetNode, truncateText(targetRef, 44), "stix-ref", "stix-ref", targetRef, 3);
        addLink(sourceNode, targetNode, relationshipType ?? "relationship", "rgba(255, 163, 110, 0.72)");
      }

      ["object_refs", "where_sighted_refs", "sighting_of_ref", "created_by_ref", "target_ref", "source_ref"].forEach((field) => {
        const rawField = objectEntry?.[field];
        if (Array.isArray(rawField)) {
          rawField.forEach((rawRef) => {
            const ref = asString(rawRef);
            if (!ref) {
              return;
            }
            const refNode = `stix:${ref}`;
            addNode(refNode, truncateText(ref, 44), "stix-ref", "stix-ref", ref, 3);
            addLink(nodeId, refNode, field, "rgba(153, 195, 255, 0.56)");
          });
        } else {
          const ref = asString(rawField);
          if (!ref) {
            return;
          }
          const refNode = `stix:${ref}`;
          addNode(refNode, truncateText(ref, 44), "stix-ref", "stix-ref", ref, 3);
          addLink(nodeId, refNode, field, "rgba(153, 195, 255, 0.56)");
        }
      });
    });
  }

  const analyzerReports = asArray(asObject(result.result)?.analyzer_reports);
  if (analyzerReports.length > 0) {
    addNode(
      "semantic:analyzers",
      `Analyzer Reports (${analyzerReports.length})`,
      "semantic",
      "response.result.analyzer_reports",
      `${analyzerReports.length} analyzer report nodes`,
      6
    );
    addLink("response-root", "semantic:analyzers", "analyzer_reports", "rgba(73, 159, 255, 0.68)");

    analyzerReports.forEach((entry, index) => {
      const report = asObject(entry);
      const analyzerName = asString(report?.name) ?? `Analyzer ${index + 1}`;
      const analyzerStatus = asString(report?.status) ?? "UNKNOWN";
      const analyzerNodeId = `analyzer:${analyzerName}`;
      addNode(
        analyzerNodeId,
        `${analyzerName} (${analyzerStatus})`,
        `analyzer-${normalizeStatus(analyzerStatus)}`,
        `response.result.analyzer_reports[${index}]`,
        `${analyzerName} - ${analyzerStatus}`,
        4
      );
      addLink("semantic:analyzers", analyzerNodeId, "analyzer", "rgba(120, 175, 255, 0.67)");
    });
  }

  if (localGraph && (localGraph.nodes.length > 0 || localGraph.relationships.length > 0)) {
    addNode(
      "localdb:root",
      `Local Neo4j Matches (${localGraph.nodes.length})`,
      "local-root",
      "local-db",
      `${localGraph.nodes.length} matching nodes, ${localGraph.relationships.length} relationships`,
      7
    );
    addLink("response-root", "localdb:root", "local_db_match", "rgba(246, 191, 86, 0.82)");

    const knownNodeIds = new Set<string>();

    localGraph.nodes.forEach((node) => {
      const localNodeId = `local:${node.id}`;
      const primaryLabel = node.labels[0] ?? "Node";
      const readableValue = pickLocalNodeLabel(node.properties, node.id);
      const detail = toLocalNodeDetails(node.properties, `${primaryLabel} (${node.id})`);

      addNode(
        localNodeId,
        `${primaryLabel}: ${truncateText(readableValue, 38)}`,
        "local-node",
        `local-db.node.${node.id}`,
        detail,
        4,
        node.properties
      );
      addLink("localdb:root", localNodeId, "matched_node", "rgba(246, 191, 86, 0.58)");
      knownNodeIds.add(node.id);
    });

    localGraph.relationships.forEach((relationship) => {
      const sourceNodeId = `local:${relationship.source}`;
      const targetNodeId = `local:${relationship.target}`;

      if (!knownNodeIds.has(relationship.source)) {
        addNode(
          sourceNodeId,
          truncateText(relationship.source, 36),
          "local-node",
          `local-db.node.${relationship.source}`,
          `Referenced node ${relationship.source}`,
          3
        );
        knownNodeIds.add(relationship.source);
        addLink("localdb:root", sourceNodeId, "related_node", "rgba(246, 191, 86, 0.44)");
      }

      if (!knownNodeIds.has(relationship.target)) {
        addNode(
          targetNodeId,
          truncateText(relationship.target, 36),
          "local-node",
          `local-db.node.${relationship.target}`,
          `Referenced node ${relationship.target}`,
          3
        );
        knownNodeIds.add(relationship.target);
        addLink("localdb:root", targetNodeId, "related_node", "rgba(246, 191, 86, 0.44)");
      }

      addLink(
        sourceNodeId,
        targetNodeId,
        relationship.relationship_type,
        "rgba(255, 208, 120, 0.72)"
      );
    });
  }

  return { nodes, links, truncated };
}

function normalizeStatus(status: string): "success" | "failed" | "other" {
  const upper = status.toUpperCase();
  if (upper.includes("SUCCESS") || upper.includes("REPORTED")) {
    return "success";
  }
  if (upper.includes("FAIL") || upper.includes("ERROR") || upper.includes("TIMEOUT")) {
    return "failed";
  }
  return "other";
}

function formatDateTime(value: string | null): string {
  if (!value) {
    return "n/a";
  }
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) {
    return value;
  }
  return parsed.toLocaleString();
}

function formatSeconds(value: number | null): string {
  if (value === null) {
    return "n/a";
  }
  if (value < 1) {
    return `${Math.round(value * 1000)} ms`;
  }
  return `${value.toFixed(value >= 10 ? 1 : 2)} s`;
}

function prettifyObjectType(value: string): string {
  return value
    .replace(/-/g, " ")
    .replace(/\b\w/g, (char) => char.toUpperCase());
}

function summarizeAnalyzerReports(resultObject: Record<string, unknown> | null): AnalyzerReportSummary[] {
  const reports = asArray(resultObject?.analyzer_reports);

  return reports
    .map((entry, index) => {
      const report = asObject(entry);
      const name = asString(report?.name) ?? `Analyzer ${index + 1}`;
      const status = asString(report?.status) ?? "UNKNOWN";
      const processTime = asNumber(report?.process_time);
      const errors = asStringArray(report?.errors);

      return {
        name,
        status,
        processTime,
        errors,
      };
    })
    .sort((left, right) => {
      const leftRank = normalizeStatus(left.status) === "failed" ? 0 : normalizeStatus(left.status) === "other" ? 1 : 2;
      const rightRank = normalizeStatus(right.status) === "failed" ? 0 : normalizeStatus(right.status) === "other" ? 1 : 2;
      if (leftRank !== rightRank) {
        return leftRank - rightRank;
      }
      return left.name.localeCompare(right.name);
    });
}

function summarizeAnalyzerReportDetails(resultObject: Record<string, unknown> | null): AnalyzerReportDetail[] {
  const reports = asArray(resultObject?.analyzer_reports);

  const toErrorList = (value: unknown): string[] => {
    if (!Array.isArray(value)) {
      return [];
    }

    return value.map((entry) => {
      if (typeof entry === "string") {
        return entry;
      }
      return stringifyForDisplay(entry);
    });
  };

  return reports
    .map((entry, index) => {
      const report = asObject(entry) ?? {};
      const name = asString(report.name) ?? `Analyzer ${index + 1}`;
      const status = asString(report.status) ?? "UNKNOWN";

      return {
        name,
        status,
        processTime: asNumber(report.process_time),
        errors: toErrorList(report.errors),
        id: asNumber(report.id),
        type: asString(report.type),
        startTime: asString(report.start_time),
        endTime: asString(report.end_time),
        description: asString(report.description),
        parameters: asObject(report.parameters),
        report: report.report,
        dataModel: asObject(report.data_model),
        raw: report,
      };
    })
    .filter(entry => normalizeStatus(entry.status) !== "failed")
    .sort((left, right) => {
      const leftRank = normalizeStatus(left.status) === "failed" ? 0 : normalizeStatus(left.status) === "other" ? 1 : 2;
      const rightRank = normalizeStatus(right.status) === "failed" ? 0 : normalizeStatus(right.status) === "other" ? 1 : 2;
      if (leftRank !== rightRank) {
        return leftRank - rightRank;
      }
      return left.name.localeCompare(right.name);
    });
}

function parseAnalysisHistory(raw: string | null): AnalysisHistoryEntry[] {
  if (!raw) {
    return [];
  }

  try {
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) {
      return [];
    }

    return parsed
      .map((entry) => {
        const row = asObject(entry);
        if (!row) {
          return null;
        }

        const id = asString(row.id);
        const mode = asString(row.mode);
        const observable = asString(row.observable);
        if (!id || (mode !== "ip" && mode !== "hash" && mode !== "domain") || !observable) {
          return null;
        }

        return {
          id,
          mode,
          observable,
          tlp: asString(row.tlp) ?? "CLEAR",
          createdAt: asString(row.createdAt) ?? new Date().toISOString(),
          status: asString(row.status) ?? "unknown",
          jobId: asNumber(row.jobId),
          analyzersTotal: asNumber(row.analyzersTotal) ?? 0,
          analyzersSuccess: asNumber(row.analyzersSuccess) ?? 0,
          analyzersFailed: asNumber(row.analyzersFailed) ?? 0,
        } satisfies AnalysisHistoryEntry;
      })
      .filter((entry): entry is AnalysisHistoryEntry => Boolean(entry))
      .slice(0, MAX_ANALYSIS_HISTORY);
  } catch {
    return [];
  }
}

function buildAnalysisHistoryEntry(
  payload: AnalyzeResponse,
  mode: AnalyzerMode,
  observable: string,
  tlp: string
): AnalysisHistoryEntry {
  const resultObject = asObject(payload.result);
  const analyzerReports = summarizeAnalyzerReports(resultObject);
  const analyzersSuccess = analyzerReports.filter((entry) => normalizeStatus(entry.status) === "success").length;
  const analyzersFailed = analyzerReports.filter((entry) => normalizeStatus(entry.status) === "failed").length;

  return {
    id: `${Date.now()}-${Math.random().toString(36).slice(2, 9)}`,
    mode,
    observable,
    tlp,
    createdAt: new Date().toISOString(),
    status: getResultStatus(payload),
    jobId: getJobId(payload),
    analyzersTotal: analyzerReports.length,
    analyzersSuccess,
    analyzersFailed,
  };
}

function getIndicatorObject(bundleObject: Record<string, unknown> | null): Record<string, unknown> | null {
  for (const entry of asArray(bundleObject?.objects)) {
    const objectEntry = asObject(entry);
    if (asString(objectEntry?.type) === "indicator") {
      return objectEntry;
    }
  }
  return null;
}

function computeRiskProfile(
  vtMalicious: number | null,
  confidence: number | null,
  abuseConfidenceScore: number | null,
  totalReports: number | null,
  behaviorLabels: string[],
  anyMaliciousSignal: boolean,
  mbMaliciousVendors?: number,
  mbYaraCount?: number,
): { riskScore: number; riskLevel: "LOW" | "MEDIUM" | "HIGH"; riskReasons: string[] } {
  let score = 0;
  const reasons: string[] = [];

  if (abuseConfidenceScore !== null) {
    if (abuseConfidenceScore >= 90) {
      score += 44;
      reasons.push(`Abuse confidence is critical (${abuseConfidenceScore}/100).`);
    } else if (abuseConfidenceScore >= 65) {
      score += 31;
      reasons.push(`Abuse confidence is elevated (${abuseConfidenceScore}/100).`);
    } else if (abuseConfidenceScore >= 35) {
      score += 18;
      reasons.push(`Abuse confidence is moderate (${abuseConfidenceScore}/100).`);
    }
  }

  if (totalReports !== null) {
    if (totalReports >= 15) {
      score += 20;
      reasons.push(`High reporting density detected (${totalReports} independent reports).`);
    } else if (totalReports >= 5) {
      score += 12;
      reasons.push(`Multiple abuse reports found (${totalReports}).`);
    }
  }

  if (behaviorLabels.length > 0) {
    score += Math.min(14, behaviorLabels.length * 6);
    reasons.push(`Observed active behavior pattern: ${behaviorLabels.slice(0, 2).join(", ")}.`);
  }

  if (vtMalicious !== null) {
    if (vtMalicious > 0) {
      score += Math.min(45, vtMalicious * 18);
      reasons.push(`VirusTotal detected malicious engines: ${vtMalicious}.`);
    } else {
      reasons.push("VirusTotal did not mark this observable as malicious.");
    }
  }

  if (confidence !== null) {
    if (confidence >= 70) {
      score += 30;
      reasons.push(`Indicator confidence is high (${confidence}/100).`);
    } else if (confidence >= 35) {
      score += 18;
      reasons.push(`Indicator confidence is medium (${confidence}/100).`);
    } else if (confidence > 0) {
      score += 8;
      reasons.push(`Indicator confidence is low (${confidence}/100).`);
    }
  }

  // Hash-specific: MalwareBazaar vendor verdicts
  if (mbMaliciousVendors !== undefined && mbMaliciousVendors > 0) {
    score += Math.min(45, mbMaliciousVendors * 15);
    reasons.push(`${mbMaliciousVendors} security vendor(s) flagged this file as malicious.`);
  }

  // Hash-specific: YARA rules
  if (mbYaraCount !== undefined && mbYaraCount > 0) {
    score += Math.min(20, mbYaraCount * 5);
    reasons.push(`${mbYaraCount} YARA rule(s) matched on this sample.`);
  }

  const riskScore = Math.min(100, Math.round(score));
  let riskLevel: "LOW" | "MEDIUM" | "HIGH" = "LOW";
  if (riskScore >= 70) {
    riskLevel = "HIGH";
  } else if (riskScore >= 35) {
    riskLevel = "MEDIUM";
  }

  if (reasons.length === 0) {
    reasons.push("No direct high-risk signals were detected in the current evidence.");
  }

  return { riskScore, riskLevel, riskReasons: reasons };
}

function riskTone(level: "LOW" | "MEDIUM" | "HIGH"): {
  panel: string;
  badge: string;
  meter: string;
} {
  if (level === "HIGH") {
    return {
      panel: styles.riskHigh,
      badge: styles.riskBadgeHigh,
      meter: styles.riskMeterHigh,
    };
  }
  if (level === "MEDIUM") {
    return {
      panel: styles.riskMedium,
      badge: styles.riskBadgeMedium,
      meter: styles.riskMeterMedium,
    };
  }
  return {
    panel: styles.riskLow,
    badge: styles.riskBadgeLow,
    meter: styles.riskMeterLow,
  };
}

function buildExecutiveSummaryText(
  summary: DashboardSummaryData,
  mode: AnalyzerMode,
  tlp: string
): string {

  const riskReasons = summary.riskReasons.slice(0, 4).map((reason) => `- ${reason}`).join("\n");
  const abuseCategories = summary.abuseCategories.length > 0
    ? summary.abuseCategories.slice(0, 6).map((entry) => `- ${entry.name}: ${entry.count}`).join("\n")
    : "- none";
  const targeting = summary.targetCountries.length > 0
    ? summary.targetCountries
      .slice(0, 6)
      .map((entry) => `- ${entry.country}: ${entry.value} (${formatPercent(entry.percent)})`)
      .join("\n")
    : "- none";
  const mitre = summary.mitreTechniques.length > 0
    ? summary.mitreTechniques.map((technique) => `- ${technique}`).join("\n")
    : "- none";

  return [
    "Skyfall CTI - IntelOwl Executive Summary",
    `Generated at: ${new Date().toISOString()}`,
    "",
    "Case Metadata",
    `- Observable: ${summary.observableValue}`,
    `- Mode: ${mode}`,
    `- TLP: ${tlp}`,
    `- Job ID: ${summary.jobId ?? "n/a"}`,
    `- Playbook: ${summary.playbook ?? "n/a"}`,
    `- Status: ${summary.status}`,
    `- Process Time: ${formatSeconds(summary.processTime)}`,
    `- Received: ${formatDateTime(summary.receivedAt)}`,
    `- Finished: ${formatDateTime(summary.finishedAt)}`,
    "",
    "Risk Snapshot",
    `- Risk Level: ${summary.riskLevel}`,
    `- Risk Score: ${summary.riskScore}/100`,
    `- VT Malicious Engines: ${summary.vtMalicious ?? "n/a"}/${summary.vtTotalEngines ?? "n/a"}`,
    `- Indicator Confidence: ${summary.confidence ?? "n/a"}`,
    riskReasons,
    "",
    "Execution Coverage",
    `- Analyzer Success: ${summary.analyzerSuccess}`,
    `- Data Sources Requested: ${summary.analyzersRequested}`,
    `- Abuse Confidence: ${summary.abuseConfidenceScore ?? "n/a"}`,
    `- Total Abuse Reports: ${summary.totalReports ?? "n/a"}`,
    `- Distinct Reporters: ${summary.distinctUsers ?? "n/a"}`,
    "",
    "Infrastructure Context",
    `- Country: ${summary.countryCode ?? "n/a"}`,
    `- ISP/Owner: ${summary.isp ?? summary.asOwner ?? "n/a"}`,
    `- ASN: ${summary.asn ?? "n/a"}`,
    `- Network: ${summary.network ?? "n/a"}`,
    `- Usage Type: ${summary.usageType ?? "n/a"}`,
    `- Geo: ${summary.geoCity ?? "n/a"}, ${summary.geoRegion ?? "n/a"}`,
    "",
    "Threat Evidence",
    "- Abuse Categories:",
    abuseCategories,
    "- Targeting Distribution:",
    targeting,
    "- MITRE Techniques:",
    mitre,
    "",
    "STIX Output",
    `- Bundle ID: ${summary.bundleId ?? "n/a"}`,
    `- Indicator ID: ${summary.indicatorId ?? "n/a"}`,
    `- STIX Objects: ${summary.stixObjectCount}`,

    "",
    "End of report",
  ].join("\n");
}

function parseStixSightings(bundleObject: Record<string, unknown> | null): StixSighting[] {
  return asArray(bundleObject?.objects)
    .map((entry) => {
      const obj = asObject(entry);
      if (asString(obj?.type) !== "sighting") return null;
      const source = asString(obj?.x_source) ?? "unknown";
      return {
        id: asString(obj?.id) ?? "",
        source,
        description: asString(obj?.description) ?? "",
        firstSeen: asString(obj?.first_seen),
        lastSeen: asString(obj?.last_seen),
        count: asNumber(obj?.count) ?? 0,
        reputation: asString(obj?.x_reputation),
        scores: obj?.x_score_aggressiveness != null ? {
          aggressiveness: asNumber(obj?.x_score_aggressiveness) ?? 0,
          threat: asNumber(obj?.x_score_threat) ?? 0,
          trust: asNumber(obj?.x_score_trust) ?? 0,
          anomaly: asNumber(obj?.x_score_anomaly) ?? 0,
          total: asNumber(obj?.x_score_total) ?? 0,
        } : null,
        behaviors: asStringArray(obj?.x_behaviors),
        vtMaliciousEngines: asStringArray(obj?.x_vt_flagged_engines).filter((_, i) => i < (asNumber(obj?.x_vt_malicious_count) ?? 0)),
        vtSuspiciousEngines: asStringArray(obj?.x_vt_flagged_engines).filter((_, i) => i >= (asNumber(obj?.x_vt_malicious_count) ?? 0)),
        vtMaliciousCount: asNumber(obj?.x_vt_malicious_count) ?? 0,
        vtSuspiciousCount: asNumber(obj?.x_vt_suspicious_count) ?? 0,
      } as StixSighting;
    })
    .filter((entry): entry is StixSighting => entry !== null);
}

function parseStixAttackPatterns(bundleObject: Record<string, unknown> | null): StixAttackPattern[] {
  const seen = new Set<string>();
  return asArray(bundleObject?.objects)
    .map((entry) => {
      const obj = asObject(entry);
      if (asString(obj?.type) !== "attack-pattern") return null;
      const name = asString(obj?.name) ?? "Unknown";
      const mitreId = asString(obj?.x_mitre_id);
      const key = `${name}::${mitreId ?? ""}`;
      if (seen.has(key)) return null;
      seen.add(key);
      return {
        id: asString(obj?.id) ?? "",
        name,
        mitreId,
        description: asString(obj?.description),
        source: asString(obj?.x_source) ?? "unknown",
      } as StixAttackPattern;
    })
    .filter((entry): entry is StixAttackPattern => entry !== null);
}

function parseStixNotes(bundleObject: Record<string, unknown> | null): StixNote[] {
  return asArray(bundleObject?.objects)
    .map((entry) => {
      const obj = asObject(entry);
      if (asString(obj?.type) !== "note") return null;
      return {
        id: asString(obj?.id) ?? "",
        abstract: asString(obj?.abstract) ?? "",
        content: asString(obj?.content) ?? "",
        source: asString(obj?.x_source) ?? "unknown",
      } as StixNote;
    })
    .filter((entry): entry is StixNote => entry !== null);
}

function parseStixInfrastructure(bundleObject: Record<string, unknown> | null): StixInfrastructure[] {
  return asArray(bundleObject?.objects)
    .map((entry) => {
      const obj = asObject(entry);
      if (asString(obj?.type) !== "infrastructure") return null;
      return {
        id: asString(obj?.id) ?? "",
        name: asString(obj?.name) ?? "Unknown",
        description: asString(obj?.description),
        asn: asNumber(obj?.x_asn),
        network: asString(obj?.x_network),
        source: asString(obj?.x_source) ?? "unknown",
      } as StixInfrastructure;
    })
    .filter((entry): entry is StixInfrastructure => entry !== null);
}

function parseOtxIndicators(bundleObject: Record<string, unknown> | null): OtxPulseIndicator[] {
  return asArray(bundleObject?.objects)
    .map((entry) => {
      const obj = asObject(entry);
      if (asString(obj?.type) !== "indicator") return null;
      const otxPulse = asString(obj?.x_otx_pulse);
      if (!otxPulse) return null;
      return {
        id: asString(obj?.id) ?? "",
        value: asString(obj?.value) ?? "",
        iocType: asString(obj?.x_ioc_type) ?? "unknown",
        pulseName: otxPulse,
        pulseId: asString(obj?.x_otx_pulse_id) ?? "",
        tags: asStringArray(obj?.x_otx_tags),
        isActive: obj?.x_otx_is_active === 1,
        whoisLink: asString(obj?.x_otx_whois),
        country: asString(obj?.country),
        countryCode: asString(obj?.country_code),
        city: asString(obj?.city),
        asn: asString(obj?.asn),
        pulseCount: asNumber(obj?.pulse_count) ?? 0,
      } as OtxPulseIndicator;
    })
    .filter((entry): entry is OtxPulseIndicator => entry !== null);
}

function parseOtxPulseReports(bundleObject: Record<string, unknown> | null): OtxPulseReport[] {
  return asArray(bundleObject?.objects)
    .map((entry) => {
      const obj = asObject(entry);
      if (asString(obj?.type) !== "report") return null;
      const otxPulse = asString(obj?.x_otx_pulse);
      if (!otxPulse) return null;
      return {
        id: asString(obj?.id) ?? "",
        name: asString(obj?.name) ?? otxPulse,
        description: asString(obj?.description),
        pulseId: asString(obj?.x_otx_pulse_id) ?? "",
        indicatorCount: asArray(obj?.object_refs).length,
      } as OtxPulseReport;
    })
    .filter((entry): entry is OtxPulseReport => entry !== null);
}

function buildDashboardSummary(
  result: AnalyzeResponse | null,
  fallbackObservable: string
): DashboardSummaryData | null {
  if (!result) {
    return null;
  }

  const resultObject = asObject(result.result);
  const bundleObject = asObject(result.stix_bundle);
  const dataModel = asObject(resultObject?.data_model);
  const indicator = getIndicatorObject(bundleObject);

  const analyzerReportsRaw = summarizeAnalyzerReports(resultObject);
  const analyzerReports = analyzerReportsRaw.filter((entry) => normalizeStatus(entry.status) !== "failed");


  const analyzerSuccess = analyzerReportsRaw.filter((entry) => normalizeStatus(entry.status) === "success").length;
  const analyzerFailed = analyzerReportsRaw.filter((entry) => normalizeStatus(entry.status) === "failed").length;

  const stixObjectCount = asArray(bundleObject?.objects).length;
  const receivedAt = asString(resultObject?.received_request_time);
  const finishedAt = asString(resultObject?.finished_analysis_time);
  const processTime = asNumber(resultObject?.process_time);

  const fallbackTrimmed = fallbackObservable.trim();
  const observableValue =
    asString(resultObject?.observable_name) ??
    asString(resultObject?.file_name) ??
    (fallbackTrimmed.length > 0 ? fallbackTrimmed : "n/a");

  const playbook =
    asString(resultObject?.playbook_to_execute) ?? asString(resultObject?.playbook_requested) ?? null;

  const analyzersRequested =
    asStringArray(resultObject?.analyzers_requested).length ||
    asStringArray(resultObject?.analyzers_to_execute).length ||
    analyzerReports.length;

  const confidence = asNumber(indicator?.confidence);
  const vtMalicious = asNumber(indicator?.x_vt_malicious);
  const vtTotalEngines = asNumber(indicator?.x_vt_total_engines);
  const bundleId = asString(bundleObject?.id);
  const indicatorId = asString(indicator?.id);

  const abuseEntry = getAnalyzerReportEntry(resultObject, "AbuseIPDB");
  const abuseReport = asObject(abuseEntry?.report);
  const abuseData = asObject(abuseReport?.data);

  const crowdsecEntry = getAnalyzerReportEntry(resultObject, "Crowdsec");
  const crowdsecReport = asObject(crowdsecEntry?.report);

  const vtEntry = getAnalyzerReportEntry(resultObject, "VirusTotal_v3_Get_Observable");
  const vtReport = asObject(vtEntry?.report);
  const vtData = asObject(vtReport?.data);
  const vtAttributes = asObject(vtData?.attributes);
  
  const findScreenshots = (obj: any): string[] => {
    const found: string[] = [];
    if (!obj || typeof obj !== 'object') return found;
    for (const key in obj) {
      const val = obj[key];
      if (typeof val === 'string' && val.startsWith('http')) {
        const k = key.toLowerCase();
        if (k.includes('screenshot') || k.includes('image_url') || k.includes('thumbnail')) {
          found.push(val);
        }
      } else if (typeof val === 'object' && val !== null) {
        found.push(...findScreenshots(val));
      }
    }
    return found;
  };


  const ipapiEntry = getAnalyzerReportEntry(resultObject, "IPApi");
  const ipapiReport = asObject(ipapiEntry?.report);
  const ipInfo = asObject(asArray(ipapiReport?.ip_info)[0]);
  const urlscanScreenshots: string[] = [];
  asArray(resultObject?.analyzer_reports).forEach(entry => {
    const reportObj = asObject(entry);
    const name = asString(reportObj?.name);
    if (name?.toLowerCase().includes("urlscan")) {
      const reportData = asObject(reportObj?.report);
      urlscanScreenshots.push(...findScreenshots(reportData));
    }
  });

  if (indicator) {
    urlscanScreenshots.push(...findScreenshots(indicator));
  }

  const uniqueScreenshots = Array.from(new Set(urlscanScreenshots)).filter(Boolean);
  const urlscanScreenshot = uniqueScreenshots[0] || null;
  const urlscanReportUrl = asString(asObject(asObject(getAnalyzerReportEntry(resultObject, "Urlscan_Scan")?.report)?.task)?.reportURL) || null;




  const crowdsecLocation = asArray(bundleObject?.objects).find(obj => asObject(obj)?.type === "location" && asObject(obj)?.x_source === "Crowdsec");
  const crowdsecCountry = asString(asObject(crowdsecLocation)?.country);
  // CrowdSec STIX Location objects include latitude/longitude per STIX 2.1 spec
  const crowdsecLat = asNumber(asObject(crowdsecLocation)?.latitude);
  const crowdsecLng = asNumber(asObject(crowdsecLocation)?.longitude);

  // Collect country code from all available sources (priority order)
  const countryCodeRaw =
    crowdsecCountry ||
    asString(dataModel?.country_code) ||
    asString(abuseData?.countryCode) ||
    asString(vtAttributes?.country) ||
    asString(indicator?.x_vt_country);
  const countryCode = countryCodeRaw ? countryCodeRaw.toUpperCase() : null;

  const isp = asString(indicator?.x_crowdsec_as_name) ?? asString(dataModel?.isp) ?? asString(indicator?.x_vt_as_owner) ?? asString(abuseData?.isp);
  const asn = asNumber(dataModel?.asn) ?? asNumber(indicator?.x_vt_asn) ?? asNumber(abuseData?.asnId);
  const asOwner = asString(vtAttributes?.as_owner) ?? asString(indicator?.x_vt_as_owner);
  const network = asString(vtAttributes?.network) ?? asString(indicator?.x_vt_network);

  const abuseConfidenceScore =
    asNumber(abuseData?.abuseConfidenceScore) ?? asNumber(indicator?.x_abuseipdb_abuse_confidence_score);
  const totalReports = asNumber(abuseData?.totalReports) ?? asNumber(indicator?.x_abuseipdb_total_reports);
  const distinctUsers = asNumber(abuseData?.numDistinctUsers) ?? asNumber(indicator?.x_abuseipdb_distinct_users);
  const usageType = asString(abuseData?.usageType) ?? asString(indicator?.x_abuseipdb_usage_type);
  const domain = asString(abuseData?.domain) ?? asString(indicator?.x_abuseipdb_domain);

  const geoCity = asString(ipInfo?.city);
  const geoRegion = asString(ipInfo?.regionName) ?? asString(ipInfo?.region);
  const timezone = asString(ipInfo?.timezone);
  // Prefer precise IPApi coordinates, then fall back to CrowdSec STIX location
  const latitude = asNumber(ipInfo?.lat) ?? crowdsecLat;
  const longitude = asNumber(ipInfo?.lon) ?? crowdsecLng;

  const behaviorLabels = asArray(crowdsecReport?.behaviors)
    .map((entry) => {
      const behavior = asObject(entry);
      return asString(behavior?.label) ?? asString(behavior?.name);
    })
    .filter((entry): entry is string => Boolean(entry));

  const mitreTechniques = asArray(crowdsecReport?.mitre_techniques)
    .map((entry) => {
      const technique = asObject(entry);
      return asString(technique?.name);
    })
    .filter((entry): entry is string => Boolean(entry));

  const abuseCategories = parseCategoryCounts(asObject(abuseReport?.categories_found));
  const targetCountries = parseTargetCountries(asObject(crowdsecReport?.target_countries));

  const abuseLink = asString(abuseReport?.permalink) ?? asString(indicator?.x_abuseipdb_permalink);
  const vtLink = asString(vtReport?.link) ?? asString(indicator?.x_vt_permalink);
  const crowdsecLink = asString(crowdsecReport?.link) ?? asString(indicator?.x_crowdsec_link);
  const intelligenceLinks = collectIntelLinks(dataModel, abuseLink, vtLink, crowdsecLink);

  const resolvedDomainsRaw = asStringArray(dataModel?.resolutions).concat(asStringArray(indicator?.x_dns4eu_resolved_ips));
  const resolutions = Array.from(new Set(resolvedDomainsRaw)).slice(0, 8);
  const stixSightings = parseStixSightings(bundleObject);
  const stixAttackPatterns = parseStixAttackPatterns(bundleObject);
  const stixNotes = parseStixNotes(bundleObject);
  const stixInfrastructure = parseStixInfrastructure(bundleObject);
  const otxIndicators = parseOtxIndicators(bundleObject);
  const otxPulseReports = parseOtxPulseReports(bundleObject);

  const crowdsecBlocklists = asStringArray(indicator?.x_crowdsec_blocklists);
  const crowdsecBackgroundNoise = asString(indicator?.x_crowdsec_background_noise);
  const crowdsecDaysAge = asNumber(indicator?.x_crowdsec_days_age);
  const crowdsecScoreRaw = asObject(indicator?.x_crowdsec_score_overall);
  const crowdsecScoreValid = crowdsecScoreRaw ? Object.entries(crowdsecScoreRaw).filter(([, v]) => typeof v === "number" && v > 0).map(([k, v]) => [k, v as number]) : [];
  const crowdsecScoreOverall = crowdsecScoreValid.length > 0 ? Object.fromEntries(crowdsecScoreValid) : null;
  const vtMaliciousEngines = asStringArray(indicator?.x_vt_malicious_engines);
  const vtSuspiciousEngines = asStringArray(indicator?.x_vt_suspicious_engines);
  const abuseIsWhitelisted = indicator?.x_abuseipdb_is_whitelisted === true ? true : indicator?.x_abuseipdb_is_whitelisted === false ? false : null;
  const abuseIsTor = indicator?.x_abuseipdb_is_tor === true ? true : indicator?.x_abuseipdb_is_tor === false ? false : null;
  const domainStatus = asString(indicator?.x_domain_status) ?? null;

  const resolvedIpGeoPoints: ResolvedIpGeoPoint[] = asArray(result.resolved_ips)
    .map((entry) => {
      const item = asObject(entry);
      const lat = asNumber(item?.lat);
      const lng = asNumber(item?.lng);
      const ip = asString(item?.ip);
      if (!ip || lat === null || lng === null) return null;
      return {
        ip,
        lat,
        lng,
        country: asString(item?.country) ?? undefined,
        countryCode: asString(item?.country_code) ?? undefined,
        isp: asString(item?.isp) ?? undefined,
        asn: asNumber(item?.asn) ?? undefined,
      } as ResolvedIpGeoPoint;
    })
    .filter((entry): entry is ResolvedIpGeoPoint => entry !== null);

  // ── Hash-specific parsing ──────────────────────────────────────────────────
  const mbEntry = getAnalyzerReportEntry(resultObject, "MalwareBazaar_Get_Observable");
  const mbReport = asObject(mbEntry?.report);
  const mbDataArr = asArray(mbReport?.data);
  const mbData = asObject(mbDataArr[0]);

  const hashYaraRules: HashYaraRule[] = asArray(mbData?.yara_rules)
    .map((yr) => {
      const y = asObject(yr);
      if (!y) return null;
      const tags = asStringArray(y.tags).length > 0
        ? asStringArray(y.tags)
        : asStringArray(y.rule_tags);
      return {
        ruleName: asString(y.rule_name) ?? "Unknown Rule",
        author: asString(y.author),
        description: asString(y.description),
        tags,
      } as HashYaraRule;
    })
    .filter((r): r is HashYaraRule => r !== null);

  const vendorIntelRaw = asObject(mbData?.vendor_intel);
  const _maliciousKeywords = ["malicious", "malware", "trojan", "backdoor", "ransomware",
    "worm", "virus", "exploit", "dropper", "downloader", "spyware", "rootkit", "botnet"];
  const hashVendorIntel: HashVendorIntelEntry[] = vendorIntelRaw
    ? Object.entries(vendorIntelRaw).map(([vendor, data]) => {
        const e = asObject(data);
        return {
          vendor,
          verdict: asString(e?.detection) ?? asString(e?.verdict) ?? asString(e?.status) ?? asString(e?.classification),
          malwareName: asString(e?.malware_family) ?? asString(e?.malware_name) ?? asString(e?.threat_name),
          link: asString(e?.link) ?? asString(e?.report_link),
          score: asNumber(e?.score),
          tags: asStringArray(e?.tags),
        };
      })
    : [];

  const mbMaliciousVendors = hashVendorIntel.filter(v =>
    v.verdict && _maliciousKeywords.some(kw => v.verdict!.toLowerCase().includes(kw))
  ).length;

  const hashFileType = asString(mbData?.file_type);
  const hashFileArch = asString(mbData?.file_arch);
  const hashFileSize = asNumber(mbData?.file_size);
  const hashOriginCountry = asString(mbData?.origin_country);
  const hashDeliveryMethod = asString(mbData?.delivery_method);
  const hashMd5 = asString(mbData?.md5);
  const hashSha1 = asString(mbData?.sha1_hash) ?? asString(mbData?.sha1);
  const hashSha256 = asString(mbData?.sha256_hash) ?? asString(mbData?.sha256);

  const vtPeInfo = asObject(vtAttributes?.pe_info);
  const hashPeSections: HashPeSection[] = asArray(vtPeInfo?.sections).map((sec) => {
    const s = asObject(sec);
    return {
      name: asString(s?.name) ?? "?",
      entropy: asNumber(s?.entropy),
      virtualAddress: asNumber(s?.virtual_address),
      virtualSize: asNumber(s?.virtual_size),
      rawSize: asNumber(s?.raw_size),
    };
  });

  const hashPeImports: HashPeImport[] = asArray(vtPeInfo?.imports).map((imp) => {
    const i = asObject(imp);
    return {
      library: asString(i?.library_name) ?? "?",
      count: asNumber(i?.count) ?? asArray(i?.imported_functions).length,
    };
  });

  // Triage vendor intel (from MalwareBazaar vendor_intel.Triage)
  const triageEntry = asObject(vendorIntelRaw?.Triage);
  const hashTriageScore = asNumber(triageEntry?.score);
  const hashTriageTags = asStringArray(triageEntry?.tags);

  // Kaspersky verdict (from MalwareBazaar vendor_intel.Kaspersky)
  const kasperskyEntry = asObject(vendorIntelRaw?.Kaspersky);
  const hashKasperskyVerdict = asString(kasperskyEntry?.detection) ?? asString(kasperskyEntry?.verdict);

  const anyMaliciousSignal =
    (vtMalicious !== null && vtMalicious > 0) ||
    (abuseConfidenceScore !== null && abuseConfidenceScore >= 75) ||
    crowdsecBlocklists.length > 0 ||
    stixSightings.some(s => s.reputation === "malicious") ||
    mbMaliciousVendors > 0 ||
    (hashKasperskyVerdict !== null && hashKasperskyVerdict.toLowerCase().includes("malware")) ||
    hashYaraRules.length >= 2;

  const riskProfile = computeRiskProfile(
    vtMalicious, confidence, abuseConfidenceScore, totalReports,
    behaviorLabels, anyMaliciousSignal,
    mbMaliciousVendors, hashYaraRules.length,
  );

  return {
    jobId: getJobId(result),
    status: getResultStatus(result),
    observableValue,
    bundleId,
    indicatorId,
    processTime,
    receivedAt,
    finishedAt,
    analyzersRequested,
    analyzerReports,
    analyzerSuccess,
    analyzerFailed,
    stixObjectCount,

    playbook,
    warningsCount: asArray(resultObject?.warnings).length,
    errorsCount: asArray(resultObject?.errors).length,
    countryCode,
    isp,
    asn,
    resolutions,
    confidence,
    vtMalicious,
    vtTotalEngines,
    abuseConfidenceScore,
    totalReports,
    distinctUsers,
    usageType,
    domain,
    asOwner,
    network,
    geoCity,
    geoRegion,
    timezone,
    latitude,
    longitude,
    behaviorLabels,
    mitreTechniques,
    abuseCategories,
    targetCountries,
    intelligenceLinks,
    riskScore: riskProfile.riskScore,
    riskLevel: riskProfile.riskLevel,
    riskReasons: riskProfile.riskReasons,
    stixSightings,
    stixAttackPatterns,
    stixNotes,
    stixInfrastructure,
    otxIndicators,
    otxPulseReports,
    crowdsecBlocklists,
    crowdsecBackgroundNoise,
    crowdsecDaysAge,
    crowdsecScoreOverall,
    vtMaliciousEngines,
    vtSuspiciousEngines,
    abuseIsWhitelisted,
    abuseIsTor,
    domainStatus,
    resolvedIpGeoPoints,
    urlscanScreenshot,
    urlscanScreenshots: uniqueScreenshots,
    urlscanReportUrl,
    hashYaraRules,
    hashVendorIntel,
    hashFileType,
    hashFileArch,
    hashFileSize,
    hashOriginCountry,
    hashDeliveryMethod,
    hashPeSections,
    hashPeImports,
    hashMd5,
    hashSha1,
    hashSha256,
    hashTriageScore,
    hashTriageTags,
    hashKasperskyVerdict,
  };
}

function statusBadgeClasses(status: string): string {
  const normalized = normalizeStatus(status);
  if (normalized === "success") {
    return `${styles.statusBadge} ${styles.statusSuccess}`;
  }
  if (normalized === "failed") {
    return `${styles.statusBadge} ${styles.statusFailed}`;
  }
  return `${styles.statusBadge} ${styles.statusOther}`;
}

function HUDBrackets({ color = "#E85419", size = 10 }: { color?: string; size?: number }) {
  const corner = (top: boolean, right: boolean): React.CSSProperties => ({
    position: "absolute",
    width: size,
    height: size,
    pointerEvents: "none",
    zIndex: 3,
    ...(top ? { top: -1 } : { bottom: -1 }),
    ...(right ? { right: -1 } : { left: -1 }),
    borderTop: top ? `2px solid ${color}` : undefined,
    borderBottom: !top ? `2px solid ${color}` : undefined,
    borderLeft: !right ? `2px solid ${color}` : undefined,
    borderRight: right ? `2px solid ${color}` : undefined,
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

export default function ObservableAnalyzerPage({
  mode,
  title,
  subtitle,
  placeholder,
}: ObservableAnalyzerPageProps) {
  const { isDark, toggle } = useTheme();
  const searchParams = useSearchParams();
  const shellRef = useRef<HTMLDivElement | null>(null);
  const graphContainerRef = useRef<HTMLDivElement | null>(null);
  const forceGraphRef = useRef<Record<string, unknown> | null>(null);
  const [observable, setObservable] = useState(() => searchParams.get("observable") ?? "");
  const [tlp, setTlp] = useState("CLEAR");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<AnalyzeResponse | null>(null);
  const [activeTab, setActiveTab] = useState<ResultTab>("external");
  const [actionFeedback, setActionFeedback] = useState<string | null>(null);
  const [sessionHistory, setSessionHistory] = useState<AnalysisHistoryEntry[]>([]);
  const [selectedHistoryId, setSelectedHistoryId] = useState<string | null>(null);
  const [selectedAnalyzerDetail, setSelectedAnalyzerDetail] = useState<AnalyzerReportDetail | null>(null);
  const [selectedGraphNodeId, setSelectedGraphNodeId] = useState<string | null>(null);
  const [graphSize, setGraphSize] = useState({ width: 1080, height: 640 });
  const [lightboxUrl, setLightboxUrl] = useState<string | null>(null);
  const [showLocalGraphModal, setShowLocalGraphModal] = useState(false);
  const [localGraphLookup, setLocalGraphLookup] = useState<LocalGraphLookupState>({
    status: "idle",
    message: null,
    graph: null,
  });
  const [backendRiskScore, setBackendRiskScore] = useState<{
    riskScore: number;
    riskLevel: "LOW" | "MEDIUM" | "HIGH";
    riskReasons: string[];
  } | null>(null);
  const localGraphLookupRequestRef = useRef(0);

  const dashboardSummary = useMemo(() => {
    const base = buildDashboardSummary(result, observable);
    if (!base || !backendRiskScore) return base;
    return {
      ...base,
      riskScore: backendRiskScore.riskScore,
      riskLevel: backendRiskScore.riskLevel,
      riskReasons: backendRiskScore.riskReasons,
    };
  }, [observable, result, backendRiskScore]);
  const analyzerReportDetails = useMemo(
    () => summarizeAnalyzerReportDetails(asObject(result?.result)),
    [result]
  );
  const historyForCurrentMode = useMemo(
    () => sessionHistory.filter((entry) => entry.mode === mode).slice(0, MAX_ANALYSIS_HISTORY),
    [mode, sessionHistory]
  );
  const selectedHistoryEntry = useMemo(
    () => historyForCurrentMode.find((entry) => entry.id === selectedHistoryId) ?? null,
    [historyForCurrentMode, selectedHistoryId]
  );
  const hashHint = useMemo(() => {
    if (mode !== "hash") {
      return null;
    }
    const trimmed = observable.trim();
    return HASH_PATTERN.test(trimmed) ? hashAlgorithmHint(trimmed) : null;
  }, [mode, observable]);
  const graphData = useMemo(
    () => buildLocalAdjacencyGraphData(localGraphLookup.graph, mode, observable),
    [localGraphLookup.graph, mode, observable]
  );
  const selectedGraphNode = useMemo(
    () => graphData.nodes.find((node) => node.id === selectedGraphNodeId) ?? null,
    [graphData.nodes, selectedGraphNodeId]
  );
  const selectedGraphNodeProperties = useMemo(
    () => selectedGraphNode?.properties ?? {},
    [selectedGraphNode]
  );

  useEffect(() => {
    if (forceGraphRef.current) {
      const fg = forceGraphRef.current as any;
      if (fg.d3Force) {
        // Use extremely strong repulsion and distance
        fg.d3Force("charge").strength(-3000).distanceMax(1500);
        fg.d3Force("link").distance(350);
        fg.d3Force("center").strength(0.01);
        // Force a restart of the simulation to apply new forces
        fg.d3AlphaTarget(0.2).restart();
        setTimeout(() => {
          if (fg.d3AlphaTarget) fg.d3AlphaTarget(0);
        }, 1500);
      }
    }
  }, [graphData]);

  useEffect(() => {
    setSelectedGraphNodeId(null);
  }, [result]);

  useEffect(() => {
    const persisted = parseAnalysisHistory(window.sessionStorage.getItem(ANALYSIS_HISTORY_STORAGE_KEY));
    setSessionHistory(persisted);
    if (persisted.length > 0) {
      setSelectedHistoryId(persisted[0].id);
    }
  }, []);

  useEffect(() => {
    try {
      window.sessionStorage.setItem(ANALYSIS_HISTORY_STORAGE_KEY, JSON.stringify(sessionHistory));
    } catch {
      // Ignore session storage failures (quota/private mode).
    }
  }, [sessionHistory]);

  // Auto-trigger analysis when navigating with ?observable= in the URL (e.g. from search)
  const autoAnalysisFiredRef = useRef(false);
  useEffect(() => {
    if (autoAnalysisFiredRef.current) return;
    const observableFromUrl = searchParams.get("observable");
    if (!observableFromUrl) return;
    const trimmed = observableFromUrl.trim();
    if (!isValidObservable(mode, trimmed)) return;

    autoAnalysisFiredRef.current = true;

    const timer = window.setTimeout(async () => {
      setLoading(true);
      setError(null);
      localGraphLookupRequestRef.current += 1;
      setLocalGraphLookup({ status: "idle", message: null, graph: null });

      try {
        const response = await fetch("/api/intelowl/analyze", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ observable: trimmed, tlp, wait: true, mcp: true }),
        });

        const payload = (await response.json()) as unknown;
        if (!response.ok) {
          setResult(null);
          setError(getErrorMessage(payload, "IntelOwl analysis request failed."));
          return;
        }

        const parsedPayload = payload as AnalyzeResponse;
        setResult(parsedPayload);
        setBackendRiskScore(null);
        void fetchBackendRiskScore(parsedPayload);

        const historyEntry = buildAnalysisHistoryEntry(parsedPayload, mode, trimmed, tlp);
        setSessionHistory((current) => [historyEntry, ...current].slice(0, MAX_ANALYSIS_HISTORY));
        setSelectedHistoryId(historyEntry.id);

        setActiveTab("external");
        void runLocalGraphLookup(trimmed);
      } catch {
        setResult(null);
        setError("Network error calling IntelOwl API.");
      } finally {
        setLoading(false);
      }
    }, 200);

    return () => window.clearTimeout(timer);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!selectedAnalyzerDetail && !lightboxUrl) {
      return;
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        if (lightboxUrl) {
          setLightboxUrl(null);
        } else {
          setSelectedAnalyzerDetail(null);
        }
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [selectedAnalyzerDetail, lightboxUrl]);

  useEffect(() => {
    if (activeTab !== "local") {
      return;
    }

    const container = graphContainerRef.current;
    if (!container) {
      return;
    }

    const syncSize = () => {
      const rect = container.getBoundingClientRect();
      const nextWidth = Math.max(320, Math.floor(rect.width));
      const nextHeight = window.innerWidth < 900 ? 460 : 620;
      setGraphSize((previous) => {
        if (previous.width === nextWidth && previous.height === nextHeight) {
          return previous;
        }
        return { width: nextWidth, height: nextHeight };
      });
    };

    syncSize();

    let debounceTimer: ReturnType<typeof setTimeout> | null = null;
    const observer = new ResizeObserver(() => {
      if (debounceTimer) clearTimeout(debounceTimer);
      debounceTimer = setTimeout(syncSize, 150);
    });
    observer.observe(container);
    return () => {
      observer.disconnect();
      if (debounceTimer) clearTimeout(debounceTimer);
    };
  }, [activeTab]);

  useEffect(() => {
    if (activeTab !== "local" || graphData.nodes.length === 0) {
      return;
    }

    const timer = window.setTimeout(() => {
      const graphApi = forceGraphRef.current as {
        d3ReheatSimulation?: () => void;
        zoomToFit?: (ms?: number, padding?: number) => void;
      } | null;
      graphApi?.d3ReheatSimulation?.();
      graphApi?.zoomToFit?.(350, 70);
    }, 140);

    return () => window.clearTimeout(timer);
  }, [activeTab, graphData.links.length, graphData.nodes.length]);

  useGSAP(
    () => {
      const mm = gsap.matchMedia();

      mm.add(
        {
          reduceMotion: "(prefers-reduced-motion: reduce)",
          desktop: "(min-width: 1024px)",
        },
        (context) => {
          const { reduceMotion } = context.conditions as {
            reduceMotion: boolean;
            desktop: boolean;
          };

          if (reduceMotion) {
            return;
          }

          gsap.set("[data-anim='request']", { x: -18, autoAlpha: 0, y: 16 });
          gsap.set("[data-anim='result']", { x: 18, autoAlpha: 0, y: 16 });
          gsap.set("[data-anim='header']", { autoAlpha: 0, y: -12 });
          gsap.set("[data-anim='kpi']", { autoAlpha: 0, y: 14 });
          gsap.set("[data-anim='detail']", { autoAlpha: 0, y: 18 });
          gsap.set("[data-anim='report-block']", { autoAlpha: 0, y: 22, scale: 0.985, transformOrigin: "50% 50%" });

          const intro = gsap.timeline({ defaults: { duration: 0.62, ease: "power3.out" } });

          intro
            .to("[data-anim='header']", { autoAlpha: 1, y: 0 })
            .to("[data-anim='request']", { autoAlpha: 1, x: 0, y: 0 }, "<0.05")
            .to("[data-anim='result']", { autoAlpha: 1, x: 0, y: 0 }, "<")
            .to(
              "[data-anim='kpi']",
              {
                autoAlpha: 1,
                y: 0,
                stagger: { each: 0.06, from: "start" },
              },
              "-=0.14"
            )
            .to(
              "[data-anim='detail']",
              {
                autoAlpha: 1,
                y: 0,
                stagger: { each: 0.035, from: "start" },
              },
              "-=0.16"
            )
            .to(
              "[data-anim='report-block']",
              {
                autoAlpha: 1,
                y: 0,
                scale: 1,
                stagger: { each: 0.05, from: "start" },
              },
              "-=0.24"
            );
        }
      );

      return () => mm.revert();
    },
    { scope: shellRef, dependencies: [] }
  );

  const fetchBackendRiskScore = async (
    payload: AnalyzeResponse
  ) => {
    const resultObj = asObject(payload.result);
    const bundleObj = asObject(payload.stix_bundle);
    const indicator = getIndicatorObject(bundleObj);
    
    const vtEntry = getAnalyzerReportEntry(resultObj, "VirusTotal_v3_Get_Observable") || getAnalyzerReportEntry(resultObj, "VirusTotal_v3");
    const vtStats = asObject(asObject(asObject(vtEntry?.report)?.data)?.attributes)?.last_analysis_stats;
    const fallbackVtMalicious = asNumber(asObject(vtStats)?.malicious);
    const fallbackVtSuspicious = asNumber(asObject(vtStats)?.suspicious);

    const maliciousEnginesCount = asStringArray(indicator?.x_vt_malicious_engines).length || fallbackVtMalicious || 0;
    const suspiciousEnginesCount = asStringArray(indicator?.x_vt_suspicious_engines).length || fallbackVtSuspicious || 0;
    
    const abuseEntry = getAnalyzerReportEntry(resultObj, "AbuseIPDB");
    const abuseReport = asObject(abuseEntry?.report);
    const abuseData = asObject(abuseReport?.data);
    const crowdsecEntry = getAnalyzerReportEntry(resultObj, "Crowdsec");
    const crowdsecReport = asObject(crowdsecEntry?.report);

    const vtMalicious = asNumber(indicator?.x_vt_malicious) ?? fallbackVtMalicious ?? null;
    const confidence = asNumber(indicator?.confidence) ?? 0;
    const abuseConfidenceScore =
      asNumber(abuseData?.abuseConfidenceScore) ?? asNumber(indicator?.x_abuseipdb_abuse_confidence_score);
    const totalReports =
      asNumber(abuseData?.totalReports) ?? asNumber(indicator?.x_abuseipdb_total_reports);
    const behaviorLabels = asArray(crowdsecReport?.behaviors)
      .map((e) => asString(asObject(e)?.label) ?? asString(asObject(e)?.name))
      .filter((e): e is string => Boolean(e));
    const crowdsecBlocklists = asStringArray(indicator?.x_crowdsec_blocklists);
    const stixSightings = parseStixSightings(bundleObj);
    
    // Also look for explicit malicious tags in analyzer results
    const details = summarizeAnalyzerReportDetails(resultObj);
    const genericMaliciousCount = details.filter(d => 
      d.name.toLowerCase().includes("malicious") || 
      asString(asObject(d.report)?.status) === "malicious" ||
      asString(asObject(d.raw)?.status) === "malicious"
    ).length;

    const maliciousSightingsCount = stixSightings.filter(s => 
      s.reputation === "malicious" || 
      s.description.toLowerCase().includes("malicious") ||
      s.source.toLowerCase().includes("malicious") ||
      s.description.toLowerCase().includes("malware") ||
      s.description.toLowerCase().includes("blocklist")
    ).length;
    
    const totalGenericMalicious = genericMaliciousCount + maliciousSightingsCount;
    
    const anyMaliciousSignal =
      (vtMalicious !== null && vtMalicious > 0) ||
      (abuseConfidenceScore !== null && abuseConfidenceScore >= 75) ||
      crowdsecBlocklists.length > 0 ||
      totalGenericMalicious > 0;
      
    const effectiveMaliciousEnginesCount = maliciousEnginesCount || totalGenericMalicious;

    const requestBody = {
      vt_malicious: vtMalicious,
      confidence,
      abuse_confidence_score: abuseConfidenceScore,
      total_reports: totalReports,
      behavior_labels: behaviorLabels,
      any_malicious_signal: anyMaliciousSignal,
      malicious_engines_count: effectiveMaliciousEnginesCount,
      suspicious_engines_count: suspiciousEnginesCount,
    };
    
    console.log("[fetchBackendRiskScore] Sending payload to /api/risk-score:", requestBody);

    try {
      const resp = await fetch("/api/risk-score", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(requestBody),
      });
      console.log("[fetchBackendRiskScore] Response status:", resp.status);
      if (resp.ok) {
        const data = (await resp.json()) as {
          risk_score: number;
          risk_level: string;
          risk_reasons: string[];
        };
        console.log("[fetchBackendRiskScore] Success, received data:", data);
        setBackendRiskScore({
          riskScore: data.risk_score,
          riskLevel: (data.risk_level as "LOW" | "MEDIUM" | "HIGH") || "LOW",
          riskReasons: data.risk_reasons,
        });
      } else {
        const errText = await resp.text();
        console.error("[fetchBackendRiskScore] API returned error:", resp.status, errText);
      }
    } catch (err) {
      console.error("[fetchBackendRiskScore] Fetch failed:", err);
      // Falls back to frontend-computed risk score
    }
  };

  const onSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();

    const trimmed = observable.trim();
    if (!trimmed) {
      setError("Provide an observable before launching analysis.");
      return;
    }

    if (!isValidObservable(mode, trimmed)) {
      setError(
        mode === "ip"
          ? "Invalid IP format. Use a valid IPv4 or IPv6 address."
          : mode === "domain"
            ? "Invalid domain format. Use a valid FQDN like example.com."
            : "Invalid hash format. Supported lengths: 32, 40, 64, 128 hex chars."
      );
      return;
    }

    setLoading(true);
    setError(null);
    localGraphLookupRequestRef.current += 1;
    setLocalGraphLookup({ status: "idle", message: null, graph: null });

    try {
      const response = await fetch("/api/intelowl/analyze", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          observable: trimmed,
          tlp,
          wait: true,
          mcp: true,
        }),
      });

      const payload = (await response.json()) as unknown;
      if (!response.ok) {
        setResult(null);
        setError(getErrorMessage(payload, "IntelOwl analysis request failed."));
        return;
      }

      const parsedPayload = payload as AnalyzeResponse;
      setResult(parsedPayload);
      setBackendRiskScore(null);
      
      const details = summarizeAnalyzerReportDetails(asObject(parsedPayload.result));
      void fetchBackendRiskScore(parsedPayload);

      const historyEntry = buildAnalysisHistoryEntry(parsedPayload, mode, trimmed, tlp);
      setSessionHistory((current) => [historyEntry, ...current].slice(0, MAX_ANALYSIS_HISTORY));
      setSelectedHistoryId(historyEntry.id);

      setActiveTab("external");
      void runLocalGraphLookup(trimmed);
    } catch {
      setResult(null);
      setError("Network error calling IntelOwl API.");
    } finally {
      setLoading(false);
    }
  };

  const runLocalGraphLookup = useCallback(async (observableValue: string) => {
    const requestId = ++localGraphLookupRequestRef.current;
    const localQuery = buildLocalGraphLookupQuery(mode, observableValue);

    setLocalGraphLookup({
      status: "loading",
      message: "Querying local Neo4j graph for this observable...",
      graph: null,
    });

    try {
      const localResponse = await fetch("/api/graph/run-query", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          query: localQuery.query,
          params: localQuery.params,
          limit: LOCAL_GRAPH_QUERY_LIMIT,
        }),
      });

      const localPayload = (await localResponse.json()) as unknown;
      if (requestId !== localGraphLookupRequestRef.current) {
        return;
      }

      if (!localResponse.ok) {
        setLocalGraphLookup({
          status: "error",
          message: getErrorMessage(localPayload, "Local graph lookup failed."),
          graph: null,
        });
        return;
      }

      const parsedPayload = asObject(localPayload);
      const parsedGraph = parseLocalGraphPayload(parsedPayload?.graph);

      setLocalGraphLookup({
        status: "success",
        message:
          parsedGraph.nodes.length > 0
            ? `Local DB returned ${parsedGraph.nodes.length} nodes and ${parsedGraph.relationships.length} relationships.`
            : "No local DB matches found for this observable.",
        graph: parsedGraph,
      });
    } catch {
      if (requestId !== localGraphLookupRequestRef.current) {
        return;
      }

      setLocalGraphLookup({
        status: "error",
        message: "Local graph query failed. Check API/Neo4j connectivity.",
        graph: null,
      });
    }
  }, [mode]);

  const showActionFeedback = (message: string) => {
    setActionFeedback(message);
    window.setTimeout(() => {
      setActionFeedback((current) => (current === message ? null : current));
    }, 2600);
  };

  const loadHistoryEntry = (entry: AnalysisHistoryEntry) => {
    setObservable(entry.observable);
    setTlp(entry.tlp);
    setSelectedHistoryId(entry.id);
    showActionFeedback(`Loaded session run for ${entry.observable}.`);
  };

  const copyToClipboard = async (value: string | null, label: string) => {
    if (!value || value === "n/a") {
      showActionFeedback(`${label} unavailable.`);
      return;
    }

    try {
      await navigator.clipboard.writeText(value);
      showActionFeedback(`${label} copied.`);
    } catch {
      showActionFeedback(`Unable to copy ${label.toLowerCase()}.`);
    }
  };

  const openLightbox = (url: string) => setLightboxUrl(url);
  const closeLightbox = () => setLightboxUrl(null);

  const exportPdfReport = () => {
    if (!dashboardSummary) {
      showActionFeedback("No analysis data available yet.");
      return;
    }
    const now = new Date().toLocaleString();
    const obs = dashboardSummary.observableValue;
    const lvl = dashboardSummary.riskLevel.toLowerCase();
    const lvlColor = lvl === "high" ? "#c0392b" : lvl === "medium" ? "#d68910" : "#27ae60";

    const totalAnalyzers = analyzerReportDetails.length;
    const successCount   = analyzerReportDetails.filter((r) => normalizeStatus(r.status) === "success").length;
    const failedCount    = analyzerReportDetails.filter((r) => normalizeStatus(r.status) === "failed").length;
    const partialCount   = totalAnalyzers - successCount - failedCount;

    const analyzerRows = analyzerReportDetails.map((r, i) => {
      const ns = normalizeStatus(r.status);
      const verdict = ns === "success" ? "COMPLETED" : ns === "failed" ? "FAILED" : "PARTIAL";
      const vc = ns === "success" ? "#27ae60" : ns === "failed" ? "#e67e22" : "#d68910";
      const dur = r.processTime !== null ? (r.processTime < 1 ? `${Math.round(r.processTime * 1000)} ms` : `${r.processTime.toFixed(2)} s`) : "—";
      const rowBg = i % 2 === 0 ? "#ffffff" : "#f7f9fc";
      return `<tr style="background:${rowBg}">
        <td style="width:22px;text-align:center;color:#b0bec5;font-size:8pt;font-weight:600">${i + 1}</td>
        <td style="font-size:9pt;font-weight:600;color:#1c2333">${r.name}</td>
        <td><span style="display:inline-block;padding:2px 9px;background:${vc}1a;color:${vc};border:1px solid ${vc}55;border-radius:2px;font-size:7.5pt;font-weight:700;letter-spacing:0.6px">${verdict}</span></td>
        <td style="text-align:right;color:#7a8a9a;font-size:8.5pt;font-family:'Courier New',monospace">${dur}</td>
      </tr>`;
    }).join("");

    const targetLabel = `[${mode.toUpperCase()}: ${obs}]`;

    // Dynamic section counter — 1=Risk, 2=Analyzers, 3=Links (fixed); geo/screenshots/stix/notes/local start at 3
    let _sec = 3;
    const nextSec = () => String(++_sec);

    const hasGeoCoords = dashboardSummary.latitude !== null && dashboardSummary.longitude !== null;
    const hasGeoInfo = hasGeoCoords || !!dashboardSummary.countryCode || !!dashboardSummary.geoCity;
    const geoSecNum = mode !== "hash" ? nextSec() : null; // "3" if not hash
    const geoSection = mode !== "hash"
      ? `<section class="pdf-section">
          <div class="sec-hd"><span class="sec-num">${geoSecNum}</span><span class="sec-title">Geolocation</span></div>
          ${hasGeoInfo
            ? `<div class="kv-grid">
                ${hasGeoCoords ? `<div class="kv-item"><span class="kv-label">Coordinates</span><span class="kv-val">${dashboardSummary.latitude!.toFixed(4)}, ${dashboardSummary.longitude!.toFixed(4)}</span></div>` : ""}
                ${dashboardSummary.countryCode ? `<div class="kv-item"><span class="kv-label">Country</span><span class="kv-val">${dashboardSummary.countryCode}</span></div>` : ""}
                ${dashboardSummary.geoCity ? `<div class="kv-item"><span class="kv-label">City</span><span class="kv-val">${dashboardSummary.geoCity}</span></div>` : ""}
                ${dashboardSummary.geoRegion ? `<div class="kv-item"><span class="kv-label">Region</span><span class="kv-val">${dashboardSummary.geoRegion}</span></div>` : ""}
                ${dashboardSummary.timezone ? `<div class="kv-item"><span class="kv-label">Timezone</span><span class="kv-val">${dashboardSummary.timezone}</span></div>` : ""}
                ${dashboardSummary.isp ? `<div class="kv-item"><span class="kv-label">ISP / Org</span><span class="kv-val">${dashboardSummary.isp}</span></div>` : ""}
                ${dashboardSummary.asn ? `<div class="kv-item"><span class="kv-label">ASN</span><span class="kv-val">AS${dashboardSummary.asn}</span></div>` : ""}
              </div>
              ${hasGeoCoords
                ? `<div style="position:relative;margin-top:0.8em">
                    <img
                      src="https://staticmap.openstreetmap.de/staticmap.php?center=${dashboardSummary.latitude},${dashboardSummary.longitude}&zoom=7&size=800x300&markers=${dashboardSummary.latitude},${dashboardSummary.longitude},red-pushpin"
                      style="width:100%;border:1.5px solid #d4dce8;border-radius:3px;display:block"
                      onerror="this.outerHTML='<p style=\\'color:#7a8a9a;font-size:9pt;margin-top:0.4em\\'>Map unavailable — coordinates: ${dashboardSummary.latitude!.toFixed(4)}, ${dashboardSummary.longitude!.toFixed(4)}</p>'"
                    />
                    <div style="position:absolute;bottom:5px;right:7px;background:rgba(255,255,255,0.88);font-size:7pt;padding:2px 6px;color:#555;border-radius:2px">© OpenStreetMap contributors</div>
                  </div>`
                : ""}`
            : `<p class="muted">Location data not available for this observable.</p>`}
        </section>`
      : "";

    const hasScreenshots = mode === "domain" && dashboardSummary.urlscanScreenshots.length > 0;
    const screenshotsSecNum = hasScreenshots ? nextSec() : null;
    const screenshotsHtml = hasScreenshots
      ? `<section class="pdf-section">
          <div class="sec-hd"><span class="sec-num">${screenshotsSecNum}</span><span class="sec-title">Visual Evidence</span></div>
          <div style="display:flex;flex-wrap:wrap;gap:0.8em">${dashboardSummary.urlscanScreenshots.map((u, i) =>
            `<figure style="flex:0 0 48%;margin:0"><img src="${u}" style="width:100%;border:1px solid #d4dce8" onerror="this.style.display='none'" /><figcaption style="font-size:8pt;color:#7a8a9a;text-align:center;margin-top:0.2em">Screenshot ${i + 1}</figcaption></figure>`
          ).join("")}</div></section>`
      : "";

    const secStix          = nextSec();
    const secNotes         = nextSec();
    const secLocalFindings = nextSec();

    // Local Neo4j findings section
    const localGraph = localGraphLookup.graph;
    const localNodes = localGraph?.nodes ?? [];
    const localRels  = localGraph?.relationships ?? [];

    // Build a static SVG graph from the pre-positioned graphData nodes
    const localGraphSvg = (() => {
      const gNodes = graphData.nodes.filter((n) => n.x !== undefined && n.y !== undefined);
      if (gNodes.length === 0) return "";
      const SVG_W = 680, SVG_H = 360, PAD = 48;
      const xs = gNodes.map((n) => n.x!);
      const ys = gNodes.map((n) => n.y!);
      const minX = Math.min(...xs), maxX = Math.max(...xs);
      const minY = Math.min(...ys), maxY = Math.max(...ys);
      const rangeX = maxX - minX || 1;
      const rangeY = maxY - minY || 1;
      const sx = (x: number) => PAD + ((x - minX) / rangeX) * (SVG_W - 2 * PAD);
      const sy = (y: number) => PAD + ((y - minY) / rangeY) * (SVG_H - 2 * PAD);
      const byId = new Map(graphData.nodes.map((n) => [n.id, n]));

      const linesStr = graphData.links.map((lnk) => {
        const srcId = typeof lnk.source === "string" ? lnk.source : (lnk.source as InvestigationGraphNode)?.id;
        const tgtId = typeof lnk.target === "string" ? lnk.target : (lnk.target as InvestigationGraphNode)?.id;
        const src = byId.get(srcId);
        const tgt = byId.get(tgtId);
        if (src?.x === undefined || tgt?.x === undefined) return "";
        return `<line x1="${sx(src.x).toFixed(1)}" y1="${sy(src.y!).toFixed(1)}" x2="${sx(tgt.x).toFixed(1)}" y2="${sy(tgt.y!).toFixed(1)}" stroke="#94a3b8" stroke-width="1.2" stroke-opacity="0.6"/>`;
      }).join("");

      const circlesStr = gNodes.slice(0, 80).map((node, idx) => {
        const cx = sx(node.x!).toFixed(1);
        const cy = sy(node.y!).toFixed(1);
        const color = pickGraphNodeColor(node.group);
        const r = idx === 0 ? 11 : 7;
        const lbl = node.label.slice(0, 18).replace(/&/g, "&amp;").replace(/</g, "&lt;");
        const ly = (parseFloat(cy) - r - 4).toFixed(1);
        return `<circle cx="${cx}" cy="${cy}" r="${r}" fill="${color}" fill-opacity="0.82" stroke="#fff" stroke-width="0.8"/>
          <text x="${cx}" y="${ly}" text-anchor="middle" font-size="7.5" fill="#1e293b" font-family="ui-monospace,monospace">${lbl}</text>`;
      }).join("");

      return `<svg width="${SVG_W}" height="${SVG_H}" xmlns="http://www.w3.org/2000/svg" style="display:block;border:1.5px solid #e2e8f0;border-radius:3px;background:#f8fafc;margin-top:0.8em">
        ${linesStr}${circlesStr}
      </svg>`;
    })();

    const localFindingsHtml = `<section class="pdf-section">
      <div class="sec-hd"><span class="sec-num">${secLocalFindings}</span><span class="sec-title">Local Intelligence Database</span></div>
      ${localGraphLookup.status === "success" && localNodes.length > 0
        ? `<p style="margin-bottom:0.6em;font-size:9.5pt;color:#2c3e50">
            <strong>${localNodes.length}</strong> node${localNodes.length !== 1 ? "s" : ""} and
            <strong>${localRels.length}</strong> relationship${localRels.length !== 1 ? "s" : ""} found in local Neo4j database.
          </p>
          ${localGraphSvg}
          <table style="margin-top:0.9em">
            <thead><tr><th>Label(s)</th><th>Key Properties</th><th style="width:50px;text-align:center">Edges</th></tr></thead>
            <tbody>
              ${localNodes.slice(0, 15).map((node, i) => {
                const labelStr = node.labels.join(", ") || "Node";
                const props = Object.entries(node.properties)
                  .filter(([, v]) => v !== null && v !== undefined && String(v).trim() !== "")
                  .slice(0, 4)
                  .map(([k, v]) => `<strong>${k}:</strong> ${String(v).slice(0, 70)}`)
                  .join("<br/>");
                const edgeCount = localRels.filter((r) => r.source === node.id || r.target === node.id).length;
                return `<tr style="background:${i % 2 === 0 ? '#fff' : '#f7f9fc'}">
                  <td><span class="badge badge-source" style="white-space:nowrap">${labelStr}</span></td>
                  <td style="font-size:8.5pt;color:#55657a;line-height:1.5">${props || "—"}</td>
                  <td style="text-align:center;font-weight:700;color:#0a2342">${edgeCount}</td>
                </tr>`;
              }).join("")}
              ${localNodes.length > 15 ? `<tr><td colspan="3" class="muted" style="font-style:italic">…and ${localNodes.length - 15} more nodes</td></tr>` : ""}
            </tbody>
          </table>
          ${localRels.length > 0
            ? `<p style="margin-top:0.6em;font-size:8pt;color:#95a5a6">
                Relationship types: ${[...new Set(localRels.map((r) => r.relationship_type))].join(" · ")}
              </p>`
            : ""}
        `
        : localGraphLookup.status === "success"
          ? `<p class="muted">No matches found in local intelligence database for this observable.</p>`
          : `<p class="muted">Local database query not available at export time.</p>`}
    </section>`;

    const pdfDateStr = new Date().toISOString().slice(0, 10); // YYYY-MM-DD
    const safeObs = obs.replace(/[^a-zA-Z0-9._\-]/g, "_").slice(0, 80);
    const pdfTitle = `Skyfall_CTI_${safeObs}_${pdfDateStr}`;

    const html = `<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8"/>
<title>${pdfTitle}</title>
<style>
  *{box-sizing:border-box;margin:0;padding:0}
  body{font-family:'Segoe UI',Helvetica,Arial,sans-serif;background:#fff;color:#1c2333;font-size:10.5pt;line-height:1.55;padding:1.8cm 2cm}
  /* ── Header ── */
  .cover{display:flex;justify-content:space-between;align-items:center;background:#0a2342;color:#fff;padding:0.9em 1.2em;border-radius:3px 3px 0 0}
  .cover-title{font-size:16pt;font-weight:800;letter-spacing:-0.3px;color:#fff}
  .cover-sub{font-size:8.5pt;color:#90a4c0;margin-top:0.15em}
  .cover-right{display:flex;flex-direction:column;align-items:flex-end;gap:0.4em}
  .cover-right img{height:32px;object-fit:contain;filter:brightness(0) invert(1)}
  .cover-meta{font-size:7.5pt;color:#90a4c0;text-align:right;line-height:1.6}
  .tlp-badge{display:inline-block;padding:2px 8px;background:#ffffff22;border:1px solid #ffffff33;border-radius:2px;font-size:7.5pt;font-weight:700;color:#fff;letter-spacing:0.5px}
  /* ── Observable banner ── */
  .obs-banner{background:#f0f4fa;border-left:4px solid #0a2342;border-radius:0 0 3px 3px;padding:0.55em 1.2em;margin-bottom:1.6em;display:flex;align-items:baseline;gap:0.8em;flex-wrap:wrap}
  .obs-label{font-size:7pt;font-weight:700;text-transform:uppercase;letter-spacing:0.6px;color:#55657a;white-space:nowrap}
  .obs-val{font-family:'Courier New',monospace;font-size:11pt;color:#0a2342;font-weight:700;word-break:break-all}
  /* ── Section headers ── */
  .pdf-section{margin-bottom:1.8em}
  .sec-hd{display:flex;align-items:center;gap:0.5em;border-bottom:2px solid #0a2342;padding-bottom:0.3em;margin-bottom:0.9em}
  .sec-num{font-size:7.5pt;font-weight:700;color:#fff;background:#0a2342;border-radius:50%;width:17px;height:17px;display:inline-flex;align-items:center;justify-content:center;flex-shrink:0}
  .sec-title{font-size:11.5pt;font-weight:700;color:#0a2342;letter-spacing:-0.2px}
  /* ── Risk scorecard ── */
  .risk-card{display:flex;gap:1.2em;margin-bottom:0.9em;align-items:stretch}
  .risk-score-box{background:#fff5f5;border:2px solid ${lvlColor}44;border-radius:4px;padding:0.7em 1.2em;display:flex;flex-direction:column;align-items:center;justify-content:center;min-width:130px;flex-shrink:0}
  .risk-score-num{font-size:44pt;font-weight:900;color:${lvlColor};line-height:1;letter-spacing:-2px}
  .risk-score-lbl{margin-top:0.4em;font-size:8pt;font-weight:700;text-transform:uppercase;letter-spacing:0.6px;color:${lvlColor};background:${lvlColor}18;border:1px solid ${lvlColor}44;border-radius:2px;padding:2px 10px}
  .risk-stats-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:0.5em;flex:1}
  .risk-stat{background:#f7f9fc;border:1px solid #e8edf5;border-radius:3px;padding:0.4em 0.7em}
  .risk-stat-label{font-size:7pt;font-weight:700;text-transform:uppercase;letter-spacing:0.5px;color:#7a8a9a;margin-bottom:0.15em}
  .risk-stat-val{font-size:12pt;font-weight:800;color:#1c2333}
  .risk-stat-sub{font-size:7.5pt;color:#95a5a6;margin-top:0.05em}
  .risk-bar-wrap{margin-bottom:0.8em}
  .risk-bar-bg{width:100%;height:8px;background:#e6ecf5;border-radius:4px;overflow:hidden}
  .risk-bar-fg{height:100%;background:linear-gradient(90deg,#e67e22,${lvlColor});border-radius:4px}
  .risk-reasons{padding-left:1.1em;font-size:9pt;color:#2c3e50}
  .risk-reasons li{margin-bottom:0.2em}
  /* ── Analyzer counters ── */
  .az-counters{display:flex;gap:0.7em;margin-bottom:0.8em}
  .az-counter{flex:1;text-align:center;padding:0.5em 0.4em;border-radius:3px;border:1px solid}
  .az-counter-num{font-size:15pt;font-weight:800;line-height:1}
  .az-counter-lbl{font-size:7pt;font-weight:700;text-transform:uppercase;letter-spacing:0.5px;margin-top:0.15em}
  /* ── Tables ── */
  table{width:100%;border-collapse:collapse;font-size:9pt}
  thead tr{background:#0a2342}
  th{color:#fff;padding:7px 10px;text-align:left;font-size:8pt;font-weight:600;letter-spacing:0.3px}
  td{padding:5px 10px;border-bottom:1px solid #edf0f7;vertical-align:middle}
  /* ── Detail sections ── */
  .kv-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:0.5em 1em;margin-bottom:0.6em}
  .kv-item{background:#f7f9fc;border:1px solid #e8edf5;padding:0.35em 0.65em;border-radius:3px}
  .kv-label{display:block;font-size:7pt;font-weight:700;text-transform:uppercase;letter-spacing:0.5px;color:#7a8a9a;margin-bottom:0.1em}
  .kv-val{font-size:9pt;color:#1c2333;font-weight:600;word-break:break-all}
  .link-item{padding:0.5em 0;border-bottom:1px solid #edf0f7}
  .link-item:last-child{border-bottom:none}
  .link-label{font-weight:700;font-size:9.5pt;color:#1c2333}
  .link-source{display:inline-block;font-size:7pt;font-weight:700;background:#e6ecf5;color:#0a2342;border-radius:2px;padding:1px 6px;margin-left:5px;text-transform:uppercase;vertical-align:middle}
  .link-href{color:#1a6cbd;font-size:8.5pt;word-break:break-all;display:block;margin-top:2px}
  .stix-item{border-left:3px solid #3a7bd5;padding:0.5em 0.9em;margin-bottom:0.7em;background:#fafbfd;border-radius:0 3px 3px 0}
  .stix-meta{display:flex;align-items:center;flex-wrap:wrap;gap:5px;margin-bottom:0.25em}
  .badge{font-size:7pt;font-weight:700;border-radius:2px;padding:2px 7px;text-transform:uppercase;letter-spacing:0.4px}
  .badge-source{background:#e6ecf5;color:#0a2342}
  .badge-mal{background:#ffe5e5;color:#a00}
  .badge-clean{background:#e3f0ff;color:#0052a0}
  .stix-count{font-size:8.5pt;color:#7a8a9a}
  .stix-desc{font-size:9.5pt;margin:0.2em 0;color:#2c3e50}
  .stix-dates{font-size:8pt;color:#95a5a6;margin-top:0.15em}
  .note-item{border:1px solid #dce4f0;border-radius:3px;padding:0.65em 0.9em;margin-bottom:0.7em}
  .note-title{font-size:9.5pt;font-weight:700;margin-bottom:0.2em;color:#0a2342}
  .note-target{font-size:8pt;color:#1a6cbd;font-weight:600;margin-bottom:0.4em}
  .note-body{font-family:'Courier New',monospace;font-size:8pt;color:#2c3e50;white-space:pre-wrap;line-height:1.5}
  .muted{color:#7a8a9a;font-size:9.5pt}
  .pdf-footer{margin-top:2em;padding-top:0.6em;border-top:1px solid #dce4f0;display:flex;justify-content:space-between;font-size:7.5pt;color:#95a5a6}
  @media print{
    body{padding:1cm 1.5cm}
    .pdf-section{page-break-inside:avoid}
    .page-break{page-break-before:always}
    a{color:#1a6cbd}
  }
</style></head><body>

<!-- ══ HEADER ══════════════════════════════════════════════ -->
<div class="cover">
  <div>
    <div class="cover-title">Threat Intelligence Report</div>
    <div class="cover-sub">Skyfall CTI Platform &nbsp;·&nbsp; ${mode.toUpperCase()} Analysis &nbsp;·&nbsp; <span class="tlp-badge">TLP:${tlp}</span></div>
    <div class="cover-sub" style="margin-top:0.25em">Generated: ${now}</div>
  </div>
  <div class="cover-right">
    <img src="/unizar-logo.png" alt="Universidad de Zaragoza" style="filter:brightness(0) invert(1)" />
    <div class="cover-meta">Job #${dashboardSummary.jobId ?? "—"} &nbsp;·&nbsp; ${dashboardSummary.status}${dashboardSummary.playbook ? `<br/>${dashboardSummary.playbook}` : ""}</div>
  </div>
</div>

<div class="obs-banner">
  <span class="obs-label">Observable</span>
  <span class="obs-val">${obs}</span>
  ${dashboardSummary.geoCity || dashboardSummary.isp
    ? `<span style="font-size:8pt;color:#7a8a9a;margin-left:auto">${[dashboardSummary.geoCity, dashboardSummary.countryCode].filter(Boolean).join(", ")}${dashboardSummary.isp ? ` &nbsp;·&nbsp; ${dashboardSummary.isp}` : ""}${dashboardSummary.asn ? ` &nbsp;·&nbsp; AS${dashboardSummary.asn}` : ""}</span>`
    : ""}
</div>

<!-- ══ 1. RISK ASSESSMENT ══════════════════════════════════ -->
<section class="pdf-section">
  <div class="sec-hd"><span class="sec-num">1</span><span class="sec-title">Risk Assessment</span></div>
  <div class="risk-card">
    <div class="risk-score-box">
      <div class="risk-score-num">${dashboardSummary.riskScore}<span style="font-size:18pt;color:#b0bec5;font-weight:400">/100</span></div>
      <div class="risk-score-lbl">${dashboardSummary.riskLevel.toUpperCase()}</div>
    </div>
    <div class="risk-stats-grid">
      ${dashboardSummary.vtMalicious !== null ? `<div class="risk-stat">
        <div class="risk-stat-label">VirusTotal</div>
        <div class="risk-stat-val" style="color:#c0392b">${dashboardSummary.vtMalicious}<span style="font-size:9pt;color:#95a5a6;font-weight:400">/${dashboardSummary.vtTotalEngines ?? "?"}</span></div>
        <div class="risk-stat-sub">engines malicious</div>
      </div>` : ""}
      ${dashboardSummary.abuseConfidenceScore !== null ? `<div class="risk-stat">
        <div class="risk-stat-label">Abuse Score</div>
        <div class="risk-stat-val" style="color:#c0392b">${dashboardSummary.abuseConfidenceScore}<span style="font-size:9pt;color:#95a5a6;font-weight:400">/100</span></div>
        <div class="risk-stat-sub">${dashboardSummary.totalReports !== null ? `${dashboardSummary.totalReports} reports` : ""}${dashboardSummary.distinctUsers !== null ? ` · ${dashboardSummary.distinctUsers} users` : ""}</div>
      </div>` : ""}
      ${dashboardSummary.confidence !== null ? `<div class="risk-stat">
        <div class="risk-stat-label">Confidence</div>
        <div class="risk-stat-val" style="color:#e67e22">${dashboardSummary.confidence}<span style="font-size:9pt;color:#95a5a6;font-weight:400">%</span></div>
        <div class="risk-stat-sub">indicator confidence</div>
      </div>` : ""}
      ${dashboardSummary.vtSuspiciousEngines.length > 0 ? `<div class="risk-stat">
        <div class="risk-stat-label">VT Suspicious</div>
        <div class="risk-stat-val" style="color:#e67e22">${dashboardSummary.vtSuspiciousEngines.length}</div>
        <div class="risk-stat-sub">engines suspicious</div>
      </div>` : ""}
      <div class="risk-stat">
        <div class="risk-stat-label">STIX Events</div>
        <div class="risk-stat-val" style="color:#2980b9">${dashboardSummary.stixObjectCount}</div>
        <div class="risk-stat-sub">objects in bundle</div>
      </div>
      ${dashboardSummary.behaviorLabels.length > 0 ? `<div class="risk-stat">
        <div class="risk-stat-label">Behaviors</div>
        <div class="risk-stat-val" style="color:#8e44ad">${dashboardSummary.behaviorLabels.length}</div>
        <div class="risk-stat-sub">${dashboardSummary.behaviorLabels.slice(0, 2).join(", ")}</div>
      </div>` : ""}
    </div>
  </div>
  <div class="risk-bar-wrap">
    <div style="display:flex;justify-content:space-between;font-size:7.5pt;color:#95a5a6;margin-bottom:3px"><span>Risk Score</span><span>${dashboardSummary.riskScore}/100</span></div>
    <div class="risk-bar-bg"><div class="risk-bar-fg" style="width:${dashboardSummary.riskScore}%"></div></div>
  </div>
  ${dashboardSummary.riskReasons.length > 0 ? `<ul class="risk-reasons">${dashboardSummary.riskReasons.map((r) => `<li>${r}</li>`).join("")}</ul>` : ""}
</section>

<!-- ══ 2. ANALYZER RESULTS ════════════════════════════════ -->
<section class="pdf-section">
  <div class="sec-hd"><span class="sec-num">2</span><span class="sec-title">Analyzer Results — ${totalAnalyzers} analyzers executed</span></div>
  <div class="az-counters">
    <div class="az-counter" style="background:#f0fff4;border-color:#27ae6055;color:#27ae60">
      <div class="az-counter-num">${successCount}</div>
      <div class="az-counter-lbl">Completed</div>
    </div>
    <div class="az-counter" style="background:#fffbf0;border-color:#e67e2255;color:#e67e22">
      <div class="az-counter-num">${failedCount}</div>
      <div class="az-counter-lbl">Failed</div>
    </div>
    ${partialCount > 0 ? `<div class="az-counter" style="background:#fffdf0;border-color:#d6891055;color:#d68910">
      <div class="az-counter-num">${partialCount}</div>
      <div class="az-counter-lbl">Partial</div>
    </div>` : ""}
  </div>
  <table>
    <thead>
      <tr>
        <th style="width:22px">#</th>
        <th>Analyzer</th>
        <th style="width:110px">Status</th>
        <th style="width:70px;text-align:right">Duration</th>
      </tr>
    </thead>
    <tbody>${analyzerRows || `<tr><td colspan="4" class="muted">No analyzer data available.</td></tr>`}</tbody>
  </table>
</section>

<!-- ══ PAGE BREAK — detail starts here ═══════════════════ -->
<div class="page-break"></div>

<!-- ══ 3. INVESTIGATION LINKS ═════════════════════════════ -->
<section class="pdf-section">
  <div class="sec-hd"><span class="sec-num">3</span><span class="sec-title">Investigation Links</span></div>
  ${dashboardSummary.intelligenceLinks.length > 0
    ? `<div>${dashboardSummary.intelligenceLinks.map((l) =>
        `<div class="link-item"><span class="link-label">${l.label}</span><span class="link-source">${l.source}</span><a class="link-href" href="${l.href}">${l.href}</a></div>`
      ).join("")}</div>`
    : `<p class="muted">No investigation links returned.</p>`}
</section>

${geoSection}${screenshotsHtml}

<!-- ══ STIX SIGHTINGS ════════════════════════════════════ -->
<section class="pdf-section">
  <div class="sec-hd"><span class="sec-num">${secStix}</span><span class="sec-title">STIX Sightings</span></div>
  ${dashboardSummary.stixSightings.length > 0
    ? dashboardSummary.stixSightings.map((s) =>
        `<div class="stix-item">
          <div class="stix-meta">
            <span class="badge badge-source">${s.source}</span>
            ${s.reputation ? `<span class="badge ${s.reputation === "malicious" ? "badge-mal" : "badge-clean"}">${s.reputation}</span>` : ""}
            <span class="stix-count">${s.count} event${s.count !== 1 ? "s" : ""}</span>
          </div>
          ${s.description ? `<p class="stix-desc">${s.description}</p>` : ""}
          ${(s.firstSeen || s.lastSeen) ? `<div class="stix-dates">${s.firstSeen ? `First seen: ${new Date(s.firstSeen).toLocaleString()}` : ""}${s.firstSeen && s.lastSeen ? "&nbsp;·&nbsp;" : ""}${s.lastSeen ? `Last seen: ${new Date(s.lastSeen).toLocaleString()}` : ""}</div>` : ""}
        </div>`
      ).join("")
    : `<p class="muted">No STIX sightings available.</p>`}
</section>

<!-- ══ ANALYST NOTES ═════════════════════════════════════ -->
<section class="pdf-section">
  <div class="sec-hd"><span class="sec-num">${secNotes}</span><span class="sec-title">Analyst Notes</span></div>
  ${dashboardSummary.stixNotes.length > 0
    ? dashboardSummary.stixNotes.map((n) =>
        `<div class="note-item">
          <div class="note-title">${n.abstract || "Note"} <span class="badge badge-source">${n.source}</span></div>
          <div class="note-target">${targetLabel}</div>
          <div class="note-body">${n.content}</div>
        </div>`
      ).join("")
    : `<p class="muted">No analyst notes available.</p>`}
</section>

${localFindingsHtml}

<div class="pdf-footer">
  <span>Skyfall CTI &nbsp;·&nbsp; Confidential &nbsp;·&nbsp; Generated by Skyfall CTI Platform</span>
  <span>TLP:${tlp} &nbsp;·&nbsp; ${now}</span>
</div>

</body></html>`;

    try {
      showActionFeedback("Opening print dialog — save as PDF…");
      const printFrame = document.createElement("iframe");
      printFrame.style.position = "fixed";
      printFrame.style.left = "-9999px";
      printFrame.style.top = "-9999px";
      printFrame.style.width = "0";
      printFrame.style.height = "0";
      printFrame.style.border = "none";
      document.body.appendChild(printFrame);
      const frameDoc = printFrame.contentDocument ?? printFrame.contentWindow?.document;
      if (!frameDoc) {
        showActionFeedback("Unable to open print frame.");
        document.body.removeChild(printFrame);
        return;
      }
      frameDoc.open();
      frameDoc.write(html);
      frameDoc.close();
      // Wait for images/content to load before printing
      const triggerPrint = () => {
        try {
          printFrame.contentWindow?.print();
        } catch {
          // Fallback: open in new window
          const win = window.open("", "_blank");
          if (win) {
            win.document.write(html);
            win.document.close();
            win.print();
          }
        }
        setTimeout(() => {
          document.body.removeChild(printFrame);
        }, 1000);
        showActionFeedback("PDF print dialog opened.");
      };
      if (printFrame.contentWindow) {
        printFrame.contentWindow.onafterprint = () => {
          setTimeout(() => {
            if (printFrame.parentNode) document.body.removeChild(printFrame);
          }, 500);
        };
      }
      setTimeout(triggerPrint, 1800);
    } catch {
      showActionFeedback("PDF generation failed.");
    }
  };

  return (
    <div ref={shellRef} className={`${styles.shell}${isDark ? "" : ` ${styles.light}`}`}>
      <div className={styles.inner}>
        <header data-anim="header" className={styles.header}>
          <div style={{ display: "flex", alignItems: "center", gap: "0.9rem" }}>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src="/unizar-logo.png" alt="Universidad de Zaragoza" style={{ height: 28, objectFit: "contain", flexShrink: 0, filter: "brightness(0) invert(1)" }} />
            <div style={{ width: 1, height: 28, background: "rgba(128,128,128,0.2)", flexShrink: 0 }} />
            <div className={styles.headerMeta}>
              <p className={styles.eyebrow}>Skyfall CTI</p>
              <h1 className={styles.headerTitle}>{title}</h1>
              <p className={styles.headerSubtitle}>{subtitle}</p>
            </div>
          </div>

          <div className={styles.headerActions}>
            <span className={styles.onlineBadge}>
              <Radar size={12} /> IntelOwl Online
            </span>
            <button
              onClick={toggle}
              className={styles.backButton}
              style={{ cursor: "pointer" }}
              title={isDark ? "Switch to light mode" : "Switch to dark mode"}
            >
              {isDark ? <Sun size={12} /> : <Moon size={12} />}
              {isDark ? "LIGHT" : "DARK"}
            </button>
          </div>

          <div style={{ flex: "0 0 100%", paddingLeft: 4 }}>
            <Breadcrumb />
          </div>
        </header>

        <main className={styles.layout}>
          <section data-anim="request" className={`${styles.panel} ${styles.requestPanel}`}>
            <h2 className={styles.panelTitle}>
              {mode === "ip" || mode === "domain" ? <Globe size={13} /> : <Fingerprint size={13} />} Analysis Request
            </h2>

            <form onSubmit={onSubmit} className={styles.form}>
              <div>
                <label className={styles.fieldLabel}>
                  {mode === "ip" ? "IP Observable" : mode === "domain" ? "Domain Observable" : "File Hash Observable"}
                </label>
                <input
                  value={observable}
                  onChange={(event) => setObservable(event.target.value)}
                  className={`${styles.input} font-mono`}
                  placeholder={placeholder}
                  autoComplete="off"
                  spellCheck={false}
                />
                {hashHint && <p className={styles.hint}>Detected hash family: <strong>{hashHint}</strong></p>}
              </div>

              <div>
                <label className={styles.fieldLabel}>TLP</label>
                <select value={tlp} onChange={(event) => setTlp(event.target.value)} className={styles.select}>
                  <option value="CLEAR">CLEAR</option>
                  <option value="GREEN">GREEN</option>
                  <option value="AMBER">AMBER</option>
                  <option value="RED">RED</option>
                </select>
              </div>

              <div className={styles.actionRow}>
                <button type="submit" disabled={loading} className={styles.primaryButton}>
                  {loading ? <Loader2 size={15} className="animate-spin" /> : <Sparkles size={14} />}
                  {loading ? "Analyzing..." : "Analyze Now"}
                </button>

                <Link
                  href="/intelowl/analyze-ip"
                  className={`${styles.consoleLink} ${mode === "ip" ? styles.consoleLinkActive : ""}`}
                >
                  IP Console
                </Link>
                <Link
                  href="/intelowl/analyze-hash"
                  className={`${styles.consoleLink} ${mode === "hash" ? styles.consoleLinkActive : ""}`}
                >
                  Hash Console
                </Link>
                <Link
                  href="/intelowl/analyze-domain"
                  className={`${styles.consoleLink} ${mode === "domain" ? styles.consoleLinkActive : ""}`}
                >
                  Domain Console
                </Link>
              </div>



              {error && <p className={styles.error}>{error}</p>}
            </form>
          </section>

          <section data-anim="result" className={`${styles.panel} ${styles.resultPanel}`}>
            <div className={styles.resultHeader}>
              <h2 className={styles.resultTitle}>Analysis Result</h2>
              <div className={styles.tabBar}>
                {(["external", "local"] as ResultTab[]).map((tab) => (
                  <button
                    key={tab}
                    type="button"
                    onClick={() => setActiveTab(tab)}
                    className={`${styles.tabButton} ${activeTab === tab ? styles.tabButtonActive : ""}`}
                  >
                    {tab === "external" ? "external summary" : "local summary"}
                  </button>
                ))}
              </div>
            </div>

            {!result && !loading && (
              <div className={styles.emptyState}>Submit an observable to inspect IntelOwl output.</div>
            )}

            {loading && (
              <div className={styles.loadingOverlay}>
                <div className={styles.spinnerRing} />
                <p className={styles.loadingText}>Analyzing observable…</p>
                <p className={styles.loadingHint}>Querying all threat intelligence sources. This may take a few seconds.</p>
              </div>
            )}

            {result && activeTab === "external" && (
              <div className={styles.summary}>
                {dashboardSummary && (
                  <>
                    <div className={styles.kpiGrid}>
                      <article data-anim="kpi" className={styles.kpiCard}>
                        <p className={styles.kpiLabel}>Job ID</p>
                        <p className={styles.kpiValue}>{dashboardSummary.jobId ?? "n/a"}</p>
                        <p className={styles.kpiMeta}>Playbook: {dashboardSummary.playbook ?? "n/a"}</p>
                      </article>

                      <article data-anim="kpi" className={styles.kpiCard}>
                        <p className={styles.kpiLabel}>Execution Status</p>
                        <p className={styles.kpiValue}>{dashboardSummary.status}</p>
                        <p className={styles.kpiMeta}>Total Time: {formatSeconds(dashboardSummary.processTime)}</p>
                      </article>

                      <article data-anim="kpi" className={styles.kpiCard}>
                        <p className={styles.kpiLabel}>Analyzer Coverage</p>
                        <p className={styles.kpiValue}>
                          {dashboardSummary.analyzerSuccess}/{dashboardSummary.analyzersRequested}
                        </p>
                        <p className={styles.kpiMeta}>trusted sources completed</p>
                      </article>

                      <article data-anim="kpi" className={styles.kpiCard}>
                        <p className={styles.kpiLabel}>STIX Bundle</p>
                        <p className={styles.kpiValue}>{dashboardSummary.stixObjectCount}</p>
                        <p className={styles.kpiMeta}>objects exported</p>
                      </article>
                    </div>

                    <div data-anim="detail" className={styles.rowThree}>
                      <article className={`${styles.riskCard} ${riskTone(dashboardSummary.riskLevel).panel}`}>
                        <h3 className={styles.sectionTitle}>
                          <Gauge size={12} /> Risk Semaphore
                        </h3>
                        <p className={styles.riskScore}>{dashboardSummary.riskScore}/100</p>
                        <div className={styles.progressTrack}>
                          <div
                            className={`${styles.progressBar} ${riskTone(dashboardSummary.riskLevel).meter}`}
                            style={{ width: `${dashboardSummary.riskScore}%` }}
                          />
                        </div>
                        <div className={styles.riskNotes}>
                          <span className={riskTone(dashboardSummary.riskLevel).badge}>{dashboardSummary.riskLevel}</span>
                          {dashboardSummary.riskReasons.slice(0, 2).map((reason) => (
                            <p key={reason}>{reason}</p>
                          ))}
                        </div>
                      </article>

                      <article className={styles.quickActions}>
                        <h3 className={styles.sectionTitle}>
                          <FileText size={12} /> Quick Actions
                        </h3>

                        <div className={styles.quickActionsButtons}>
                          <button
                            type="button"
                            onClick={() => copyToClipboard(dashboardSummary.observableValue, "IOC")}
                            className={styles.quickButton}
                          >
                            <Copy size={11} /> Copy IOC
                          </button>

                          <button
                            type="button"
                            onClick={() => copyToClipboard(dashboardSummary.indicatorId ?? dashboardSummary.bundleId, "STIX ID")}
                            className={styles.quickButton}
                          >
                            <Copy size={11} /> Copy STIX ID
                          </button>

                          <button type="button" onClick={exportPdfReport} className={styles.quickButton}>
                            <Download size={11} /> Download PDF Report
                          </button>

                          { /* Repeat Analysis Button */ }
                          <button
                            type="button"
                            onClick={(e) => onSubmit(e as any)}
                            disabled={loading}
                            className={styles.quickButton}
                          >
                            <Sparkles size={11} /> {loading ? "Analyzing..." : "Repeat Analysis"}
                          </button>
                        </div>

                        <div className={styles.quickMeta}>
                            {(dashboardSummary.indicatorId && dashboardSummary.indicatorId !== "n/a") && <p className={styles.truncate}>Indicator ID: {dashboardSummary.indicatorId}</p>}
                            {(dashboardSummary.bundleId && dashboardSummary.bundleId !== "n/a") && <p className={styles.truncate}>Bundle ID: {dashboardSummary.bundleId}</p>}

                        </div>

                        {actionFeedback && <p className={styles.feedback}>{actionFeedback}</p>}
                      </article>

                      <article className={styles.contextCard}>
                        <h3 className={styles.sectionTitle}>
                          <Activity size={12} /> Threat and Context
                        </h3>
                        <div className={styles.contextList}>
                          <p>Observable: <span className="font-mono">{dashboardSummary.observableValue}</span></p>
                          <p>TLP: <strong>{tlp}</strong></p>
                          <p>Mode: <strong>{mode.toUpperCase()}</strong></p>
                          {dashboardSummary.countryCode && <p>Country: <strong>{dashboardSummary.countryCode}</strong></p>}
                          {dashboardSummary.isp && <p>ISP/Owner: <strong>{dashboardSummary.isp}</strong></p>}
                          {dashboardSummary.asn && <p>ASN: <strong>{dashboardSummary.asn}</strong></p>}
                        </div>
                        <div className={styles.vtSignal}>
                          {dashboardSummary.vtTotalEngines && <p>{dashboardSummary.vtMalicious ?? 0}/{dashboardSummary.vtTotalEngines} engines flagged malicious</p>}
                          {dashboardSummary.confidence && <p>Indicator confidence: {dashboardSummary.confidence}</p>}
                        </div>
                      </article>
                    </div>

                    <section data-anim="detail" className={styles.globeShowcase}>
                      <div className={styles.investigationHeader}>
                        <h3 className={styles.sectionTitle}>
                          <MapPinned size={12} /> IOC Exact Geolocation Map
                        </h3>
                        <span className={styles.sectionMuted}>Transparent animated globe with outbound attack paths</span>
                      </div>
                      <IOCGlobeMap
                        observable={dashboardSummary.observableValue}
                        sourceLatitude={dashboardSummary.latitude}
                        sourceLongitude={dashboardSummary.longitude}
                        sourceCountry={dashboardSummary.countryCode}
                        targets={dashboardSummary.targetCountries}
                        resolvedIpPoints={dashboardSummary.resolvedIpGeoPoints}
                      />
                    </section>

                    <section data-anim="detail" className={styles.investigationBoard}>
                      <div className={styles.investigationHeader}>
                        <h3 className={styles.sectionTitle}>
                          <ScanSearch size={12} /> Expanded Investigation Report
                        </h3>
                        <span className={styles.sectionMuted}>Concrete evidence, mapped context and direct intel pivots</span>
                      </div>

                      <div className={styles.investigationGrid}>
                        <article data-anim="report-block" className={styles.reportCard}>
                          <h4 className={styles.reportTitle}><ShieldCheck size={14} /> Operational Verdict</h4>
                          <p className={styles.reportLead}>
                            {dashboardSummary.riskLevel} risk posture with score {dashboardSummary.riskScore}/100 for IOC
                            <span className="font-mono"> {dashboardSummary.observableValue}</span>.
                          </p>
                          <div className={styles.reportMetrics}>
                            {dashboardSummary.abuseConfidenceScore !== null && <span>Abuse score: <strong>{dashboardSummary.abuseConfidenceScore}</strong></span>}
                            {dashboardSummary.totalReports !== null && <span>Reports: <strong>{dashboardSummary.totalReports}</strong></span>}
                            {dashboardSummary.distinctUsers !== null && <span>Distinct reporters: <strong>{dashboardSummary.distinctUsers}</strong></span>}
                            {dashboardSummary.confidence !== null && <span>Indicator confidence: <strong>{dashboardSummary.confidence}</strong></span>}
                          </div>
                          <ul className={styles.reportList}>
                            {dashboardSummary.riskReasons.slice(0, 3).map((reason) => (
                              <li key={reason}>{reason}</li>
                            ))}
                          </ul>
                        </article>

                        <article data-anim="report-block" className={styles.reportCard}>
                          <h4 className={styles.reportTitle}><MapPinned size={14} /> Infrastructure and Geo Context</h4>
                          <div className={styles.reportLines}>
                            {(dashboardSummary.isp || dashboardSummary.asOwner) && <p>ISP/Owner: <strong>{dashboardSummary.isp ?? dashboardSummary.asOwner}</strong></p>}
                            <p>
                              {dashboardSummary.asn && <span>ASN: <strong>{dashboardSummary.asn}</strong></span>}
                              {dashboardSummary.asn && dashboardSummary.network && <span> · </span>}
                              {dashboardSummary.network && <span>Network: <span className="font-mono">{dashboardSummary.network}</span></span>}
                            </p>
                            {dashboardSummary.usageType && <p>Usage type: <strong>{dashboardSummary.usageType}</strong></p>}
                            {dashboardSummary.domain && <p>Domain: <strong>{dashboardSummary.domain}</strong></p>}
                            {(dashboardSummary.geoCity || dashboardSummary.countryCode) && (
                              <p>
                                Geo: {dashboardSummary.geoCity && <strong>{dashboardSummary.geoCity}</strong>}
                                {dashboardSummary.geoRegion && <span>, <strong>{dashboardSummary.geoRegion}</strong></span>}
                                {dashboardSummary.countryCode && <span> · {dashboardSummary.countryCode}</span>}
                              </p>
                            )}
                            {(dashboardSummary.latitude !== null && dashboardSummary.longitude !== null) && <p>Coordinates: <strong>{dashboardSummary.latitude}</strong>, <strong>{dashboardSummary.longitude}</strong></p>}
                            {dashboardSummary.timezone && <p>Timezone: <strong>{dashboardSummary.timezone}</strong></p>}
                          </div>
                        </article>

                        <article data-anim="report-block" className={styles.reportCard}>
                          <h4 className={styles.reportTitle}><Activity size={14} /> Threat Evidence</h4>
                          <div className={styles.inlineSection}>
                            <p className={styles.reportMiniTitle}>Abuse categories</p>
                            <div className={styles.badgeWrap}>
                              {dashboardSummary.abuseCategories.slice(0, 8).map((entry) => (
                                <span key={entry.name} className={styles.reportBadge}>{entry.name} ({entry.count})</span>
                              ))}
                              {dashboardSummary.abuseCategories.length === 0 && <span className={styles.reportHint}>No category detail available.</span>}
                            </div>
                          </div>

                          <div className={styles.inlineSection}>
                            <p className={styles.reportMiniTitle}>Observed behaviors</p>
                            <div className={styles.badgeWrap}>
                              {dashboardSummary.behaviorLabels.map((behavior) => (
                                <span key={behavior} className={styles.reportBadgeSoft}>{behavior}</span>
                              ))}
                              {dashboardSummary.behaviorLabels.length === 0 && <span className={styles.reportHint}>No behavior labels returned.</span>}
                            </div>
                          </div>

                          {dashboardSummary.urlscanScreenshots.length > 0 && (
                            <div className={styles.evidenceSection}>
                              <p className={styles.reportMiniTitle}>Urlscan Visual Evidence ({dashboardSummary.urlscanScreenshots.length})</p>
                              <div className={styles.screenshotGrid}>
                                {dashboardSummary.urlscanScreenshots.map((url, idx) => (
                                  <button
                                    key={`${url}-${idx}`}
                                    type="button"
                                    className={`${styles.screenshotWrapper} ${styles.screenshotClickable}`}
                                    onClick={() => openLightbox(url)}
                                    title="Click to enlarge"
                                  >
                                    <img
                                      src={url}
                                      alt={`Urlscan Evidence ${idx + 1}`}
                                      className={styles.screenshotImg}
                                      loading="lazy"
                                    />
                                    <div className={styles.screenshotOverlay}>
                                      <ScanSearch size={13} style={{ display: "inline", marginRight: "0.3rem", verticalAlign: "middle" }} />
                                      Evidence #{idx + 1} · click to enlarge
                                    </div>
                                  </button>
                                ))}
                              </div>
                              {dashboardSummary.urlscanReportUrl && (
                                <a
                                  href={dashboardSummary.urlscanReportUrl}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="text-[10px] text-blue-400 hover:underline mt-1 inline-block"
                                >
                                  View full Urlscan report
                                </a>
                              )}
                            </div>
                          )}

                        </article>


                        <article data-anim="report-block" className={styles.reportCard}>
                          <h4 className={styles.reportTitle}><Target size={14} /> Targeting and MITRE Mapping</h4>
                          <div className={styles.inlineSection}>
                            <p className={styles.reportMiniTitle}>Target distribution</p>
                            <ul className={styles.reportListCompact}>
                              {dashboardSummary.targetCountries.slice(0, 6).map((entry) => (
                                <li key={entry.country}>
                                  {entry.country}: <strong>{entry.value}</strong> ({formatPercent(entry.percent)})
                                </li>
                              ))}
                              {dashboardSummary.targetCountries.length === 0 && <li>No targeting distribution available.</li>}
                            </ul>
                          </div>

                          <div className={styles.inlineSection}>
                            <p className={styles.reportMiniTitle}>MITRE techniques</p>
                            <div className={styles.badgeWrap}>
                              {dashboardSummary.mitreTechniques.map((technique) => (
                                <span key={technique} className={styles.reportBadgeSoft}>{technique}</span>
                              ))}
                              {dashboardSummary.mitreTechniques.length === 0 && <span className={styles.reportHint}>No MITRE techniques observed.</span>}
                            </div>
                          </div>
                        </article>

                        <article data-anim="report-block" className={styles.reportCard}>
                          <h4 className={styles.reportTitle}><Link2 size={14} /> Investigation Links</h4>
                          <div className={styles.referenceList}>
                            {dashboardSummary.intelligenceLinks.map((link) => (
                              <a
                                key={`${link.source}-${link.href}`}
                                href={link.href}
                                target="_blank"
                                rel="noreferrer"
                                className={styles.referenceItem}
                              >
                                <span>{link.label}</span>
                                <span className={styles.referenceMeta}>{link.source}</span>
                                <ExternalLink size={13} />
                              </a>
                            ))}
                            {dashboardSummary.intelligenceLinks.length === 0 && (
                              <p className={styles.reportHint}>No external references were returned by this run.</p>
                            )}
                          </div>
                        </article>

                        <article data-anim="report-block" className={styles.reportCard}>
                          <h4 className={styles.reportTitle}><Waypoints size={14} /> Recommended Actions</h4>
                          <ul className={styles.recommendationList}>
                            <li><CheckCircle2 size={13} />Block IOC at email and perimeter gateways.</li>
                            <li><CheckCircle2 size={13} />Create SIEM detection on inbound SMTP from this IP.</li>
                            {dashboardSummary.network && <li><CheckCircle2 size={13} />Hunt related events in network range <span className="font-mono">{dashboardSummary.network}</span>.</li>}
                            {dashboardSummary.indicatorId && <li><CheckCircle2 size={13} />Track STIX indicator <span className="font-mono">{dashboardSummary.indicatorId}</span> for campaign pivots.</li>}
                          </ul>
                        </article>
                      </div>
                    </section>

                    <div data-anim="detail" className={styles.rowAnalyzer}>
                      <article className={styles.analyzerBoard}>
                        <div className={styles.resultHeader}>
                          <h3 className={styles.sectionTitle}>
                            <BarChart3 size={12} /> Analyzer Execution Board
                          </h3>
                          <span className={styles.sectionMuted}>
                            {analyzerReportDetails.length} reports · {dashboardSummary.analyzerSuccess} success · {dashboardSummary.analyzerFailed} failed
                          </span>
                        </div>

                        <div className={styles.coverageTrack}>
                          <div
                            className={styles.coverageBar}
                            style={{
                              width: `${dashboardSummary.analyzersRequested > 0
                                  ? (dashboardSummary.analyzerSuccess / dashboardSummary.analyzersRequested) * 100
                                  : 0
                                }%`,
                            }}
                          />
                        </div>

                        <div className={styles.analyzerList}>
                          {analyzerReportDetails.map((entry) => (
                            <button
                              key={`${entry.name}-${entry.id ?? "na"}`}
                              type="button"
                              className={styles.analyzerItemButton}
                              onClick={() => setSelectedAnalyzerDetail(entry)}
                            >
                              <div className={styles.analyzerItemHead}>
                                <p className={styles.analyzerName}>{entry.name}</p>
                                <div className={styles.analyzerMeta}>
                                  <span className={styles.sectionMuted}>{formatSeconds(entry.processTime)}</span>
                                  <span className={statusBadgeClasses(entry.status)}>{entry.status}</span>
                                </div>
                              </div>

                              <div className={styles.analyzerCounts}>
                                <span><Activity size={12} /> {entry.type ?? "analyzer"}</span>
                                <span><Clock3 size={12} /> {formatDateTime(entry.endTime ?? entry.startTime)}</span>
                                <span><Database size={12} /> ID {entry.id ?? "n/a"}</span>
                              </div>

                              {entry.errors.length > 0 && (
                                <p className={styles.analyzerError}>Error: {truncateText(entry.errors[0], 180)}</p>
                              )}
                            </button>
                          ))}
                          {analyzerReportDetails.length === 0 && (
                            <p className={styles.sectionMuted}>No analyzer reports were returned.</p>
                          )}
                        </div>
                      </article>

                      <article className={styles.timelineCard}>
                        <h3 className={styles.sectionTitle}>
                          <Clock3 size={12} /> Timeline and Output
                        </h3>
                        <div className={styles.contextList}>
                          <p>Received: <span>{formatDateTime(dashboardSummary.receivedAt)}</span></p>
                          <p>Finished: <span>{formatDateTime(dashboardSummary.finishedAt)}</span></p>
                          <p>Warnings: <strong>{dashboardSummary.warningsCount}</strong></p>
                          <p>Errors: <strong>{dashboardSummary.errorsCount}</strong></p>
                        </div>

                        {dashboardSummary.resolutions.length > 0 && (
                          <div className={styles.resolutionCard}>
                            <p className={styles.sectionTitle}>Resolved Domains</p>
                            <div className={styles.resolutionList}>
                              {dashboardSummary.resolutions.map((domain) => (
                                <div key={domain} className="flex justify-between items-center bg-cyber-dark/40 py-1.5 px-3 rounded text-sm mb-1 border border-white/5">
                                  <p className="font-mono truncate mr-2 text-blue-200">{domain}</p>
                                  <Link
                                    href={`/intelowl/analyze-ip?observable=${encodeURIComponent(domain)}`}
                                    className="text-xs text-cyber-accent hover:text-white flex items-center shrink-0 uppercase tracking-widest tracking-wide font-medium bg-black/20 px-2 py-1 rounded transition-colors"
                                  >
                                    <ScanSearch size={10} className="mr-1.5" /> Pivot
                                  </Link>
                                </div>
                              ))}
                            </div>
                          </div>
                        )}
                      </article>
                    </div>

                    {dashboardSummary.resolvedIpGeoPoints.length > 0 && (
                      <div data-anim="detail" className={styles.rowAnalyzer}>
                        <article className={`${styles.stixCard} ${styles.stixWide}`}>
                          <h3 className={styles.sectionTitle}>
                            <Network size={12} /> Resolved IP Infrastructure Geolocation
                          </h3>
                          <div className={styles.resolvedIpGrid}>
                            {dashboardSummary.resolvedIpGeoPoints.map((rip) => (
                              <article key={rip.ip} className={styles.resolvedIpCard}>
                                <div className={styles.resolvedIpHead}>
                                  <span className={styles.resolvedIpValue}>{rip.ip}</span>
                                  {rip.countryCode && <span className={styles.countryBadge}>{rip.countryCode}</span>}
                                </div>
                                <div className={styles.resolvedIpDetails}>
                                  {rip.isp && <p className={styles.resolvedIpText}><strong>ISP:</strong> {rip.isp}</p>}
                                  {rip.asn && <p className={styles.resolvedIpText}><strong>ASN:</strong> {rip.asn}</p>}
                                  <p className={styles.resolvedIpText}><strong>Location:</strong> {rip.lat.toFixed(4)}, {rip.lng.toFixed(4)}</p>
                                </div>
                                <div className="mt-2 text-right">
                                  <Link
                                    href={`/intelowl/analyze-ip?observable=${encodeURIComponent(rip.ip)}`}
                                    className={styles.quickButton}
                                    style={{ display: "inline-flex" }}
                                  >
                                    <ScanSearch size={11} className="mr-1" /> Pivot to IP Analysis
                                  </Link>
                                </div>
                              </article>
                            ))}
                          </div>
                        </article>
                      </div>
                    )}

                    {dashboardSummary.otxPulseReports.length > 0 && (
                      <div data-anim="detail" className={styles.rowAnalyzer}>
                        <article className={`${styles.stixCard} ${styles.stixWide}`}>
                          <h3 className={styles.sectionTitle}>
                            <Radar size={12} /> OTX Pulse Intelligence
                          </h3>
                          <div className={styles.otxPulseGrid}>
                            {dashboardSummary.otxPulseReports.map((pulse) => (
                              <article key={pulse.id} className={styles.otxPulseCard}>
                                <h4 className={styles.otxPulseName}>{pulse.name}</h4>
                                <div className={styles.otxPulseMeta}>
                                  <span className={styles.reportBadge}>{pulse.indicatorCount} indicators</span>
                                  <span className={styles.reportBadgeSoft}>Pulse {pulse.pulseId.slice(0, 10)}…</span>
                                </div>
                                {pulse.description && <p className={styles.otxPulseDesc}>{truncateText(pulse.description, 200)}</p>}
                              </article>
                            ))}
                          </div>
                          {dashboardSummary.otxIndicators.length > 0 && (
                            <div className={styles.otxIndicatorList}>
                              <p className={styles.reportMiniTitle}>IOC Indicators ({dashboardSummary.otxIndicators.length})</p>
                              {dashboardSummary.otxIndicators.slice(0, 20).map((ind) => (
                                <div key={ind.id} className={styles.otxIndicatorRow}>
                                  <div className={styles.otxIndicatorHead}>
                                    <span className={`font-mono ${styles.otxIndicatorValue}`}>{truncateText(ind.value, 50)}</span>
                                    <span className={styles.reportBadgeSoft}>{ind.iocType}</span>
                                    {ind.isActive && <span className={styles.otxActiveBadge}>ACTIVE</span>}
                                    {ind.pulseCount > 0 && <span className={styles.reportBadge}>{ind.pulseCount} pulses</span>}
                                  </div>
                                  <div className={styles.otxTagRow}>
                                    {ind.tags.slice(0, 6).map((tag) => (
                                      <span key={tag} className={styles.otxTagBadge}>{tag}</span>
                                    ))}
                                  </div>
                                  <div className={styles.otxIndicatorMeta}>
                                    {ind.country && <span>Country: {ind.country}</span>}
                                    {ind.city && <span>City: {ind.city}</span>}
                                    {ind.asn && <span>ASN: {ind.asn}</span>}
                                    {ind.whoisLink && (
                                      <a href={ind.whoisLink} target="_blank" rel="noreferrer" className={styles.otxWhoisLink}>
                                        WHOIS <ExternalLink size={10} />
                                      </a>
                                    )}
                                  </div>
                                </div>
                              ))}
                            </div>
                          )}
                        </article>
                      </div>
                    )}

                    {dashboardSummary.stixSightings.length > 0 && (
                      <div data-anim="detail" className={styles.rowAnalyzer}>
                        <article className={`${styles.stixCard} ${styles.stixWide}`}>
                          <h3 className={styles.sectionTitle}>
                            <ScanSearch size={12} /> STIX Sightings Timeline
                          </h3>
                          <div className={styles.sightingList}>
                            {dashboardSummary.stixSightings.map((sighting) => (
                              <article key={sighting.id} className={styles.sightingCard}>
                                <div className={styles.sightingHeader}>
                                  <span className={styles.reportBadge}>{sighting.source}</span>
                                  {sighting.reputation && (
                                    <span className={`${styles.reportBadge} ${sighting.reputation === "malicious" ? styles.statusFailed : styles.statusOther
                                      }`}>{sighting.reputation}</span>
                                  )}
                                  <span className={styles.sightingCount}>{sighting.count} events</span>
                                </div>
                                <p className={styles.sightingDesc}>{truncateText(sighting.description, 300)}</p>
                                <div className={styles.sightingTimeline}>
                                  {sighting.firstSeen && <span>First seen: {formatDateTime(sighting.firstSeen)}</span>}
                                  {sighting.lastSeen && <span>Last seen: {formatDateTime(sighting.lastSeen)}</span>}
                                </div>
                                {sighting.scores && (
                                  <div className={styles.sightingScoreGrid}>
                                    {Object.entries(sighting.scores).map(([key, val]) => (
                                      <div key={key} className={styles.sightingScoreItem}>
                                        <span className={styles.sightingScoreLabel}>{key}</span>
                                        <span className={styles.sightingScoreValue}>{val}/5</span>
                                      </div>
                                    ))}
                                  </div>
                                )}
                                {sighting.behaviors.length > 0 && (
                                  <div className={styles.badgeWrap}>
                                    {sighting.behaviors.map((b) => (
                                      <span key={b} className={styles.sightingBehaviorBadge}>{b}</span>
                                    ))}
                                  </div>
                                )}
                                {sighting.vtMaliciousCount > 0 && (
                                  <div className={styles.sightingEngines}>
                                    <span className={styles.engineMalicious}>{sighting.vtMaliciousCount} malicious</span>
                                    {sighting.vtSuspiciousCount > 0 && (
                                      <span className={styles.engineSuspicious}>{sighting.vtSuspiciousCount} suspicious</span>
                                    )}
                                  </div>
                                )}
                              </article>
                            ))}
                          </div>
                        </article>
                      </div>
                    )}

                    {(dashboardSummary.vtMaliciousEngines.length > 0 || dashboardSummary.vtSuspiciousEngines.length > 0 || dashboardSummary.crowdsecBlocklists.length > 0) && (
                      <div data-anim="detail" className={styles.investigationGrid}>
                        {(dashboardSummary.vtMaliciousEngines.length > 0 || dashboardSummary.vtSuspiciousEngines.length > 0) && (
                          <article data-anim="report-block" className={styles.reportCard}>
                            <h4 className={styles.reportTitle}><ShieldCheck size={14} /> VirusTotal Engine Breakdown</h4>
                            <div className={styles.reportMetrics}>
                              <span>Malicious: <strong className={styles.engineMalicious}>{dashboardSummary.vtMaliciousEngines.length}</strong></span>
                              <span>Suspicious: <strong className={styles.engineSuspicious}>{dashboardSummary.vtSuspiciousEngines.length}</strong></span>
                              {dashboardSummary.vtTotalEngines && <span>Total: <strong>{dashboardSummary.vtTotalEngines}</strong></span>}
                            </div>
                            {dashboardSummary.vtMaliciousEngines.length > 0 && (
                              <div className={styles.inlineSection}>
                                <p className={styles.reportMiniTitle}>Malicious Engines</p>
                                <div className={styles.engineGrid}>
                                  {dashboardSummary.vtMaliciousEngines.map((engine) => (
                                    <span key={engine} className={styles.engineMaliciousBadge}>{engine}</span>
                                  ))}
                                </div>
                              </div>
                            )}
                            {dashboardSummary.vtSuspiciousEngines.length > 0 && (
                              <div className={styles.inlineSection}>
                                <p className={styles.reportMiniTitle}>Suspicious Engines</p>
                                <div className={styles.engineGrid}>
                                  {dashboardSummary.vtSuspiciousEngines.map((engine) => (
                                    <span key={engine} className={styles.engineSuspiciousBadge}>{engine}</span>
                                  ))}
                                </div>
                              </div>
                            )}
                            <div className={styles.inlineSection}>
                              <p className={styles.reportMiniTitle}>Flags</p>
                              <div className={styles.reportMetrics}>
                                {dashboardSummary.abuseIsWhitelisted !== null && (
                                  <span>Whitelisted: <strong>{dashboardSummary.abuseIsWhitelisted ? "Yes" : "No"}</strong></span>
                                )}
                                {dashboardSummary.abuseIsTor !== null && (
                                  <span>Tor Exit: <strong>{dashboardSummary.abuseIsTor ? "Yes" : "No"}</strong></span>
                                )}
                              </div>
                            </div>
                          </article>
                        )}

                        {dashboardSummary.crowdsecBlocklists.length > 0 && (
                          <article data-anim="report-block" className={styles.reportCard}>
                            <h4 className={styles.reportTitle}><AlertTriangle size={14} /> CrowdSec Intelligence</h4>
                            <div className={styles.reportMetrics}>
                              {dashboardSummary.crowdsecBackgroundNoise && (
                                <span>Noise: <strong>{dashboardSummary.crowdsecBackgroundNoise}</strong></span>
                              )}
                              {dashboardSummary.crowdsecDaysAge !== null && (
                                <span>Active: <strong>{dashboardSummary.crowdsecDaysAge} days</strong></span>
                              )}
                            </div>
                            {dashboardSummary.crowdsecScoreOverall && Object.values(dashboardSummary.crowdsecScoreOverall).some(v => typeof v === 'number' && v > 0) && (
                              <div className={styles.sightingScoreGrid}>
                                {Object.entries(dashboardSummary.crowdsecScoreOverall)
                                  .filter(([_, val]) => typeof val === 'number' && val > 0)
                                  .map(([key, val]) => (
                                  <div key={key} className={styles.sightingScoreItem}>
                                    <span className={styles.sightingScoreLabel}>{key}</span>
                                    <span className={styles.sightingScoreValue}>{val}/5</span>
                                  </div>
                                ))}
                              </div>
                            )}
                            <div className={styles.inlineSection}>
                              <p className={styles.reportMiniTitle}>Blocklists</p>
                              <div className={styles.badgeWrap}>
                                {dashboardSummary.crowdsecBlocklists.map((bl) => (
                                  <span key={bl} className={styles.reportBadge}>{bl}</span>
                                ))}
                              </div>
                            </div>
                          </article>
                        )}
                      </div>
                    )}

                    {/* ── Hash-specific sections ─────────────────────────── */}
                    {mode === "hash" && dashboardSummary && (
                      <>
                        {/* File metadata + vendor intelligence */}
                        {(dashboardSummary.hashFileType || dashboardSummary.hashVendorIntel.length > 0 || dashboardSummary.hashKasperskyVerdict) && (
                          <div data-anim="detail" className={styles.investigationGrid}>
                            {(dashboardSummary.hashFileType || dashboardSummary.hashFileArch || dashboardSummary.hashFileSize !== null || dashboardSummary.hashOriginCountry || dashboardSummary.hashDeliveryMethod) && (
                              <article data-anim="report-block" className={`${styles.reportCard} ${styles.hashMetaCard}`} style={{ position: "relative" }}>
                                <HUDBrackets />
                                <h4 className={styles.reportTitle}><Fingerprint size={14} /> File Metadata</h4>
                                <div className={styles.reportLines}>
                                  {dashboardSummary.hashMd5 && <p>MD5: <span style={{ fontFamily: "monospace", color: "#E85419", fontSize: "0.64rem" }}>{dashboardSummary.hashMd5}</span></p>}
                                  {dashboardSummary.hashSha1 && <p>SHA1: <span style={{ fontFamily: "monospace", color: "rgba(212,212,212,0.6)", fontSize: "0.62rem" }}>{dashboardSummary.hashSha1}</span></p>}
                                  {dashboardSummary.hashSha256 && <p>SHA256: <span style={{ fontFamily: "monospace", color: "rgba(212,212,212,0.6)", fontSize: "0.62rem" }}>{dashboardSummary.hashSha256.slice(0, 32)}…</span></p>}
                                  {dashboardSummary.hashFileType && <p>Type: <strong>{dashboardSummary.hashFileType}</strong></p>}
                                  {dashboardSummary.hashFileArch && <p>Arch: <strong>{dashboardSummary.hashFileArch}</strong></p>}
                                  {dashboardSummary.hashFileSize !== null && <p>Size: <strong>{(dashboardSummary.hashFileSize / 1024).toFixed(1)} KB</strong></p>}
                                  {dashboardSummary.hashOriginCountry && <p>Origin: <strong>{dashboardSummary.hashOriginCountry}</strong></p>}
                                  {dashboardSummary.hashDeliveryMethod && <p>Delivery: <strong>{dashboardSummary.hashDeliveryMethod}</strong></p>}
                                </div>
                              </article>
                            )}

                            {/* Kaspersky + Triage */}
                            {(dashboardSummary.hashKasperskyVerdict || dashboardSummary.hashTriageScore !== null) && (
                              <article data-anim="report-block" className={styles.reportCard} style={{ position: "relative" }}>
                                <HUDBrackets color="#FF4444" />
                                <h4 className={styles.reportTitle}><ShieldCheck size={14} /> AV Verdicts</h4>
                                {dashboardSummary.hashKasperskyVerdict && (
                                  <div className={styles.inlineSection}>
                                    <p className={styles.reportMiniTitle}>Kaspersky</p>
                                    <span style={{ fontFamily: "monospace", fontSize: "0.7rem", color: "#FF4444", fontWeight: 700 }}>{dashboardSummary.hashKasperskyVerdict}</span>
                                  </div>
                                )}
                                {dashboardSummary.hashTriageScore !== null && (
                                  <div className={styles.inlineSection}>
                                    <p className={styles.reportMiniTitle}>Triage Score</p>
                                    <span style={{ fontFamily: "monospace", fontSize: "0.78rem", color: dashboardSummary.hashTriageScore >= 7 ? "#FF4444" : dashboardSummary.hashTriageScore >= 4 ? "#FFB800" : "#00FF41", fontWeight: 700 }}>
                                      {dashboardSummary.hashTriageScore}/10
                                    </span>
                                  </div>
                                )}
                                {dashboardSummary.hashTriageTags.length > 0 && (
                                  <div className={styles.inlineSection}>
                                    <p className={styles.reportMiniTitle}>Triage Tags</p>
                                    <div className={styles.badgeWrap}>
                                      {dashboardSummary.hashTriageTags.map((t) => (
                                        <span key={t} className={styles.reportBadge}>{t}</span>
                                      ))}
                                    </div>
                                  </div>
                                )}
                              </article>
                            )}

                            {/* Vendor intel grid */}
                            {dashboardSummary.hashVendorIntel.length > 0 && (
                              <article data-anim="report-block" className={`${styles.reportCard}`} style={{ gridColumn: "1 / -1", position: "relative" }}>
                                <HUDBrackets color="#E85419" />
                                <h4 className={styles.reportTitle}><ScanSearch size={14} /> Vendor Intelligence ({dashboardSummary.hashVendorIntel.length} sources)</h4>
                                <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(200px, 1fr))", gap: "0.4rem" }}>
                                  {dashboardSummary.hashVendorIntel.map((v) => {
                                    const isMal = v.verdict && (v.verdict.toLowerCase().includes("malware") || v.verdict.toLowerCase().includes("trojan") || v.verdict.toLowerCase().includes("malicious") || v.verdict.toLowerCase().includes("likely"));
                                    return (
                                      <div key={v.vendor} style={{ border: `1px solid ${isMal ? "rgba(255,68,68,0.35)" : "rgba(255,255,255,0.06)"}`, background: isMal ? "rgba(255,68,68,0.05)" : "rgba(0,0,0,0.6)", padding: "0.36rem 0.48rem" }}>
                                        <p style={{ margin: 0, fontFamily: "monospace", fontSize: "0.6rem", textTransform: "uppercase", letterSpacing: "0.1em", color: "#E85419", fontWeight: 700 }}>{v.vendor}</p>
                                        {v.verdict && <p style={{ margin: "0.1rem 0 0", fontFamily: "monospace", fontSize: "0.68rem", color: isMal ? "#FF4444" : "rgba(212,212,212,0.6)", fontWeight: isMal ? 700 : 400 }}>{v.verdict}</p>}
                                        {v.malwareName && <p style={{ margin: "0.08rem 0 0", fontFamily: "monospace", fontSize: "0.62rem", color: "rgba(232,84,25,0.8)" }}>{v.malwareName}</p>}
                                        {v.score !== null && <p style={{ margin: "0.08rem 0 0", fontFamily: "monospace", fontSize: "0.6rem", color: "rgba(212,212,212,0.45)" }}>Score: {v.score}</p>}
                                        {v.tags.length > 0 && <div style={{ display: "flex", flexWrap: "wrap", gap: "0.2rem", marginTop: "0.2rem" }}>{v.tags.slice(0, 4).map((t) => <span key={t} style={{ fontFamily: "monospace", fontSize: "0.55rem", padding: "0.08rem 0.3rem", border: "1px solid rgba(255,255,255,0.1)", color: "rgba(212,212,212,0.5)", textTransform: "uppercase" }}>{t}</span>)}</div>}
                                        {v.link && <a href={v.link} target="_blank" rel="noreferrer" style={{ display: "inline-flex", alignItems: "center", gap: "0.2rem", marginTop: "0.2rem", fontFamily: "monospace", fontSize: "0.58rem", color: "#E85419", textDecoration: "none" }}><ExternalLink size={9} /> Report</a>}
                                      </div>
                                    );
                                  })}
                                </div>
                              </article>
                            )}
                          </div>
                        )}

                        {/* YARA rules */}
                        {dashboardSummary.hashYaraRules.length > 0 && (
                          <div data-anim="detail" className={styles.rowAnalyzer}>
                            <article className={`${styles.stixCard} ${styles.stixWide}`} style={{ position: "relative" }}>
                              <HUDBrackets color="#00FF41" />
                              <h3 className={styles.sectionTitle}>
                                <ScanSearch size={12} /> YARA Rule Matches ({dashboardSummary.hashYaraRules.length})
                              </h3>
                              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(280px, 1fr))", gap: "0.4rem", marginTop: "0.4rem" }}>
                                {dashboardSummary.hashYaraRules.map((yr, idx) => (
                                  <div key={`${yr.ruleName}-${idx}`} style={{ border: "1px solid rgba(0,255,65,0.2)", background: "rgba(0,255,65,0.03)", padding: "0.42rem 0.52rem" }}>
                                    <p style={{ margin: 0, fontFamily: "monospace", fontSize: "0.66rem", color: "#00FF41", fontWeight: 700, letterSpacing: "0.06em" }}>{yr.ruleName}</p>
                                    {yr.author && <p style={{ margin: "0.1rem 0 0", fontFamily: "monospace", fontSize: "0.6rem", color: "rgba(212,212,212,0.5)" }}>by {yr.author}</p>}
                                    {yr.description && <p style={{ margin: "0.1rem 0 0", fontFamily: "monospace", fontSize: "0.62rem", color: "rgba(212,212,212,0.65)", lineHeight: 1.4 }}>{truncateText(yr.description, 100)}</p>}
                                    {yr.tags.length > 0 && (
                                      <div style={{ display: "flex", flexWrap: "wrap", gap: "0.18rem", marginTop: "0.22rem" }}>
                                        {yr.tags.slice(0, 5).map((t) => (
                                          <span key={t} style={{ fontFamily: "monospace", fontSize: "0.55rem", padding: "0.06rem 0.28rem", border: "1px solid rgba(0,255,65,0.25)", background: "rgba(0,255,65,0.05)", color: "rgba(0,255,65,0.7)", textTransform: "uppercase", letterSpacing: "0.05em" }}>{t}</span>
                                        ))}
                                      </div>
                                    )}
                                  </div>
                                ))}
                              </div>
                            </article>
                          </div>
                        )}

                        {/* PE sections */}
                        {dashboardSummary.hashPeSections.length > 0 && (
                          <div data-anim="detail" className={styles.rowAnalyzer}>
                            <article className={`${styles.stixCard} ${styles.stixWide}`} style={{ position: "relative" }}>
                              <HUDBrackets color="#FFB800" />
                              <h3 className={styles.sectionTitle}>
                                <BarChart3 size={12} /> PE Sections ({dashboardSummary.hashPeSections.length})
                              </h3>
                              <div style={{ overflowX: "auto", marginTop: "0.4rem" }}>
                                <table style={{ width: "100%", borderCollapse: "collapse", fontFamily: "monospace", fontSize: "0.64rem" }}>
                                  <thead>
                                    <tr style={{ borderBottom: "1px solid rgba(255,184,0,0.25)" }}>
                                      {["Section", "Entropy", "Virt. Addr", "Virt. Size", "Raw Size"].map((h) => (
                                        <th key={h} style={{ textAlign: "left", padding: "0.2rem 0.4rem", color: "#FFB800", letterSpacing: "0.08em", textTransform: "uppercase", fontWeight: 700, fontSize: "0.58rem" }}>{h}</th>
                                      ))}
                                    </tr>
                                  </thead>
                                  <tbody>
                                    {dashboardSummary.hashPeSections.map((sec) => {
                                      const highEntropy = sec.entropy !== null && sec.entropy > 7.0;
                                      return (
                                        <tr key={sec.name} style={{ borderBottom: "1px solid rgba(255,255,255,0.04)" }}>
                                          <td style={{ padding: "0.2rem 0.4rem", color: "#E85419", fontWeight: 700 }}>{sec.name}</td>
                                          <td style={{ padding: "0.2rem 0.4rem", color: highEntropy ? "#FF4444" : "rgba(212,212,212,0.7)" }}>{sec.entropy?.toFixed(3) ?? "—"}{highEntropy && " ⚠"}</td>
                                          <td style={{ padding: "0.2rem 0.4rem", color: "rgba(212,212,212,0.5)" }}>0x{sec.virtualAddress?.toString(16).toUpperCase() ?? "—"}</td>
                                          <td style={{ padding: "0.2rem 0.4rem", color: "rgba(212,212,212,0.5)" }}>{sec.virtualSize !== null ? `${(sec.virtualSize / 1024).toFixed(1)} KB` : "—"}</td>
                                          <td style={{ padding: "0.2rem 0.4rem", color: "rgba(212,212,212,0.5)" }}>{sec.rawSize !== null ? `${(sec.rawSize / 1024).toFixed(1)} KB` : "—"}</td>
                                        </tr>
                                      );
                                    })}
                                  </tbody>
                                </table>
                              </div>
                              {dashboardSummary.hashPeImports.length > 0 && (
                                <div style={{ marginTop: "0.6rem" }}>
                                  <p className={styles.reportMiniTitle}>PE Imports ({dashboardSummary.hashPeImports.length} libraries)</p>
                                  <div className={styles.badgeWrap} style={{ marginTop: "0.24rem" }}>
                                    {dashboardSummary.hashPeImports.map((imp) => (
                                      <span key={imp.library} style={{ fontFamily: "monospace", fontSize: "0.58rem", padding: "0.1rem 0.38rem", border: "1px solid rgba(255,184,0,0.25)", background: "rgba(255,184,0,0.05)", color: "rgba(255,184,0,0.8)", textTransform: "uppercase", letterSpacing: "0.05em" }}>{imp.library} ({imp.count})</span>
                                    ))}
                                  </div>
                                </div>
                              )}
                            </article>
                          </div>
                        )}
                      </>
                    )}

                    {dashboardSummary.stixAttackPatterns.length > 0 && (
                      <div data-anim="detail" className={styles.rowAnalyzer}>
                        <article className={`${styles.stixCard} ${styles.stixWide}`}>
                          <h3 className={styles.sectionTitle}>
                            <Target size={12} /> Attack Patterns & MITRE Mapping
                          </h3>
                          <div className={styles.attackPatternGrid}>
                            {dashboardSummary.stixAttackPatterns.map((ap) => (
                              <article key={ap.id} className={styles.attackPatternCard}>
                                <div className={styles.attackPatternHead}>
                                  <span className={styles.attackPatternName}>{ap.name}</span>
                                  {ap.mitreId && <span className={styles.mitreIdBadge}>{ap.mitreId}</span>}
                                </div>
                                {ap.description && <p className={styles.attackPatternDesc}>{truncateText(ap.description, 160)}</p>}
                                <span className={styles.reportBadgeSoft}>{ap.source}</span>
                              </article>
                            ))}
                          </div>
                        </article>
                      </div>
                    )}

                    {dashboardSummary.stixInfrastructure.length > 0 && (
                      <div data-anim="detail" className={styles.investigationGrid}>
                        {dashboardSummary.stixInfrastructure.map((infra) => (
                          <article key={infra.id} data-anim="report-block" className={styles.reportCard}>
                            <h4 className={styles.reportTitle}><Database size={14} /> {infra.name}</h4>
                            {infra.description && <p className={styles.reportLead}>{infra.description}</p>}
                            <div className={styles.reportMetrics}>
                              {infra.asn !== null && <span>ASN: <strong>{infra.asn}</strong></span>}
                              {infra.network && <span>Network: <span className="font-mono">{infra.network}</span></span>}
                              <span>Source: <strong>{infra.source}</strong></span>
                            </div>
                          </article>
                        ))}
                      </div>
                    )}

                    {dashboardSummary.stixNotes.length > 0 && (
                      <div data-anim="detail" className={styles.rowAnalyzer}>
                        <article className={`${styles.stixCard} ${styles.stixWide}`}>
                          <h3 className={styles.sectionTitle}>
                            <FileText size={12} /> Analyst Notes ({dashboardSummary.stixNotes.length})
                          </h3>
                          <div className={styles.noteList}>
                            {dashboardSummary.stixNotes.map((note) => (
                              <details key={note.id} className={styles.noteCard}>
                                <summary className={styles.noteSummary}>
                                  <span>{note.abstract || "Note"}</span>
                                  <span className={styles.reportBadgeSoft}>{note.source}</span>
                                </summary>
                                <pre className={styles.noteContent}>{note.content}</pre>
                              </details>
                            ))}
                          </div>
                        </article>
                      </div>
                    )}
                  </>
                )}

                {!dashboardSummary && <article className={styles.emptyState}>No summary details available for this response.</article>}
              </div>
            )}

            {result && activeTab === "local" && (
              <div data-anim="detail" className={styles.graphWorkspace}>
                <div className={styles.graphToolbar}>
                  <h3 className={styles.sectionTitle}>
                    <Waypoints size={12} /> Local Adjacency Graph
                  </h3>
                  <div className={styles.graphStats}>
                    <span>{graphData.nodes.length} nodes</span>
                    <span>{graphData.links.length} links</span>
                    {localGraphLookup.status === "loading" && <span>local db querying</span>}
                    {localGraphLookup.status === "success" && localGraphLookup.graph && (
                      <span className={localGraphLookup.graph.nodes.length > 0 ? styles.graphSuccess : ""}>
                        local db {localGraphLookup.graph.nodes.length} nodes
                      </span>
                    )}
                    {localGraphLookup.status === "error" && <span className={styles.graphWarn}>local db unavailable</span>}
                    {graphData.truncated && <span className={styles.graphWarn}>render limit reached</span>}
                    <button
                      type="button"
                      disabled={localGraphLookup.status === "loading" || !observable.trim()}
                      onClick={() => void runLocalGraphLookup(observable.trim())}
                      style={{
                        display: "inline-flex",
                        alignItems: "center",
                        gap: "0.3rem",
                        padding: "0.2rem 0.6rem",
                        border: "1px solid rgba(67,177,255,0.4)",
                        background: localGraphLookup.status === "loading" ? "rgba(67,177,255,0.05)" : "rgba(67,177,255,0.1)",
                        color: localGraphLookup.status === "loading" ? "rgba(67,177,255,0.4)" : "#43b1ff",
                        fontFamily: "monospace",
                        fontSize: "0.68rem",
                        fontWeight: 700,
                        letterSpacing: "0.08em",
                        textTransform: "uppercase",
                        cursor: localGraphLookup.status === "loading" ? "not-allowed" : "pointer",
                        borderRadius: "4px",
                        transition: "background 0.15s, color 0.15s",
                      }}
                    >
                      {localGraphLookup.status === "loading"
                        ? <><Loader2 size={10} className="animate-spin" /> querying</>
                        : <><Database size={10} /> re-run query</>
                      }
                    </button>
                    {localGraphLookup.status === "success" && localGraphLookup.graph && localGraphLookup.graph.nodes.length > 0 && (
                      <button
                        type="button"
                        onClick={() => setShowLocalGraphModal(true)}
                        style={{
                          display: "inline-flex",
                          alignItems: "center",
                          gap: "0.3rem",
                          padding: "0.2rem 0.6rem",
                          border: "1px solid rgba(232,84,25,0.5)",
                          background: "rgba(232,84,25,0.1)",
                          color: "#E85419",
                          fontFamily: "monospace",
                          fontSize: "0.68rem",
                          fontWeight: 700,
                          letterSpacing: "0.08em",
                          textTransform: "uppercase",
                          cursor: "pointer",
                          borderRadius: "4px",
                          transition: "background 0.15s, color 0.15s",
                        }}
                      >
                        <Globe size={10} /> Open 3D Graph Explorer
                      </button>
                    )}
                  </div>
                </div>

                <div className={styles.rowAnalyzer}>
                  <article className={styles.kpiCard}>
                    <p className={styles.kpiLabel}>Local Neo4j Status</p>
                    <p className={styles.kpiValue}>{localGraphLookup.status.toUpperCase()}</p>
                    <p className={styles.kpiMeta}>{localGraphLookup.message ?? "No local message"}</p>
                  </article>
                  <article className={styles.kpiCard}>
                    <p className={styles.kpiLabel}>Root Observable</p>
                    <p className={styles.kpiValue}>{observable.trim() || "n/a"}</p>
                    <p className={styles.kpiMeta}>1 matched root node + adjacent neighborhood</p>
                  </article>
                </div>

                <div className={styles.graphMain}>
                  <div ref={graphContainerRef} className={styles.graphCanvasPanel}>
                    <ForceGraph2D
                      ref={forceGraphRef as never}
                      graphData={graphData}
                      width={graphSize.width}
                      height={graphSize.height}
                      backgroundColor="rgba(4, 10, 22, 0.95)"
                      nodeLabel={(nodeObject: unknown) => {
                        const node = nodeObject as InvestigationGraphNode;
                        return `${node.label}\n${node.path}\n${node.details}`;
                      }}
                      linkLabel={(linkObject: unknown) => (linkObject as InvestigationGraphLink).label}
                      linkColor={(linkObject: unknown) => (linkObject as InvestigationGraphLink).color ?? "rgba(124, 169, 255, 0.45)"}
                      nodeCanvasObject={(nodeObject: unknown, ctx: CanvasRenderingContext2D, globalScale: number) => {
                        const node = nodeObject as InvestigationGraphNode & { x?: number; y?: number };
                        if (node.x == null || node.y == null) return;
                        const color = pickGraphNodeColor(node.group);

                        // Fixed small dot radius
                        const R = Math.max(3.5, 5 / Math.sqrt(globalScale));

                        // Glow halo
                        const grad = ctx.createRadialGradient(node.x, node.y, R * 0.3, node.x, node.y, R * 2.2);
                        grad.addColorStop(0, color + "88");
                        grad.addColorStop(1, "transparent");
                        ctx.beginPath();
                        ctx.arc(node.x, node.y, R * 2.2, 0, 2 * Math.PI);
                        ctx.fillStyle = grad;
                        ctx.fill();

                        // Solid dot
                        ctx.beginPath();
                        ctx.arc(node.x, node.y, R, 0, 2 * Math.PI);
                        ctx.fillStyle = color;
                        ctx.fill();
                        ctx.strokeStyle = "rgba(255,255,255,0.25)";
                        ctx.lineWidth = 0.5 / globalScale;
                        ctx.stroke();

                        // Only render label when zoomed in enough (avoids clutter)
                        if (globalScale < 0.7) return;

                        const label = truncateText(node.label, 14);
                        const fontSize = Math.max(9, 9 / globalScale);
                        ctx.font = `600 ${fontSize}px Inter, system-ui, sans-serif`;
                        const textW = ctx.measureText(label).width;
                        const pad = fontSize * 0.28;
                        const lx = node.x + R + 3 / globalScale;
                        const ly = node.y;

                        ctx.fillStyle = "rgba(4,10,22,0.78)";
                        ctx.fillRect(lx - pad, ly - fontSize * 0.62, textW + pad * 2, fontSize * 1.25);

                        ctx.fillStyle = "#e2eeff";
                        ctx.textAlign = "left";
                        ctx.textBaseline = "middle";
                        ctx.fillText(label, lx, ly);
                      }}
                      nodeCanvasObjectMode={() => "replace"}
                      nodePointerAreaPaint={(nodeObject: unknown, hitColor: string, ctx: CanvasRenderingContext2D, globalScale: number) => {
                        const node = nodeObject as InvestigationGraphNode & { x?: number; y?: number };
                        if (node.x == null || node.y == null) return;
                        const scaleFactor = Math.min(2.5, 1 / globalScale);
                        const fontSize = Math.max(8, 11 * scaleFactor);
                        const padding = 6 * scaleFactor;
                        ctx.font = `600 ${fontSize}px Inter, system-ui, sans-serif`;
                        const textWidth = ctx.measureText(truncateText(node.label, 20)).width;
                        const nodeR = Math.max(textWidth / 2 + padding * 1.8, 12 * scaleFactor);
                        ctx.beginPath();
                        ctx.arc(node.x, node.y, nodeR, 0, 2 * Math.PI);
                        ctx.fillStyle = hitColor;
                        ctx.fill();
                      }}
                      enableNodeDrag={true}
                      d3AlphaDecay={0.004}
                      d3VelocityDecay={0.3}
                      linkWidth={1.2}
                      linkCurvature={0.12}
                      linkDirectionalArrowLength={4}
                      linkDirectionalArrowRelPos={1}
                      linkDirectionalParticles={1}
                      linkDirectionalParticleSpeed={0.003}
                      cooldownTicks={600}
                      onNodeClick={(nodeObject: unknown) => {
                        const node = nodeObject as InvestigationGraphNode;
                        setSelectedGraphNodeId(node.id);
                      }}
                      onNodeDragEnd={(nodeObject: unknown) => {
                        const node = nodeObject as { x?: number; y?: number; fx?: number; fy?: number };
                        node.fx = node.x;
                        node.fy = node.y;
                      }}
                      onNodeRightClick={(nodeObject: unknown) => {
                        const node = nodeObject as { fx?: number; fy?: number };
                        node.fx = undefined;
                        node.fy = undefined;
                      }}
                    />
                  </div>

                  <aside className={styles.graphInspector}>
                    <h4 className={styles.reportTitle}><ScanSearch size={13} /> Node Inspector</h4>
                    <p className={styles.graphHint}>
                      Drag nodes to move them. Right click a node to release pinning.
                    </p>

                    {localGraphLookup.message && (
                      <p className={styles.graphHint}>{localGraphLookup.message}</p>
                    )}

                    {!selectedGraphNode && (
                      <p className={styles.graphHint}>Select a node in the graph to inspect full details.</p>
                    )}

                    {selectedGraphNode && (
                      <div className={styles.graphInspectorBody}>
                        <p className={styles.graphNodeTitle}>{selectedGraphNode.label}</p>
                        <p><strong>Group:</strong> {selectedGraphNode.group}</p>
                        <p><strong>Path:</strong> <span className="font-mono">{selectedGraphNode.path}</span></p>
                        <p><strong>Details:</strong> {selectedGraphNode.details}</p>
                        <p><strong>Node ID:</strong> <span className="font-mono">{selectedGraphNode.id}</span></p>
                        {Object.keys(selectedGraphNodeProperties).length > 0 ? (
                          <div>
                            <p><strong>Properties:</strong></p>
                            <div className={styles.graphInspectorBody}>
                              {Object.entries(selectedGraphNodeProperties).map(([key, value]) => (
                                <div key={key}>
                                  <p><strong>{key}:</strong></p>
                                  <pre className={styles.rawPre}>{formatNodePropertyValue(value)}</pre>
                                </div>
                              ))}
                            </div>
                          </div>
                        ) : (
                          <p><strong>Properties:</strong> no properties available for this node.</p>
                        )}
                      </div>
                    )}
                  </aside>
                </div>

                {/* ── Cypher query panel ──────────────────────────────── */}
                <div style={{
                  marginTop: "0.75rem",
                  background: "rgba(8,16,33,0.85)",
                  border: "1px solid rgba(67,177,255,0.25)",
                  borderRadius: "0.85rem",
                  overflow: "hidden",
                  backdropFilter: "blur(10px)",
                }}>
                  <div style={{
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    padding: "0.5rem 0.9rem",
                    borderBottom: "1px solid rgba(67,177,255,0.15)",
                    background: "rgba(67,177,255,0.05)",
                    flexWrap: "wrap",
                    gap: "0.5rem",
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
                    <a
                      href="/explorer"
                      target="_blank"
                      rel="noreferrer"
                      style={{
                        display: "inline-flex",
                        alignItems: "center",
                        gap: "0.35rem",
                        padding: "0.3rem 0.75rem",
                        borderRadius: "6px",
                        border: "1px solid rgba(168,85,247,0.45)",
                        background: "rgba(168,85,247,0.12)",
                        color: "#a855f7",
                        fontSize: "0.72rem",
                        fontWeight: 700,
                        textDecoration: "none",
                        letterSpacing: "0.04em",
                      }}>
                      <ExternalLink size={11} /> Open in Neo4j Browser
                    </a>
                  </div>
                  <pre style={{
                    margin: 0,
                    padding: "0.8rem 1rem",
                    fontFamily: "'JetBrains Mono', 'Fira Code', monospace",
                    fontSize: "0.8rem",
                    lineHeight: 1.7,
                    color: "#e2e8f0",
                    overflowX: "auto",
                    background: "transparent",
                    whiteSpace: "pre",
                  }}>
                    <span style={{ color: "#43b1ff", fontWeight: 700 }}>{"MATCH"}</span>
                    {" (root)-[r*1..2]->(neighbor)\n"}
                    <span style={{ color: "#43b1ff", fontWeight: 700 }}>{"WHERE"}</span>
                    {" any(prop IN keys(root) WHERE toString(root[prop]) = "}
                    <span style={{ color: "#f59e0b" }}>{`'${observable.trim() || "<observable>"}'`}</span>
                    {")\n"}
                    <span style={{ color: "#43b1ff", fontWeight: 700 }}>{"RETURN"}</span>
                    {" root, r, neighbor\n"}
                    <span style={{ color: "#43b1ff", fontWeight: 700 }}>{"LIMIT"}</span>
                    {" "}<span style={{ color: "#f59e0b" }}>{LOCAL_GRAPH_QUERY_LIMIT}</span>
                  </pre>
                  <div style={{
                    padding: "0.4rem 1rem",
                    borderTop: "1px solid rgba(125,151,188,0.1)",
                    background: "rgba(2,6,17,0.4)",
                  }}>
                    <span style={{ fontSize: "0.68rem", color: "#9fb0c8" }}>
                      💡 Click <strong style={{ color: "#a855f7" }}>Open in Neo4j Browser</strong> to run this query interactively against the local Neo4j instance.
                    </span>
                  </div>
                </div>
              </div>
            )}

            {/* IOCGraphModal overlay — opened from local tab "Open 3D Graph Explorer" button */}
            {showLocalGraphModal && observable.trim() && (
              <IOCGraphModal
                iocValue={observable.trim()}
                onClose={() => setShowLocalGraphModal(false)}
                onInvestigate={(value) => {
                  setShowLocalGraphModal(false);
                  window.location.href = `/intelowl/analyze-${mode}?observable=${encodeURIComponent(value)}`;
                }}
              />
            )}

            {!result && !loading && !error && (
              <article className={styles.emptyState}>
                <p>
                  <AlertTriangle size={13} style={{ display: "inline", marginRight: "0.35rem", verticalAlign: "text-bottom" }} />
                  No result yet. Run an analysis from the left panel.
                </p>
              </article>
            )}
          </section>

          <section className={`${styles.panel} ${styles.historyPanel} mt-4`}>
            <div className={styles.historyHeader}>
              <h3 className={styles.sectionTitle}>
                <History size={12} /> Session Analysis History
              </h3>
              <span className={styles.sectionMuted}>{historyForCurrentMode.length}/10</span>
            </div>

            {historyForCurrentMode.length === 0 && (
              <p className={styles.sectionMuted}>No analyses saved in this session yet.</p>
            )}

            {historyForCurrentMode.length > 0 && (
              <div className={`${styles.historyList} flex overflow-x-auto p-2 gap-4`} style={{display: 'flex', flexDirection: 'row'}}>
                {historyForCurrentMode.map((entry) => (
                  <button
                    key={entry.id}
                    type="button"
                    onClick={() => loadHistoryEntry(entry)}
                    className={`${styles.historyItem} ${entry.id === selectedHistoryId ? styles.historyItemActive : ""} shrink-0 cursor-pointer`}
                    style={{minWidth: '250px'}}
                  >
                    <div className={styles.historyItemHead}>
                      <p className={styles.historyObservable}>{entry.observable}</p>
                      <span className={statusBadgeClasses(entry.status)}>{entry.status}</span>
                    </div>
                    <div className={styles.historyMeta}>
                      <span>{formatDateTime(entry.createdAt)}</span>
                      <span>Job {entry.jobId ?? "n/a"}</span>
                    </div>
                    <div className={styles.historyCounts}>
                      <span>Analyzers: {entry.analyzersTotal}</span>
                      <span>OK: {entry.analyzersSuccess}</span>
                      <span>Fail: {entry.analyzersFailed}</span>
                      <span>TLP: {entry.tlp}</span>
                    </div>
                  </button>
                ))}
              </div>
            )}
            
            {selectedHistoryEntry && (
              <article className={`${styles.historyDetailCard} mt-4`}>
                <p className={styles.reportMiniTitle}>Selected Session Run</p>
                <p><strong>Observable:</strong> <span className="font-mono">{selectedHistoryEntry.observable}</span></p>
                <p><strong>Created:</strong> {formatDateTime(selectedHistoryEntry.createdAt)}</p>
                <p><strong>Mode:</strong> {selectedHistoryEntry.mode.toUpperCase()}</p>
                <p><strong>Status:</strong> {selectedHistoryEntry.status}</p>
                <p><strong>Coverage:</strong> {selectedHistoryEntry.analyzersSuccess}/{selectedHistoryEntry.analyzersTotal}</p>
              </article>
            )}
          </section>
        </main>

        {selectedAnalyzerDetail && (
          <div
            className={styles.analyzerModalBackdrop}
            onClick={() => setSelectedAnalyzerDetail(null)}
            role="presentation"
          >
            <article
              className={styles.analyzerModal}
              onClick={(event) => event.stopPropagation()}
            >
              <header className={styles.analyzerModalHeader}>
                <div>
                  <h3 className={styles.analyzerModalTitle}>
                    <BarChart3 size={14} /> {selectedAnalyzerDetail.name}
                  </h3>
                  <p className={styles.analyzerModalSubtitle}>Executed analyzer report in full detail</p>
                </div>
                <button
                  type="button"
                  className={styles.analyzerModalClose}
                  onClick={() => setSelectedAnalyzerDetail(null)}
                  aria-label="Close analyzer detail"
                >
                  <X size={16} />
                </button>
              </header>

              <div className={styles.analyzerModalBadges}>
                <span className={statusBadgeClasses(selectedAnalyzerDetail.status)}>{selectedAnalyzerDetail.status}</span>
                <span className={styles.reportBadgeSoft}><Clock3 size={11} /> {formatSeconds(selectedAnalyzerDetail.processTime)}</span>
                <span className={styles.reportBadge}><Database size={11} /> ID {selectedAnalyzerDetail.id ?? "n/a"}</span>
                <span className={styles.reportBadgeSoft}><Activity size={11} /> {selectedAnalyzerDetail.type ?? "analyzer"}</span>
              </div>

              <div className={styles.analyzerModalBody}>
                <div className={styles.analyzerModalGrid}>
                  <article className={styles.analyzerModalCard}>
                    <h4 className={styles.reportTitle}><Clock3 size={13} /> Execution Timeline</h4>
                    <div className={styles.reportLines}>
                      <p>Started: <strong>{formatDateTime(selectedAnalyzerDetail.startTime)}</strong></p>
                      <p>Finished: <strong>{formatDateTime(selectedAnalyzerDetail.endTime)}</strong></p>
                      <p>Duration: <strong>{formatSeconds(selectedAnalyzerDetail.processTime)}</strong></p>
                    </div>
                  </article>

                  <article className={styles.analyzerModalCard}>
                    <h4 className={styles.reportTitle}><Info size={13} /> Analyzer Metadata</h4>
                    <div className={styles.reportLines}>
                      <p>Name: <strong>{selectedAnalyzerDetail.name}</strong></p>
                      <p>Type: <strong>{selectedAnalyzerDetail.type ?? "n/a"}</strong></p>
                      <p>Status: <strong>{selectedAnalyzerDetail.status}</strong></p>
                      <p>Description: {selectedAnalyzerDetail.description ?? "No description provided."}</p>
                    </div>
                  </article>
                </div>

                <details className={styles.analyzerDetailBlock} open>
                  <summary className={styles.analyzerDetailSummary}><FileText size={13} /> Parameters</summary>
                  <div className={styles.analyzerPrettyReport}>
                    {selectedAnalyzerDetail.parameters
                      ? renderAnalyzerReportValue(selectedAnalyzerDetail.parameters)
                      : <p className={styles.sectionMuted}>No parameters for this analyzer run.</p>}
                  </div>
                </details>

                <details className={styles.analyzerDetailBlock} open>
                  <summary className={styles.analyzerDetailSummary}><ScanSearch size={13} /> Report Output</summary>
                  <div className={styles.analyzerPrettyReport}>
                    {renderAnalyzerReportValue(selectedAnalyzerDetail.report)}
                  </div>
                </details>

                <details className={styles.analyzerDetailBlock}>
                  <summary className={styles.analyzerDetailSummary}><Database size={13} /> Data Model</summary>
                  <div className={styles.analyzerPrettyReport}>
                    {selectedAnalyzerDetail.dataModel
                      ? renderAnalyzerReportValue(selectedAnalyzerDetail.dataModel)
                      : <p className={styles.sectionMuted}>No data_model payload returned by this analyzer.</p>}
                  </div>
                </details>

                <details className={styles.analyzerDetailBlock} open={selectedAnalyzerDetail.errors.length > 0}>
                  <summary className={styles.analyzerDetailSummary}><AlertTriangle size={13} /> Errors ({selectedAnalyzerDetail.errors.length})</summary>
                  {selectedAnalyzerDetail.errors.length === 0 ? (
                    <p className={styles.sectionMuted}>No analyzer errors were returned.</p>
                  ) : (
                    <div className={styles.analyzerErrorList}>
                      {selectedAnalyzerDetail.errors.map((errorItem, index) => (
                        <p key={`${selectedAnalyzerDetail.name}-error-${index}`} className={styles.analyzerErrorLine}>{errorItem}</p>
                      ))}
                    </div>
                  )}
                </details>

                <details className={styles.analyzerDetailBlock}>
                  <summary className={styles.analyzerDetailSummary}><FileText size={13} /> Raw Analyzer Payload (Full)</summary>
                  <pre className={styles.analyzerJsonPre}>{stringifyForDisplay(selectedAnalyzerDetail.raw)}</pre>
                </details>
              </div>
            </article>
          </div>
        )}

        {lightboxUrl && (
          <div
            className={styles.lightboxBackdrop}
            onClick={closeLightbox}
            role="dialog"
            aria-modal="true"
            aria-label="Screenshot lightbox"
          >
            <button
              type="button"
              className={styles.lightboxClose}
              onClick={closeLightbox}
              aria-label="Close lightbox"
            >
              <X size={20} />
            </button>
            <img
              src={lightboxUrl}
              alt="Urlscan evidence full size"
              className={styles.lightboxImg}
              onClick={(e) => e.stopPropagation()}
            />
          </div>
        )}
      </div>
    </div>
  );
}
