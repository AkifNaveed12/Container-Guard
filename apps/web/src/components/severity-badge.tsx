import { AlertCircle, AlertTriangle, CheckCircle2, Info, ShieldAlert } from "lucide-react";

import { cn } from "@/lib/utils";

export type SeverityLevel = "critical" | "high" | "medium" | "low" | "info";

const SEVERITY_META: Record<
  SeverityLevel,
  { label: string; className: string; Icon: typeof ShieldAlert }
> = {
  critical: {
    label: "CRITICAL",
    className: "border-critical/40 bg-critical/15 text-critical",
    Icon: ShieldAlert,
  },
  high: {
    label: "HIGH",
    className: "border-high/40 bg-high/15 text-high",
    Icon: AlertTriangle,
  },
  medium: {
    label: "MEDIUM",
    className: "border-medium/40 bg-medium/15 text-medium",
    Icon: AlertCircle,
  },
  low: {
    label: "LOW",
    className: "border-low/40 bg-low/15 text-low",
    Icon: Info,
  },
  info: {
    label: "INFO",
    className: "border-healthy/40 bg-healthy/15 text-healthy",
    Icon: CheckCircle2,
  },
};

export function SeverityBadge({ severity }: { severity: SeverityLevel }) {
  const { label, className, Icon } = SEVERITY_META[severity];
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded border px-2 py-0.5 font-mono text-xs font-semibold tracking-wide",
        className,
      )}
    >
      <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      <span>{label}</span>
    </span>
  );
}
