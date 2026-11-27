"use client";

import { useEffect, useState } from "react";
import { listRuns, RunSummary } from "../../lib/api";
import { StatusBadge } from "./StatusBadge";

interface Props {
  selectedRunId: string | null;
  onSelect: (runId: string) => void;
  refreshTrigger: number;
}

export function RunList({ selectedRunId, onSelect, refreshTrigger }: Props) {
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [loading, setLoading] = useState(true);

  const fetchRuns = async () => {
    try {
      const data = await listRuns();
      setRuns(data);
    } catch {
      // fail silently
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchRuns();
    const interval = setInterval(fetchRuns, 5000);
    return () => clearInterval(interval);
  }, [refreshTrigger]);

  return (
    <div className="bg-white rounded-xl border border-slate-200 shadow-sm">
      <div className="px-4 py-3 border-b border-slate-100 flex items-center justify-between">
        <h3 className="font-semibold text-slate-800 text-sm">Recent Runs</h3>
        <button onClick={fetchRuns} className="text-xs text-blue-600 hover:underline">
          Refresh
        </button>
      </div>
      <div className="divide-y divide-slate-100 max-h-[500px] overflow-y-auto">
        {loading && (
          <div className="p-4 text-sm text-slate-400 text-center">Loading…</div>
        )}
        {!loading && runs.length === 0 && (
          <div className="p-4 text-sm text-slate-400 text-center">No runs yet</div>
        )}
        {runs.map((run) => (
          <button
            key={run.run_id}
            onClick={() => onSelect(run.run_id)}
            className={`w-full text-left px-4 py-3 hover:bg-slate-50 transition-colors ${
              selectedRunId === run.run_id ? "bg-blue-50 border-l-2 border-blue-500" : ""
            }`}
          >
            <div className="flex items-center justify-between gap-2">
              <div className="min-w-0">
                <div className="text-xs font-medium text-slate-700 truncate">
                  {run.repo_url.replace("https://github.com/", "")} #{run.issue_number}
                </div>
                <div className="text-xs text-slate-400 mt-0.5">
                  {new Date(run.created_at).toLocaleString()}
                </div>
              </div>
              <StatusBadge status={run.status} />
            </div>
          </button>
        ))}
      </div>
    </div>
  );
}
