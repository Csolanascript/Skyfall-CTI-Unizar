import { Suspense } from "react";
import ObservableAnalyzerPage from "@/components/intelowl/ObservableAnalyzerPage";

export default function AnalyzeHashPage() {
  return (
    <Suspense fallback={<div className="p-8 text-center text-cyber-muted animate-pulse">Loading Analyzer...</div>}>
      <ObservableAnalyzerPage
        mode="hash"
        title="IntelOwl Hash Analyzer"
        subtitle="Submit file hashes to IntelOwl and inspect verdicts plus generated STIX bundle."
        placeholder="44d88612fea8a8f36de82e1278abb02f"
      />
    </Suspense>
  );
}
