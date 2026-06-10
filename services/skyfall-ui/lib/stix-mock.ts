import { StixGraphData, StixNode, StixNodeType } from "@/lib/stix-types";

const TYPES: StixNodeType[] = [
  "malware",
  "indicator",
  "intrusion-set",
  "campaign",
  "tool",
  "attack-pattern",
  "infrastructure",
  "identity",
];

const RELS = ["uses", "indicates", "attributed-to", "related-to", "targets", "drops"];

function pick<T>(list: T[], index: number): T {
  return list[index % list.length];
}

function mkNode(index: number): StixNode {
  const t = pick(TYPES, index);
  const id = `${t}--${(index + 1).toString().padStart(4, "0")}`;
  return {
    id,
    type: t,
    name: `${t.toUpperCase()}-${index + 1}`,
    confidence: (index * 7) % 100,
    created: "2026-01-01T00:00:00.000Z",
    modified: "2026-04-01T00:00:00.000Z",
    created_by_ref: "identity--skyfall-core",
    labels: [t, "cti", index % 2 ? "live-feed" : "historic"],
    first_seen: "2026-03-01T08:00:00.000Z",
    last_seen: "2026-04-17T09:30:00.000Z",
    intelowl: {
      score: (index * 13) % 100,
      verdict: index % 5 === 0 ? "malicious" : index % 3 === 0 ? "suspicious" : "benign",
      tags: ["ioc", "auto-enriched"],
      providers: ["VirusTotal", "AbuseIPDB", "GreyNoise"],
    },
    raw: {
      id,
      type: t,
      spec_version: "2.1",
      pattern: t === "indicator" ? "[ipv4-addr:value = '185.91.127.81']" : undefined,
      x_skyfall_source: index % 2 ? "telegram" : "dumps",
    },
  };
}

export function generateMockStixGraph(total = 2200): StixGraphData {
  const nodes = Array.from({ length: total }, (_, i) => mkNode(i));
  const links: StixGraphData["links"] = [];

  for (let i = 0; i < total; i += 1) {
    const fanout = 2 + (i % 3);
    for (let f = 1; f <= fanout; f += 1) {
      const target = (i + f * 13) % total;
      if (target !== i) {
        links.push({
          source: nodes[i].id,
          target: nodes[target].id,
          relationship_type: pick(RELS, i + f),
        });
      }
    }
  }

  return { nodes, links };
}
