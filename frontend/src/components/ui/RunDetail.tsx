"use client";

import { useEffect, useState } from "react";
import { getRun, cancelRun, RunDetail as RunDetailType } from "../../lib/api";
import { StatusBadge } from "./StatusBadge";

interface Props {
  runId: string;
}

export function RunDetail({ runId }: Props) {
  const [run, setRun] = useState<RunDetailType | null>(null);
  const [loading, setLoading] = useState(true);
  const [activeTab, setActiveTab] = useState<"overview" | "patch" | "test" | "trace">("overview");

  const fetchRun = async () => {
    try {
      const data = await getRun(runId);
      setRun(data);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    let active = true;
    setLoading(true);
    let timer: ReturnType<typeof setInterval> | null = null;

    const load = async () => {
      try {
        const data = await getRun(runId);
        if (!active) return;
        setRun(data);
        if (!["queued", "running"].includes(data.status) && timer) {
          clearInterval(timer);
          timer = null;
        }
      } finally {
        if (active) setLoading(false);
      }
    };

    load();
    timer = setInterval(load, 3000);
    return () => {
      active = false;
      if (timer) clearInterval(timer);
    };
  }, [runId]);

  if (loading) return <div className="bg-white rounded-xl border border-slate-200 p-10 text-center text-slate-400">Loading…</div>;
  if (!run) return null;

  const tabs = [
    { id: "overview", label: "Overview" },
    { id: "patch", label: "Patch" },
    { id: "test", label: "Regression Test" },
    { id: "trace", label: "Agent Trace" },
  ] as const;

  return (
    <div className="bg-white rounded-xl border border-slate-200 shadow-sm">
      {/* Header */}
      <div className="px-6 py-4 border-b border-slate-100 flex items-start justify-between gap-3">
        <div>
          <div className="font-semibold text-slate-900">
            {run.repo_url.replace("https://github.com/", "")} #{run.issue_number}
          </div>
          <div className="text-xs text-slate-400 mt-0.5">
            Run ID: {run.run_id.slice(0, 8)}…
          </div>
        </div>
        <div className="flex items-center gap-2">
          <StatusBadge status={run.status} />
          {["queued", "running"].includes(run.status) && (
            <button
              onClick={() => cancelRun(runId).then(fetchRun)}
              className="text-xs text-red-600 hover:underline"
            >
              Cancel
            </button>
          )}
        </div>
      </div>

      {/* Tabs */}
      <div className="flex border-b border-slate-100 px-6 gap-4">
        {tabs.map((tab) => (
          <button
            key={tab.id}
            onClick={() => setActiveTab(tab.id)}
            className={`py-3 text-sm border-b-2 transition-colors ${
              activeTab === tab.id
                ? "border-blue-500 text-blue-600 font-medium"
                : "border-transparent text-slate-500 hover:text-slate-700"
            }`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {/* Tab content */}
      <div className="p-6">
        {activeTab === "overview" && (
          <div className="space-y-4 text-sm">
            <Row label="Status" value={<StatusBadge status={run.status} />} />
            {run.detected_language && <Row label="Language" value={run.detected_language} />}
            {run.support_level && <Row label="Support" value={run.support_level} />}
            {run.pinned_commit && <Row label="Commit" value={<code className="text-xs bg-slate-100 px-1 rounded">{run.pinned_commit.slice(0, 8)}</code>} />}
            {run.runtime_seconds && <Row label="Runtime" value={`${run.runtime_seconds.toFixed(1)}s`} />}
            {run.estimated_cost_usd !== undefined && run.estimated_cost_usd !== null && (
              <Row label="Est. Cost" value={`$${run.estimated_cost_usd.toFixed(4)}`} />
            )}
            {run.stop_reason && <Row label="Stop Reason" value={run.stop_reason} />}
            {run.verifier_feedback && (
              <div>
                <div className="text-xs font-medium text-slate-500 mb-1">Verifier Feedback</div>
                <div className="bg-slate-50 rounded-lg p-3 text-slate-700">{run.verifier_feedback}</div>
              </div>
            )}
          </div>
        )}

        {activeTab === "patch" && (
          <div>
            {run.patch ? (
              <>
                <div className="flex justify-between items-center mb-3">
                  <span className="text-sm font-medium text-slate-700">Generated Patch</span>
                  <button
                    onClick={() => {
                      const blob = new Blob([run.patch!], { type: "text/plain" });
                      const a = document.createElement("a");
                      a.href = URL.createObjectURL(blob);
                      a.download = `issue-${run.issue_number}.patch`;
                      a.click();
                    }}
                    className="text-xs text-blue-600 hover:underline"
                  >
                    Download .patch
                  </button>
                </div>
                <pre className="code-block text-xs overflow-auto max-h-96">
                  {run.patch.split("\n").map((line, i) => (
                    <span
                      key={i}
                      className={
                        line.startsWith("+") && !line.startsWith("+++")
                          ? "diff-add block"
                          : line.startsWith("-") && !line.startsWith("---")
                          ? "diff-remove block"
                          : ""
                      }
                    >
                      {line}{"\n"}
                    </span>
                  ))}
                </pre>
                <div className="mt-4 p-3 bg-amber-50 border border-amber-200 rounded-lg text-xs text-amber-800">
                  ⚠️ <strong>Human review required</strong> before applying this patch or creating a pull request.
                </div>
              </>
            ) : (
              <div className="text-slate-400 text-sm">No patch generated yet.</div>
            )}
          </div>
        )}

        {activeTab === "test" && (
          <div>
            {run.regression_test ? (
              <pre className="code-block text-xs overflow-auto max-h-96">{run.regression_test}</pre>
            ) : (
              <div className="text-slate-400 text-sm">No regression test generated yet.</div>
            )}
          </div>
        )}

        {activeTab === "trace" && (
          <div>
            {run.agent_events && run.agent_events.length > 0 ? (
              <div className="space-y-2">
                {run.agent_events.map((ev, i) => (
                  <div key={i} className="flex gap-3 text-xs">
                    <span className="text-slate-400 w-20 shrink-0">{ev.agent}</span>
                    <span className="text-slate-600">{ev.message}</span>
                  </div>
                ))}
              </div>
            ) : (
              <div className="text-slate-400 text-sm">No agent events recorded yet.</div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

function Row({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="flex items-start gap-4">
      <span className="w-28 text-slate-500 shrink-0">{label}</span>
      <span className="text-slate-800">{value}</span>
    </div>
  );
}
