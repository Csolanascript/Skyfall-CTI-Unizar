import { Suspense } from "react";
import ObservableAnalyzerPage from "@/components/intelowl/ObservableAnalyzerPage";

export default function AnalyzeIpPage() {
  return (
    <Suspense fallback={<div className="p-8 text-center text-cyber-muted animate-pulse">Loading Analyzer...</div>}>
      <ObservableAnalyzerPage
        mode="ip"
        title="IntelOwl IP Analyzer"
        subtitle="Launch enrichment jobs for IPv4/IPv6 observables and receive STIX-ready output."
        placeholder="185.91.127.81"
      />
    </Suspense>
  );
}
