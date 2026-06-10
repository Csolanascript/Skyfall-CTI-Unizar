import { Suspense } from "react";
import ObservableAnalyzerPage from "@/components/intelowl/ObservableAnalyzerPage";

export default function AnalyzeDomainPage() {
  return (
    <Suspense fallback={<div className="p-8 text-center text-cyber-muted animate-pulse">Loading Analyzer...</div>}>
      <ObservableAnalyzerPage
        mode="domain"
        title="IntelOwl Domain Analyzer"
        subtitle="Launch enrichment jobs for Domain observables and receive STIX-ready output."
        placeholder="example.com"
      />
    </Suspense>
  );
}
