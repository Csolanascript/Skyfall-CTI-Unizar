"use client";

import type { ReactNode } from "react";
import { AlertTriangle, FileJson, Info, ShieldCheck } from "lucide-react";

import type { StixNode } from "@/lib/stix-types";

interface IntelligenceSidebarProps {
  node: StixNode | null;
  open: boolean;
  onClose: () => void;
}

function SectionTitle({ icon, title }: { icon: ReactNode; title: string }) {
  return (
    <h3 className="mb-2 flex items-center gap-2 text-sm font-semibold text-cyber-text">
      {icon}
      {title}
    </h3>
  );
}

export default function IntelligenceSidebar({ node, open, onClose }: IntelligenceSidebarProps) {
  return (
    <aside
      className={`glass-panel fixed right-0 top-0 z-30 h-full w-full max-w-md border-l border-cyber-border p-4 shadow-glass transition-transform duration-200 md:p-5 ${
        open ? "translate-x-0" : "translate-x-full"
      }`}
      aria-label="Intelligence sidebar"
    >
      <div className="mb-4 flex items-center justify-between">
        <p className="text-xs uppercase tracking-[0.2em] text-cyber-muted">Node Intelligence</p>
        <button
          type="button"
          onClick={onClose}
          className="rounded-md border border-cyber-border px-2 py-1 text-xs text-cyber-muted hover:text-cyber-text"
        >
          Close
        </button>
      </div>

      {!node ? (
        <div className="rounded-lg border border-dashed border-cyber-border p-4 text-sm text-cyber-muted">
          Select a node to inspect STIX metadata and IntelOwl enrichment.
        </div>
      ) : (
        <div className="space-y-4 overflow-y-auto pb-6">
          <div className="rounded-lg border border-cyber-border bg-cyber-panelSoft/60 p-3">
            <SectionTitle icon={<Info size={15} />} title="General Info" />
            <dl className="space-y-1 text-sm">
              <div>
                <dt className="text-cyber-muted">Name</dt>
                <dd className="font-medium text-cyber-text">{node.name}</dd>
              </div>
              <div>
                <dt className="text-cyber-muted">Type</dt>
                <dd className="font-mono text-cyber-blue">{node.type}</dd>
              </div>
              <div>
                <dt className="text-cyber-muted">ID</dt>
                <dd className="break-all font-mono text-xs text-cyber-text">{node.id}</dd>
              </div>
            </dl>
          </div>

          <div className="rounded-lg border border-cyber-border bg-cyber-panelSoft/60 p-3">
            <SectionTitle icon={<ShieldCheck size={15} />} title="STIX Properties" />
            <ul className="space-y-1 text-sm">
              <li>Created By: <span className="font-mono text-cyber-muted">{node.created_by_ref}</span></li>
              <li>Confidence: <span className="font-semibold">{node.confidence}</span></li>
              <li>Created: <span className="font-mono text-xs">{node.created}</span></li>
              <li>Modified: <span className="font-mono text-xs">{node.modified}</span></li>
              <li>Labels: <span className="text-cyber-muted">{node.labels.join(", ")}</span></li>
            </ul>
          </div>

          <div className="rounded-lg border border-cyber-border bg-cyber-panelSoft/60 p-3">
            <SectionTitle icon={<AlertTriangle size={15} />} title="IntelOwl Enrichment" />
            <ul className="space-y-1 text-sm">
              <li>Verdict: <span className="font-semibold">{node.intelowl?.verdict || "n/a"}</span></li>
              <li>Score: <span className="font-semibold">{node.intelowl?.score ?? "n/a"}</span></li>
              <li>Providers: <span className="text-cyber-muted">{node.intelowl?.providers.join(", ") || "n/a"}</span></li>
            </ul>
          </div>

          <div className="rounded-lg border border-cyber-border bg-cyber-panelSoft/60 p-3">
            <SectionTitle icon={<FileJson size={15} />} title="JSON Raw View" />
            <pre className="max-h-56 overflow-auto rounded-md bg-black/30 p-2 text-xs text-cyber-muted">
              {JSON.stringify(node.raw, null, 2)}
            </pre>
          </div>
        </div>
      )}
    </aside>
  );
}
