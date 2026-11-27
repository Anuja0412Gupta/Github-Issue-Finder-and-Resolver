interface Props {
  status: string;
}

const STATUS_STYLES: Record<string, string> = {
  queued: "bg-slate-100 text-slate-600",
  running: "bg-blue-100 text-blue-700 animate-pulse",
  resolved: "bg-green-100 text-green-700",
  unresolved: "bg-orange-100 text-orange-700",
  unverified: "bg-yellow-100 text-yellow-700",
  unsupported: "bg-slate-100 text-slate-500",
  failed: "bg-red-100 text-red-700",
  cancelled: "bg-slate-100 text-slate-500",
};

const STATUS_LABELS: Record<string, string> = {
  queued: "⏳ Queued",
  running: "⚙️ Running",
  resolved: "✅ Resolved",
  unresolved: "❌ Unresolved",
  unverified: "⚠️ Unverified",
  unsupported: "🚫 Unsupported",
  failed: "💥 Failed",
  cancelled: "🛑 Cancelled",
};

export function StatusBadge({ status }: Props) {
  const style = STATUS_STYLES[status] || "bg-slate-100 text-slate-600";
  const label = STATUS_LABELS[status] || status;
  return (
    <span className={`inline-flex items-center px-2 py-0.5 rounded-full text-xs font-medium ${style}`}>
      {label}
    </span>
  );
}
