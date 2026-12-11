import type { ReactNode } from "react";

export function PageHeader({
  eyebrow,
  title,
  description,
  aside,
  watermark,
}: {
  eyebrow: string;
  title: string;
  description: string;
  aside?: ReactNode;
  watermark?: string;
}) {
  return (
    <header className={`page-header${watermark ? " node-page-header" : ""}`} data-letter={watermark}>
      <div>
        <p className="eyebrow">{eyebrow}</p>
        <h1>{title}</h1>
        <p className="page-description">{description}</p>
      </div>
      {aside ? <div className="page-header-aside">{aside}</div> : null}
    </header>
  );
}

export function PanelHeader({
  title,
  description,
  action,
}: {
  title: string;
  description?: string;
  action?: ReactNode;
}) {
  return (
    <header className="panel-header">
      <div>
        <h2>{title}</h2>
        {description ? <p>{description}</p> : null}
      </div>
      {action ? <div className="panel-action">{action}</div> : null}
    </header>
  );
}

export function StatusBadge({ status, label }: { status: string; label?: string }) {
  const normalized = status.toLowerCase();
  const tone = ["online", "live", "ready", "completed", "active", "running", "playing", "detecting"].includes(normalized)
    ? "positive"
    : normalized === "offline" || normalized === "failed" || normalized === "error"
      ? "negative"
      : "neutral";
  return (
    <span className={`status-badge ${tone}`}>
      <i aria-hidden="true" />
      {label || status}
    </span>
  );
}

export function MetricCard({
  label,
  value,
  detail,
  tone = "mint",
}: {
  label: string;
  value: string;
  detail: string;
  tone?: "mint" | "blue" | "violet" | "amber";
}) {
  return (
    <article className={`metric-card ${tone}`}>
      <div className="metric-orbit" aria-hidden="true" />
      <p>{label}</p>
      <strong>{value}</strong>
      <span>{detail}</span>
    </article>
  );
}

export function Meter({ value, label }: { value: number | null; label: string }) {
  if (value == null || !Number.isFinite(value)) return <span className="muted">—</span>;
  const bounded = Math.min(100, Math.max(0, value));
  return (
    <div className="meter" aria-label={`${label}: ${bounded.toFixed(1)}%`}>
      <div className="meter-value"><span>{bounded.toFixed(1)}%</span></div>
      <div className="meter-track" aria-hidden="true"><i style={{ width: `${bounded}%` }} /></div>
    </div>
  );
}

export function LoadingState({ label = "Loading live data" }: { label?: string }) {
  return (
    <div className="loading-state" role="status">
      <span className="loading-symbol" aria-hidden="true"><i /><i /><i /></span>
      <div><strong>{label}</strong><p>Waiting for the control plane to respond.</p></div>
    </div>
  );
}

export function ErrorState({ message }: { message: string }) {
  return <p className="error-state" role="alert"><strong>Couldn’t load this view.</strong>{message}</p>;
}

export function EmptyState({ children }: { children: ReactNode }) {
  return <p className="empty-state">{children}</p>;
}
