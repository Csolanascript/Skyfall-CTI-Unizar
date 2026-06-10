"use client";

import { Suspense } from "react";
import { useSearchParams, useRouter } from "next/navigation";
import IOCGraphModal from "@/components/explore/IOCGraphModal";
import EntityGraphModal, { type EntityType } from "@/components/explore/EntityGraphModal";

function GraphView() {
  const params = useSearchParams();
  const router = useRouter();

  const type  = params.get("type") ?? "";
  const value = params.get("value") ?? "";
  const from  = params.get("from") ?? "ioc";

  const goBack = () => {
    const tabParam = from === "mitre" ? "mitre" : from === "cve" ? "cve" : "ioc";
    router.push(`/explore?tab=${tabParam}`);
  };

  if (type === "ioc" && value) {
    return (
      <IOCGraphModal
        iocValue={value}
        onClose={goBack}
        onInvestigate={(ip) =>
          router.push(`/intelowl/analyze-ip?observable=${encodeURIComponent(ip)}`)
        }
      />
    );
  }

  if ((type === "campaign" || type === "group" || type === "technique" || type === "malware" || type === "vulnerability") && value) {
    return (
      <EntityGraphModal
        entityType={type as EntityType}
        entityName={value}
        onClose={goBack}
      />
    );
  }

  return (
    <div style={{
      height: "100vh", display: "flex", alignItems: "center",
      justifyContent: "center",
      color: "rgba(232,84,25,0.6)", fontFamily: "monospace", fontSize: 11,
      letterSpacing: "0.2em",
    }}>
      INVALID_PARAMS
    </div>
  );
}

export default function GraphPage() {
  return (
    <Suspense>
      <GraphView />
    </Suspense>
  );
}
