import type { ReactNode } from "react";

export function World({ children }: { children: ReactNode }) {
  return <div className="world"><div className="ambient" aria-hidden="true"><i /><i /><i /></div>{children}</div>;
}

export function GlassLogo() {
  return (
    <svg className="glass-logo" viewBox="0 0 40 40" aria-hidden="true">
      <defs><linearGradient id="atlas-mark-gradient" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" style={{ stopColor: "var(--mint)" }} stopOpacity=".55" /><stop offset="55%" style={{ stopColor: "var(--mint)" }} /><stop offset="100%" style={{ stopColor: "var(--mint)" }} stopOpacity=".75" /></linearGradient></defs>
      <path d="M20 3.5 34.5 11.8v16.4L20 36.5 5.5 28.2V11.8Z" fill="none" stroke="url(#atlas-mark-gradient)" strokeWidth="1.5" />
      <path d="m20 9 9.8 5.6L20 20.2l-9.8-5.6Z" fill="url(#atlas-mark-gradient)" />
      <path d="M10.2 17.8 20 23.4v8.2l-9.8-5.6Z" style={{ fill: "var(--mint)" }} fillOpacity=".48" />
      <path d="m29.8 17.8-9.8 5.6v8.2l9.8-5.6Z" style={{ fill: "var(--mint)" }} fillOpacity=".28" />
    </svg>
  );
}

export function AtlasMark() {
  return (
    <div className="mark-lockup">
      <GlassLogo />
      <div><p className="mark">ATLAS</p><span>CONTROL</span></div>
    </div>
  );
}

export type IconName = "overview" | "nodes" | "network" | "hosting" | "services" | "storage" | "scientific" | "compute" | "terminal" | "activity" | "settings" | "logout" | "arrow";

export function Icon({ name }: { name: IconName }) {
  const paths: Record<IconName, ReactNode> = {
    overview: <><rect x="3" y="3" width="7" height="7" rx="2" /><rect x="14" y="3" width="7" height="7" rx="2" /><rect x="3" y="14" width="7" height="7" rx="2" /><rect x="14" y="14" width="7" height="7" rx="2" /></>,
    nodes: <><rect x="3" y="3" width="18" height="6" rx="2" /><rect x="3" y="15" width="18" height="6" rx="2" /><path d="M7 6h.01M7 18h.01M11 6h6M11 18h6" /></>,
    network: <><circle cx="12" cy="5" r="2.5" /><circle cx="5" cy="19" r="2.5" /><circle cx="19" cy="19" r="2.5" /><path d="m10.8 7.2-4.6 9.4M13.2 7.2l4.6 9.4M7.5 19h9" /></>,
    hosting: <><circle cx="12" cy="12" r="9" /><path d="M3 12h18M12 3c3 3.4 3 14.6 0 18M12 3c-3 3.4-3 14.6 0 18" /></>,
    services: <><path d="M8 3H5a2 2 0 0 0-2 2v3M16 3h3a2 2 0 0 1 2 2v3M8 21H5a2 2 0 0 1-2-2v-3M16 21h3a2 2 0 0 0 2-2v-3" /><circle cx="12" cy="12" r="3" /></>,
    storage: <><ellipse cx="12" cy="5" rx="8" ry="3" /><path d="M4 5v7c0 1.7 3.6 3 8 3s8-1.3 8-3V5M4 12v7c0 1.7 3.6 3 8 3s8-1.3 8-3v-7" /></>,
    scientific: <><path d="m9 3 6 18M5 7l14 10M3 15c4-6 14-6 18 0M6 21h12" /><circle cx="12" cy="12" r="2" /></>,
    compute: <><rect x="5" y="5" width="14" height="14" rx="3" /><path d="M9 1v4M15 1v4M9 19v4M15 19v4M1 9h4M1 15h4M19 9h4M19 15h4M10 9l4 3-4 3Z" /></>,
    terminal: <><rect x="3" y="4" width="18" height="16" rx="3" /><path d="m7 9 3 3-3 3M13 15h4" /></>,
    activity: <><path d="M3 12h4l2.5-7 5 14 2.5-7h4" /></>,
    settings: <><circle cx="12" cy="12" r="3" /><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1-2.8 2.8-.1-.1a1.7 1.7 0 0 0-1.9-.3 1.7 1.7 0 0 0-1 1.6v.2h-4V21a1.7 1.7 0 0 0-1-1.6 1.7 1.7 0 0 0-1.9.3l-.1.1L4.2 17l.1-.1a1.7 1.7 0 0 0 .3-1.9A1.7 1.7 0 0 0 3 14H2.8v-4H3a1.7 1.7 0 0 0 1.6-1 1.7 1.7 0 0 0-.3-1.9L4.2 7 7 4.2l.1.1a1.7 1.7 0 0 0 1.9.3A1.7 1.7 0 0 0 10 3v-.2h4V3a1.7 1.7 0 0 0 1 1.6 1.7 1.7 0 0 0 1.9-.3l.1-.1L19.8 7l-.1.1a1.7 1.7 0 0 0-.3 1.9 1.7 1.7 0 0 0 1.6 1h.2v4H21a1.7 1.7 0 0 0-1.6 1Z" /></>,
    logout: <><path d="M10 4H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h5M14 8l4 4-4 4M8 12h10" /></>,
    arrow: <><path d="M5 12h14M14 7l5 5-5 5" /></>,
  };
  return <svg className="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths[name]}</svg>;
}
