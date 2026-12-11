import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { Link, Navigate, NavLink, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { api, setToken, token } from "./api";
import { useAppearance } from "./appearance";
import { AtlasMark, Icon } from "./scene";
import type { IconName } from "./scene";
import {
  ActivityPage,
  ComputePage,
  HostingPage,
  NetworkPage,
  NodePage,
  NodesPage,
  OverviewPage,
  ScientificPage,
  ServicesPage,
  SettingsPage,
  StoragePage,
  TerminalPage,
} from "./views";

const APPS: { to: string; name: string; icon: IconName }[] = [
  { to: "/nodes", name: "Nodes", icon: "nodes" },
  { to: "/network", name: "Network", icon: "network" },
  { to: "/hosting", name: "Hosting", icon: "hosting" },
  { to: "/services", name: "Services", icon: "services" },
  { to: "/storage", name: "Storage", icon: "storage" },
  { to: "/scientific", name: "Scientific", icon: "scientific" },
  { to: "/compute", name: "Compute", icon: "compute" },
  { to: "/terminal", name: "Terminal", icon: "terminal" },
  { to: "/activity", name: "Activity", icon: "activity" },
  { to: "/settings", name: "Settings", icon: "settings" },
];

export function App() {
  const [signedIn, setSignedIn] = useState(Boolean(token()));
  const [signingOut, setSigningOut] = useState(false);
  const { wallpaper, selectWallpaper, customs, addCustomWallpapers, removeCustomWallpaper, accent } = useAppearance();
  const location = useLocation();

  if (!signedIn) return <Login onSuccess={() => setSignedIn(true)} />;

  const current = location.pathname === "/"
    ? "Overview"
    : APPS.find((app) => location.pathname.startsWith(app.to))?.name ?? "ATLAS";

  async function signOut() {
    setSigningOut(true);
    try {
      await api("/api/v1/auth/logout", { method: "POST" });
    } finally {
      setToken("");
      setSignedIn(false);
      setSigningOut(false);
    }
  }

  return (
    <div className="world">
      <div className="ambient" aria-hidden="true"><i /><i /><i /></div>
      <div className="app-shell">
        <aside className="sidebar">
          <Link to="/" className="sidebar-brand" aria-label="ATLAS Control overview"><AtlasMark /></Link>
          <p className="nav-label">Control plane</p>
          <nav className="primary-nav" aria-label="Primary navigation">
            <NavLink to="/" end><Icon name="overview" /><span>Overview</span></NavLink>
            {APPS.map((app) => (
              <NavLink key={app.to} to={app.to}><Icon name={app.icon} /><span>{app.name}</span></NavLink>
            ))}
          </nav>
          <footer className="sidebar-footer">
            <span className="private-label"><i aria-hidden="true" />Private session</span>
            <button type="button" className="sign-out" aria-label={signingOut ? "Signing out" : "Sign out"} disabled={signingOut} onClick={() => { void signOut(); }}>
              <Icon name="logout" /><span>{signingOut ? "Signing out…" : "Sign out"}</span>
            </button>
          </footer>
        </aside>

        <div className="workspace">
          <header className="workspace-bar">
            <div className="breadcrumb"><Link to="/">ATLAS</Link><span aria-hidden="true">/</span><strong>{current}</strong></div>
            <div className="session-meta"><span>Nine-node cluster</span><Clock /></div>
          </header>
          <Routes>
            <Route path="/" element={<OverviewPage />} />
            <Route path="/nodes" element={<NodesPage />} />
            <Route path="/nodes/:name" element={<NodePage />} />
            <Route path="/network" element={<NetworkPage />} />
            <Route path="/hosting" element={<HostingPage />} />
            <Route path="/services" element={<ServicesPage />} />
            <Route path="/storage" element={<StoragePage />} />
            <Route path="/scientific" element={<ScientificPage />} />
            <Route path="/compute" element={<ComputePage />} />
            <Route path="/terminal" element={<TerminalPage />} />
            <Route path="/activity" element={<ActivityPage />} />
            <Route path="/settings" element={<SettingsPage wallpaper={wallpaper} onWallpaperChange={selectWallpaper} customs={customs} onAddCustomWallpapers={(files) => { void addCustomWallpapers(files); }} onRemoveCustomWallpaper={removeCustomWallpaper} accent={accent} />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </div>
      </div>
    </div>
  );
}

function Clock() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const id = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(id);
  }, []);
  return <time dateTime={now.toISOString()}>{now.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</time>;
}

function Login({ onSuccess }: { onSuccess: () => void }) {
  const navigate = useNavigate();
  const [username, setUsername] = useState("jason");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    setPending(true);
    try {
      const body = await api<{ token: string }>("/api/v1/auth/login", {
        method: "POST",
        body: JSON.stringify({ username, password }),
      });
      setToken(body.token);
      onSuccess();
      navigate("/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign-in failed");
    } finally {
      setPending(false);
    }
  }

  return (
    <div className="world login-world">
      <div className="ambient" aria-hidden="true"><i /><i /><i /></div>
      <main className="login">
        <section className="login-intro">
          <AtlasMark />
          <div>
            <p className="eyebrow">Private infrastructure</p>
            <h1>Your cluster.<br /> Ready for work.</h1>
            <p>Telemetry, scientific observations, and AI-assisted compute across nine machines.</p>
          </div>
          <span className="login-footnote">Authenticated access · Local control plane</span>
        </section>
        <section className="login-card" aria-labelledby="login-title">
          <div className="login-card-heading"><span className="login-symbol"><Icon name="arrow" /></span><p className="eyebrow">Welcome back</p><h2 id="login-title">Sign in to ATLAS</h2><p>Use your control-plane administrator credentials.</p></div>
          <form onSubmit={submit}>
            <label htmlFor="login-username">Name</label>
            <input id="login-username" value={username} onChange={(event) => setUsername(event.target.value)} autoComplete="username" required autoFocus />
            <label htmlFor="login-password">Password</label>
            <input id="login-password" type="password" value={password} onChange={(event) => setPassword(event.target.value)} autoComplete="current-password" required />
            {error ? <p className="inline-error" role="alert">{error}</p> : null}
            <button type="submit" disabled={pending}>{pending ? <><span className="button-spinner" aria-hidden="true" />Signing in…</> : <>Continue <Icon name="arrow" /></>}</button>
          </form>
        </section>
      </main>
    </div>
  );
}
