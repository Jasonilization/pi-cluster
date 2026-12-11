export type NodeRow = {
  name: string;
  letter: string;
  role: string;
  plane: string;
  boot: string;
  serial: string | null;
  mac: string | null;
  status: "online" | "offline";
  last_seen: string | null;
  hostname: string | null;
  model: string | null;
  os: string | null;
  cpu_percent: number | null;
  memory_used: number | null;
  memory_total: number | null;
  temperature_c: number | null;
  uptime_seconds: number | null;
  disks: { mount: string; used: number; total: number }[];
  net: { name: string; rx_bytes: number; tx_bytes: number }[];
  services?: { name: string; status: string }[];
};

export type Activity = { at: string; actor: string; action: string; detail: string };

export type Overview = {
  nodes_total: number;
  online: number;
  offline: number;
  cpu_percent: number | null;
  memory_used: number | null;
  memory_total: number | null;
  network_bps: number | null;
  jobs_active: number;
  apps: number;
  notices: { level: string; text: string }[];
  activity: Activity[];
  nodes: NodeRow[];
};

export function token(): string {
  return sessionStorage.getItem("atlas.token") || "";
}

export function setToken(value: string): void {
  if (value) sessionStorage.setItem("atlas.token", value);
  else sessionStorage.removeItem("atlas.token");
}

export class ApiError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const current = token();
  if (current) headers.set("Authorization", `Bearer ${current}`);
  if (init.body) headers.set("Content-Type", "application/json");
  const response = await fetch(path, { ...init, headers });
  if (response.status === 401 && !path.endsWith("/auth/login")) {
    setToken("");
    window.location.assign("/");
  }
  if (!response.ok) {
    let message = response.statusText;
    try {
      const body = await response.json();
      message = typeof body.detail === "string" ? body.detail : message;
    } catch {
      message = response.statusText;
    }
    throw new ApiError(message, response.status);
  }
  return response.json() as Promise<T>;
}

export function bytes(value: number | null | undefined): string {
  if (value == null) return "—";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let size = value;
  let index = 0;
  while (size >= 1024 && index < units.length - 1) {
    size /= 1024;
    index += 1;
  }
  const digits = index === 0 ? 0 : 1;
  return `${size.toFixed(digits)} ${units[index]}`;
}

export function percent(value: number | null | undefined): string {
  return value == null ? "—" : `${value.toFixed(1)}%`;
}

export function rate(value: number | null | undefined): string {
  return value == null ? "—" : `${bytes(value)}/s`;
}

export function when(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString(undefined, { hour: "2-digit", minute: "2-digit", month: "short", day: "numeric" });
}
