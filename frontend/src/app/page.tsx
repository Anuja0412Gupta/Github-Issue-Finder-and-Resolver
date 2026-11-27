"use client";

import { useState } from "react";
import { SubmitForm } from "../components/ui/SubmitForm";
import { RunList } from "../components/ui/RunList";
import { RunDetail } from "../components/ui/RunDetail";

export default function HomePage() {
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);
  const [refreshTrigger, setRefreshTrigger] = useState(0);

  const handleRunCreated = (runId: string) => {
    setSelectedRunId(runId);
    setRefreshTrigger((n) => n + 1);
  };

  return (
    <div className="space-y-8">
      {/* Hero */}
      <div className="text-center space-y-3">
        <h1 className="text-4xl font-bold text-slate-900">
          Multi-Agent GitHub Bug Fixer
        </h1>
        <p className="text-slate-500 max-w-2xl mx-auto">
          Submit a GitHub issue. Five specialized AI agents investigate the bug, write a regression
          test, propose a fix, and independently verify it — with a full trace and diff report.
        </p>
        <div className="flex justify-center gap-2 flex-wrap text-xs text-slate-500">
          {["Python", "JavaScript/TS", "Go", "Rust"].map((lang) => (
            <span
              key={lang}
              className="bg-green-100 text-green-700 px-2 py-0.5 rounded-full"
            >
              ✓ {lang}
            </span>
          ))}
          <span className="bg-yellow-100 text-yellow-700 px-2 py-0.5 rounded-full">
            ⚠ Java (experimental)
          </span>
        </div>
      </div>

      {/* Submit form */}
      <SubmitForm onRunCreated={handleRunCreated} />

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Run list */}
        <div className="lg:col-span-1">
          <RunList
            selectedRunId={selectedRunId}
            onSelect={setSelectedRunId}
            refreshTrigger={refreshTrigger}
          />
        </div>

        {/* Run detail */}
        <div className="lg:col-span-2">
          {selectedRunId ? (
            <RunDetail runId={selectedRunId} />
          ) : (
            <div className="bg-white rounded-xl border border-slate-200 p-10 text-center text-slate-400">
              Select a run to see details
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
