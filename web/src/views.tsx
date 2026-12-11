import { useEffect, useMemo, useState } from "react";
import type { FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { Activity, NodeRow, Overview, api, bytes, percent, rate, token, when } from "./api";
import { MY_WALLPAPERS, NONE_WALLPAPER, WALLPAPERS } from "./appearance";
import type { Wallpaper } from "./appearance";
import { TelemetryChart, archivedNetworkSamples } from "./charts";
import type { TelemetrySample } from "./charts";
import { ActivitySummaryPanel, RadioStormPanel } from "./operations";
import { Topology } from "./topology";
import { EmptyState, ErrorState, LoadingState, Meter, MetricCard, PageHeader, PanelHeader, StatusBadge } from "./ui";
import { usePoll } from "./usePoll";
import { WorkRequestPanel } from "./work";

function formatUptime(seconds: number): string {
  const days = Math.floor(seconds / 86400);
  const hours = Math.floor((seconds % 86400) / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  return days ? `${days}d ${hours}h` : hours ? `${hours}h ${minutes}m` : `${minutes}m`;
}

function Notices({ notices }: { notices: { level: string; text: string }[] }) {
  return <>{notices.map((notice) => <p className={`notice ${notice.level}`} key={notice.text}><span aria-hidden="true">i</span>{notice.text}</p>)}</>;
}

export function OverviewPage() {
  const { data, error, loading } = usePoll<Overview>("/api/v1/overview");
  if (!data) return <main className="page">{loading ? <LoadingState label="Loading cluster telemetry" /> : <ErrorState message={error} />}</main>;
  const memoryPercent = data.memory_used != null && data.memory_total ? (data.memory_used / data.memory_total) * 100 : null;
  return (
    <main className="page overview-page">
      <PageHeader
        eyebrow="Cluster / Live overview"
        title="Cluster overview"
        description="Telemetry, work, and scientific observations across your nine-node private cluster."
        aside={<StatusBadge status={data.online ? "online" : "offline"} label={`${data.online} / ${data.nodes_total} reporting`} />}
      />
      <Notices notices={data.notices} />
      {error ? <p className="inline-error" role="alert">Showing the last successful response. {error}</p> : null}
      <section className="metrics-grid" aria-label="Cluster totals">
        <MetricCard label="Average CPU" value={percent(data.cpu_percent)} detail="Across fresh reports only" tone="mint" />
        <MetricCard label="Memory in use" value={bytes(data.memory_used)} detail={memoryPercent == null ? "No current memory report" : `${memoryPercent.toFixed(1)}% of ${bytes(data.memory_total)}`} tone="blue" />
        <MetricCard label="Network throughput" value={rate(data.network_bps)} detail="Counter deltas from live agents" tone="violet" />
        <MetricCard label="Active work" value={String(data.jobs_active)} detail={data.jobs_active ? "Queued or running job records" : "No queued or running jobs"} tone="amber" />
      </section>
      <WorkRequestPanel />
      <section className="panel topology-panel">
        <PanelHeader title="Nine-node topology" description="Hover or focus a node to inspect it. Open it for historical telemetry and inventory." action={<span className="panel-kicker">INVENTORY / REPORTED STATE</span>} />
        <Topology nodes={data.nodes} />
      </section>
      <div className="overview-columns">
        <ActivitySummaryPanel />
        <section className="panel">
          <PanelHeader title="Recent activity" description="The most recent persisted control-plane records." action={<Link className="text-link" to="/activity">View all <span aria-hidden="true">→</span></Link>} />
          <ActivityTable events={data.activity.slice(0, 6)} compact />
        </section>
      </div>
      <RadioStormPanel />
    </main>
  );
}

export function NodesPage() {
  const { data, error, loading } = usePoll<{ nodes: NodeRow[] }>("/api/v1/nodes");
  const [query, setQuery] = useState("");
  const nodes = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return (data?.nodes || []).filter((node) => `${node.name} ${node.role} ${node.status}`.toLowerCase().includes(needle));
  }, [data, query]);
  return (
    <main className="page">
      <PageHeader eyebrow="Infrastructure / Nodes" title="Cluster nodes" description="Inspect inventory, current telemetry, and node assignments." aside={<label className="search-field"><span className="sr-only">Filter nodes</span><input type="search" placeholder="Filter name, role, status" value={query} onChange={(event) => setQuery(event.target.value)} /></label>} />
      {loading && !data ? <LoadingState label="Loading node inventory" /> : error && !data ? <ErrorState message={error} /> : (
        <section className="panel table-panel">
          <PanelHeader title="Node inventory" description={`${nodes.length} of ${data?.nodes.length || 0} nodes shown`} />
          <div className="table-scroll"><table>
            <thead><tr><th>Node</th><th>Role</th><th>Status</th><th>CPU</th><th>Memory</th><th>Last report</th><th><span className="sr-only">Open</span></th></tr></thead>
            <tbody>{nodes.map((node) => (
              <tr key={node.name}>
                <td><Link className="node-link" to={`/nodes/${node.name}`}><span>{node.letter}</span><strong>{node.name}</strong></Link></td>
                <td>{node.role}</td><td><StatusBadge status={node.status} /></td><td>{percent(node.cpu_percent)}</td>
                <td>{node.memory_total == null ? "—" : `${bytes(node.memory_used)} / ${bytes(node.memory_total)}`}</td>
                <td>{when(node.last_seen)}</td><td><Link className="row-arrow" to={`/nodes/${node.name}`} aria-label={`Open ${node.name}`}>→</Link></td>
              </tr>
            ))}</tbody>
          </table></div>
          {!nodes.length ? <EmptyState>No nodes match this filter.</EmptyState> : null}
        </section>
      )}
    </main>
  );
}

type NodeDetail = { node: NodeRow; samples: TelemetrySample[]; rate_bps: number | null };

export function NodePage() {
  const { name = "" } = useParams();
  const { data, error, loading } = usePoll<NodeDetail>(`/api/v1/nodes/${encodeURIComponent(name)}`);
  const networkSamples = useMemo(() => archivedNetworkSamples(data?.samples || []), [data]);
  if (!data) return <main className="page">{loading ? <LoadingState label={`Loading ${name}`} /> : <ErrorState message={error} />}</main>;
  const { node, samples } = data;
  const memoryPercent = (sample: TelemetrySample) => sample.memory_used != null && sample.memory_total ? (sample.memory_used / sample.memory_total) * 100 : null;
  return (
    <main className="page node-page">
      <PageHeader eyebrow={`Node / ${node.letter}`} title={node.name} description={node.role} aside={<StatusBadge status={node.status} />} watermark={node.letter} />
      {node.status === "offline" ? <Notices notices={[{ level: "info", text: "No fresh agent report. Historical samples remain visible below; current readings and throughput are withheld." }]} /> : null}
      <section className="node-facts">
        <article><span>CPU</span><strong>{percent(node.cpu_percent)}</strong><small>Current report</small></article>
        <article><span>Temperature</span><strong>{node.temperature_c == null ? "—" : `${node.temperature_c.toFixed(1)}°C`}</strong><small>Uncalibrated board sensor</small></article>
        <article><span>Memory</span><strong>{bytes(node.memory_used)}</strong><small>of {bytes(node.memory_total)}</small></article>
        <article><span>Throughput</span><strong>{rate(data.rate_bps)}</strong><small>Latest counter delta</small></article>
        <article><span>Uptime</span><strong>{node.uptime_seconds == null ? "—" : formatUptime(node.uptime_seconds)}</strong><small>Reported by the node</small></article>
      </section>
      <section className="charts-grid">
        <TelemetryChart title="CPU utilization" description="Processor busy percentage" samples={samples} value={(sample) => sample.cpu_percent ?? null} kind="percent" color="var(--mint)" fixedDomain={[0, 100]} emptyMessage="Two agent reports are needed to draw CPU history." />
        <TelemetryChart title="Memory utilization" description="Used memory as a share of reported total" samples={samples} value={memoryPercent} kind="percent" color="#80bfff" fixedDomain={[0, 100]} emptyMessage="Two memory reports are needed to draw history." />
        <TelemetryChart title="Board temperature" description="Thermal sensor readings; not room temperature" samples={samples} value={(sample) => sample.temperature_c ?? null} kind="temperature" color="#c2a5ff" includeZero emptyMessage="Two temperature reports are needed to draw history." />
        <TelemetryChart title="Network throughput" description="Combined receive and transmit counter delta" samples={networkSamples} value={(sample) => sample.network_bps ?? null} kind="rate" color="#f2bd72" includeZero emptyMessage="Two compatible network counter reports are needed." />
      </section>
      <div className="detail-columns">
        <section className="panel">
          <PanelHeader title="Reported storage" description="Only mounts returned by the current agent report." />
          {node.disks.length ? <div className="disk-list">{node.disks.map((disk) => <div key={disk.mount}><div><strong>{disk.mount}</strong><span>{bytes(disk.used)} of {bytes(disk.total)}</span></div><Meter value={disk.total ? (disk.used / disk.total) * 100 : null} label={`${disk.mount} used`} /></div>)}</div> : <EmptyState>No current disk report.</EmptyState>}
          <PanelHeader title="Services in the agent report" />
          {node.services?.length ? <div className="service-pills">{node.services.map((service) => <span key={service.name}>{service.name}<StatusBadge status={service.status} /></span>)}</div> : <EmptyState>No current service report.</EmptyState>}
        </section>
        <section className="panel">
          <PanelHeader title="Written inventory" description="Identity and planned assignment are not proof of reachability." />
          <dl className="inventory"><div><dt>Boot plane</dt><dd>{node.plane}</dd></div><div><dt>Boot method</dt><dd>{node.boot}</dd></div><div><dt>Serial</dt><dd>{node.serial || "Not recorded"}</dd></div><div><dt>MAC</dt><dd>{node.mac || "Not recorded"}</dd></div><div><dt>Reported model</dt><dd>{node.model || "—"}</dd></div><div><dt>Reported OS</dt><dd>{node.os || "—"}</dd></div><div><dt>Reported hostname</dt><dd>{node.hostname || "—"}</dd></div></dl>
        </section>
      </div>
    </main>
  );
}

export function NetworkPage() {
  const { data, error, loading } = usePoll<{ sweep: { at: string; note: string }; dns: Record<string, string>; throughput_bps: number | null; tunnel: string; public: string[]; nodes: NodeRow[] }>("/api/v1/network");
  if (!data) return <main className="page">{loading ? <LoadingState label="Loading network records" /> : <ErrorState message={error} />}</main>;
  return <main className="page"><PageHeader eyebrow="Infrastructure / Network" title="Network" description="DNS ownership, node interfaces, throughput, and external access." aside={<StatusBadge status="neutral" label={`Throughput ${rate(data.throughput_bps)}`} />} />
    <div className="detail-columns"><section className="panel"><PanelHeader title="Discovery record" description="Historical sweep, not a current reachability claim." /><dl className="inventory"><div><dt>Last sweep</dt><dd>{when(data.sweep.at)}</dd></div><div><dt>Result</dt><dd>{data.sweep.note}</dd></div><div><dt>Outbound tunnel</dt><dd>{data.tunnel}</dd></div><div><dt>Public hostnames</dt><dd>{data.public.length ? data.public.join(", ") : "None"}</dd></div></dl></section>
    <section className="panel"><PanelHeader title="DNS ownership" description="The router keeps DHCP; resolvers stay on separate nodes." /><dl className="inventory">{Object.entries(data.dns).map(([key, value]) => <div key={key}><dt>{key.replaceAll("_", " ")}</dt><dd>{value}</dd></div>)}</dl></section></div>
    <section className="panel table-panel"><PanelHeader title="Interfaces from fresh reports" /><div className="table-scroll"><table><thead><tr><th>Node</th><th>Status</th><th>MAC on record</th><th>Reported interfaces</th></tr></thead><tbody>{data.nodes.map((node) => <tr key={node.name}><td><Link className="text-link" to={`/nodes/${node.name}`}>{node.name}</Link></td><td><StatusBadge status={node.status} /></td><td>{node.mac || "Not recorded"}</td><td>{node.net.length ? node.net.map((item) => item.name).join(", ") : "—"}</td></tr>)}</tbody></table></div></section>
  </main>;
}

export function HostingPage() {
  const { data, error, loading } = usePoll<{ apps: []; create: string; domain: string | null; reason: string }>("/api/v1/hosting");
  if (!data) return <main className="page">{loading ? <LoadingState label="Loading hosting state" /> : <ErrorState message={error} />}</main>;
  return <main className="page"><PageHeader eyebrow="Platform / Hosting" title="Application hosting" description="Manage deployed applications, domains, and ingress. Deployment is not enabled yet." /><section className="panel empty-panel"><span className="empty-illustration" aria-hidden="true">◇</span><PanelHeader title="No deployed applications" description={data.reason} /><dl className="inventory"><div><dt>Configured domain</dt><dd>{data.domain || "Not set"}</dd></div><div><dt>Application records</dt><dd>{data.apps.length}</dd></div></dl><button type="button" disabled={data.create !== "ready"} title={data.reason}>Create application</button><p className="control-explanation">This control unlocks only after a real deployment backend and health checks exist.</p></section></main>;
}

type Service = { name: string; title: string; node: string; port: number | null; purpose: string; status: string };
export function ServicesPage() {
  const { data, error, loading } = usePoll<{ services: Service[] }>("/api/v1/services");
  return <main className="page"><PageHeader eyebrow="Operations / Services" title="Services" description="Scientific capture, DNS, storage, and dashboard services across the cluster." />{loading && !data ? <LoadingState /> : error && !data ? <ErrorState message={error} /> : <section className="panel table-panel"><div className="table-scroll"><table><thead><tr><th>Service</th><th>Node</th><th>Port</th><th>Status</th><th>Action</th></tr></thead><tbody>{(data?.services || []).map((service) => <tr key={service.name}><td><strong>{service.title}</strong><small className="table-description">{service.purpose}</small></td><td><Link className="text-link" to={`/nodes/${service.node}`}>{service.node}</Link></td><td>{service.port ?? "—"}</td><td><StatusBadge status={service.status} /></td><td><button className="secondary small" type="button" disabled title="Phase 4. Restart is not available yet.">Restart unavailable</button></td></tr>)}</tbody></table></div></section>}</main>;
}

export function StoragePage() {
  const { data, error, loading } = usePoll<{ disks: { mount: string; used: number; total: number }[]; shares: { name: string; path: string; status: string }[]; backup: { last_success: string | null; status: string }; alpha: NodeRow }>("/api/v1/storage");
  if (!data) return <main className="page">{loading ? <LoadingState label="Loading storage reports" /> : <ErrorState message={error} />}</main>;
  return <main className="page"><PageHeader eyebrow="Infrastructure / Storage" title="Storage" description="SSD system state, HDD bulk data, shares, and backup status." aside={<StatusBadge status={data.alpha.status} label={`Alpha ${data.alpha.status}`} />} />
    <div className="storage-contract"><article><span>01 / STATE</span><h2>128GB SSD</h2><p><code>/</code> <code>/nfs</code> <code>/tftpboot</code></p><small>Target layout; attachment and health are not inferred.</small></article><article><span>02 / BULK</span><h2>250GB HDD</h2><p><code>/srv/nas</code></p><small>Samba, photos, footage, and Orbit archive only.</small></article><article><span>03 / RECOVERY</span><h2>Separate device</h2><p>{data.backup.status}</p><small>Last verified restore: {when(data.backup.last_success)}</small></article></div>
    <section className="panel"><PanelHeader title="Alpha disk report" description="Only current mount readings are shown." />{data.disks.length ? <div className="disk-list large">{data.disks.map((disk) => <div key={disk.mount}><div><strong>{disk.mount}</strong><span>{bytes(disk.used)} used of {bytes(disk.total)}</span></div><Meter value={disk.total ? (disk.used / disk.total) * 100 : null} label={`${disk.mount} used`} /></div>)}</div> : <EmptyState>No current disk report from alpha.</EmptyState>}</section>
    <section className="panel table-panel"><PanelHeader title="Shares" /><div className="table-scroll"><table><thead><tr><th>Share</th><th>Path</th><th>Status</th></tr></thead><tbody>{data.shares.map((share) => <tr key={share.name}><td>{share.name}</td><td><code>{share.path}</code></td><td><StatusBadge status={share.status} /></td></tr>)}</tbody></table></div></section>
  </main>;
}

type Orbit = { available: boolean; path: string | null; passes: { id: number; name: string; aos: string; los: string; max_el: number; status: string }[]; observations: { id: number; name: string | null; kind: string; started_at: string; status: string; image_url: string | null }[]; cameras: { node: string; camera: string; taken_at: string; image_url?: string | null }[]; timelapses?: { name: string; url: string }[] };
export function ScientificPage() {
  const { data, error, loading } = usePoll<Orbit>("/api/v1/scientific");
  if (!data) return <main className="page">{loading ? <LoadingState label="Loading the Orbit archive" /> : <ErrorState message={error} />}</main>;
  return <main className="page"><PageHeader eyebrow="Orbit / Scientific record" title="Scientific observations" description="Satellite products, camera stills, timelapses, and receive-only RF events." aside={<StatusBadge status={data.available ? "ready" : "unreported"} label={data.available ? "Archive readable" : "No archive database"} />} />
    <Notices notices={[{ level: "info", text: data.available ? `Reading the local Orbit record at ${data.path}.` : "No Orbit database is available on this machine. No captures are implied." }]} />
    <RadioStormPanel />
    <section className="panel table-panel"><PanelHeader title="Satellite passes" description="Scheduled, missed, failed, and completed records are not interchangeable." />{data.passes.length ? <div className="table-scroll"><table><thead><tr><th>Satellite</th><th>AOS</th><th>LOS</th><th>Max elevation</th><th>Status</th></tr></thead><tbody>{data.passes.map((pass) => <tr key={pass.id}><td>{pass.name}</td><td>{when(pass.aos)}</td><td>{when(pass.los)}</td><td>{Number(pass.max_el).toFixed(1)}°</td><td><StatusBadge status={pass.status} /></td></tr>)}</tbody></table></div> : <EmptyState>No passes in the archive.</EmptyState>}</section>
    <section className="panel"><PanelHeader title="Observation products" description="Previews are separate from the original scientific product." />{data.observations.length ? <div className="observation-grid">{data.observations.map((observation) => <article key={observation.id}>{observation.image_url ? <AuthedMedia url={observation.image_url} kind="image" alt={`Stored preview for ${observation.name || observation.kind}`} /> : <div className="media-empty">No decoded image stored</div>}<div><strong>{observation.name || observation.kind}</strong><StatusBadge status={observation.status} /><time>{when(observation.started_at)}</time></div></article>)}</div> : <EmptyState>No observations in the archive.</EmptyState>}</section>
    <div className="detail-columns"><section className="panel"><PanelHeader title="Camera rows" />{data.cameras.length ? <div className="camera-list">{data.cameras.map((row) => <div key={`${row.node}-${row.camera}-${row.taken_at}`}><span><strong>{row.node}</strong><small>{row.camera}</small></span><time>{when(row.taken_at)}</time><span>{row.image_url ? "File recorded" : "No file"}</span></div>)}</div> : <EmptyState>No camera rows in the archive.</EmptyState>}</section><section className="panel"><PanelHeader title="Timelapses" description="Encoded clips appear only after zeta writes them." />{data.timelapses?.length ? <div className="clip-list">{data.timelapses.map((clip) => <AuthedMedia key={clip.name} url={clip.url} kind="video" alt={clip.name} />)}</div> : <EmptyState>No encoded timelapse is stored.</EmptyState>}</section></div>
  </main>;
}

function AuthedMedia({ url, kind, alt }: { url: string; kind: "image" | "video"; alt: string }) {
  const [src, setSrc] = useState("");
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let dead = false;
    let objectUrl = "";
    setSrc(""); setFailed(false);
    fetch(url, { headers: { Authorization: `Bearer ${token()}` } })
      .then((response) => response.ok ? response.blob() : Promise.reject(new Error("Media file unavailable")))
      .then((blob) => { objectUrl = URL.createObjectURL(blob); if (!dead) setSrc(objectUrl); })
      .catch(() => { if (!dead) setFailed(true); });
    return () => { dead = true; if (objectUrl) URL.revokeObjectURL(objectUrl); };
  }, [url]);
  if (failed) return <div className="media-empty" role="alert">The recorded media file could not be loaded.</div>;
  if (!src) return <div className="media-empty" role="status">Loading stored media…</div>;
  return kind === "video" ? <video src={src} controls aria-label={alt} /> : <img src={src} alt={alt} loading="lazy" />;
}

type Job = { id: string; name: string; status: string; owner: string; memory_mb: number; timeout_seconds: number; worker: string | null; created_at: string; plan_id: string | null };
export function ComputePage() {
  const jobs = usePoll<{ jobs: Job[] }>("/api/v1/jobs");
  const workers = usePoll<{ workers: { name: string; status: string }[] }>("/api/v1/workers");
  const [name, setName] = useState("note");
  const [script, setScript] = useState("print(1)\nresult = '1'\n");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [pending, setPending] = useState(false);
  const [output, setOutput] = useState("");

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError(""); setNotice(""); setPending(true);
    try {
      await api("/api/v1/jobs", { method: "POST", body: JSON.stringify({ name, runtime: "python", script, memory_mb: 256, timeout_seconds: 30 }) });
      setNotice("Job queued for pi-iota.");
      jobs.refresh();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Submit failed");
    } finally {
      setPending(false);
    }
  }

  const workerList = workers.data?.workers || [];
  return (
    <main className="page">
      <PageHeader
        eyebrow="Platform / Compute"
        title="Compute jobs"
        description="Generate a work plan or submit Python directly. The enabled pi-iota worker runs one resource-limited job at a time."
        aside={<StatusBadge status={workerList.length ? "online" : "offline"} label={workerList.length ? `${workerList.length} worker online` : "No workers online"} />}
      />
      <WorkRequestPanel onQueued={jobs.refresh} />
      <div className="compute-layout">
        <section className="panel">
          <PanelHeader title="Direct Python job" description="Submit reviewed Python with a 256 MiB memory limit and 30-second timeout." />
          <form className="job-form" onSubmit={submit}>
            <label htmlFor="job-name">Job name<input id="job-name" required maxLength={80} value={name} onChange={(event) => setName(event.target.value)} /></label>
            <label htmlFor="job-script">Python source<textarea id="job-script" required maxLength={32768} spellCheck={false} value={script} onChange={(event) => setScript(event.target.value)} /></label>
            <div className="job-limits"><span>Memory <strong>256 MiB</strong></span><span>Timeout <strong>30 seconds</strong></span></div>
            {error ? <p className="inline-error" role="alert">{error}</p> : null}
            {notice ? <p className="success-note" role="status">{notice}</p> : null}
            <button type="submit" disabled={pending}>{pending ? "Queueing…" : "Queue job"}</button>
          </form>
        </section>
        <section className="panel">
          <PanelHeader title="Job records" description="Queue state, worker assignment, logs, and results." />
          {jobs.loading && !jobs.data ? <LoadingState label="Loading jobs" /> : jobs.error && !jobs.data ? <ErrorState message={jobs.error} /> : jobs.data?.jobs.length ? (
            <div className="job-list">{jobs.data.jobs.map((job) => (
              <article key={job.id}>
                <header><div><strong>{job.name}</strong><code>{job.id}</code></div><StatusBadge status={job.status} /></header>
                <p>{job.owner} · {job.memory_mb} MiB · {job.timeout_seconds}s · {job.worker || "No worker assigned"}{job.plan_id ? ` · Plan ${job.plan_id}` : ""}</p>
                <div className="button-row">
                  {job.status === "queued" ? <button className="secondary small" type="button" onClick={() => { void api(`/api/v1/jobs/${job.id}/cancel`, { method: "POST" }).then(() => jobs.refresh()).catch((reason) => setError(reason instanceof Error ? reason.message : "Cancel failed")); }}>Cancel</button> : null}
                  <button className="quiet small" type="button" onClick={() => { void api<{ lines: string[]; worker: string | null }>(`/api/v1/jobs/${job.id}/logs`).then((body) => setOutput(body.lines.length ? body.lines.join("\n") : "No log lines have been reported.")).catch((reason) => setError(reason instanceof Error ? reason.message : "Log request failed")); }}>Logs</button>
                  <button className="quiet small" type="button" onClick={() => { void api<{ ready: boolean; result: string | null }>(`/api/v1/jobs/${job.id}/results`).then((body) => setOutput(body.ready && body.result != null ? body.result : "No result is available.")).catch((reason) => setError(reason instanceof Error ? reason.message : "Result request failed")); }}>Result</button>
                </div>
              </article>
            ))}</div>
          ) : <EmptyState>The queue is empty.</EmptyState>}
          {output ? <pre className="job-logs">{output}</pre> : null}
        </section>
      </div>
    </main>
  );
}

export function TerminalPage() {
  const { data, error, loading } = usePoll<{ execute: string; reason: string }>("/api/v1/terminal");
  return <main className="page"><PageHeader eyebrow="Operations / Terminal" title="Remote operations" description="Allowlisted node operations and audit records. Remote commands are not enabled." />{loading && !data ? <LoadingState /> : error && !data ? <ErrorState message={error} /> : <section className="panel empty-panel"><span className="empty-illustration" aria-hidden="true">›_</span><PanelHeader title="Remote commands are refused" description={data?.reason} /><label htmlFor="disabled-command">Command<input id="disabled-command" disabled placeholder="No command interface is available" /></label><button type="button" disabled title={data?.reason || "Unavailable"}>Run unavailable</button></section>}</main>;
}

export function ActivityPage() {
  const { data, error, loading } = usePoll<{ events: Activity[] }>("/api/v1/activity");
  return <main className="page"><PageHeader eyebrow="Operations / Activity" title="Activity" description="Authentication, jobs, agent reports, plans, and receiver requests." /><ActivitySummaryPanel />{loading && !data ? <LoadingState label="Loading activity" /> : error && !data ? <ErrorState message={error} /> : <section className="panel table-panel"><PanelHeader title="Control-plane events" /><ActivityTable events={data?.events || []} /></section>}</main>;
}

function ActivityTable({ events, compact = false }: { events: Activity[]; compact?: boolean }) {
  if (!events.length) return <EmptyState>No activity has been recorded yet.</EmptyState>;
  if (compact) return <div className="activity-list">{events.map((event) => <article key={`${event.at}-${event.action}-${event.detail}`}><i aria-hidden="true" /><div><strong>{event.action}</strong><p>{event.detail}</p><span>{event.actor} · <time>{when(event.at)}</time></span></div></article>)}</div>;
  return <div className="table-scroll"><table><thead><tr><th>When</th><th>Actor</th><th>Action</th><th>Detail</th></tr></thead><tbody>{events.map((event) => <tr key={`${event.at}-${event.action}-${event.detail}`}><td>{when(event.at)}</td><td>{event.actor}</td><td>{event.action}</td><td>{event.detail}</td></tr>)}</tbody></table></div>;
}

export function SettingsPage({ wallpaper, onWallpaperChange, customs, onAddCustomWallpapers, onRemoveCustomWallpaper, accent }: { wallpaper: Wallpaper; onWallpaperChange: (id: string) => void; customs: Wallpaper[]; onAddCustomWallpapers: (files: FileList | File[]) => void; onRemoveCustomWallpaper: (id: string) => void; accent: string }) {
  const { data, error, loading } = usePoll<Record<string, string | null>>("/api/v1/settings");
  const [missingThumbs, setMissingThumbs] = useState<ReadonlySet<string>>(new Set());
  const visibleMine = MY_WALLPAPERS.filter((option) => !missingThumbs.has(option.id));

  function renderOption(option: Wallpaper) {
    return (
      <button
        type="button"
        className={`wallpaper-option${option.id === wallpaper.id ? " selected" : ""}`}
        key={option.id}
        aria-pressed={option.id === wallpaper.id}
        onClick={() => onWallpaperChange(option.id)}
      >
        <span className="wallpaper-preview">{option.thumbnail ? <img src={option.thumbnail} alt="" onError={() => setMissingThumbs((prev) => new Set(prev).add(option.id))} /> : null}</span>
        <span className="wallpaper-copy"><strong>{option.name}</strong><small>{option.description}</small></span>
        <span className="wallpaper-check" aria-hidden="true">✓</span>
        {option.custom ? (
          <span
            className="wallpaper-remove"
            role="button"
            tabIndex={0}
            aria-label={`Remove ${option.name}`}
            title={`Remove ${option.name}`}
            onClick={(event) => { event.stopPropagation(); onRemoveCustomWallpaper(option.id); }}
            onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); event.stopPropagation(); onRemoveCustomWallpaper(option.id); } }}
          >×</span>
        ) : null}
      </button>
    );
  }

  return (
    <main className="page">
      <PageHeader eyebrow="Control / Settings" title="Settings" description="Appearance, control-plane configuration, AI planning status, and credential security." />
      <section className="panel appearance-panel" aria-label="Appearance">
        <PanelHeader title="Wallpaper, ambient & UI colour" description="Pick a scene: the ambient gradient and the main UI accent — buttons, active nav, focus, meters and highlights — are sampled from it automatically." action={<span className="accent-now"><i aria-hidden="true" />UI accent rgb({accent})</span>} />
        <h3 className="wallpaper-group-title">Background</h3>
        <div className="wallpaper-grid" role="group" aria-label="Background">
          {renderOption(NONE_WALLPAPER)}
          {WALLPAPERS.map(renderOption)}
        </div>
        {visibleMine.length ? (
          <>
            <h3 className="wallpaper-group-title">Your wallpapers on this Mac</h3>
            <div className="wallpaper-grid" role="group" aria-label="Your wallpapers">
              {visibleMine.map(renderOption)}
            </div>
          </>
        ) : null}
        {customs.length ? (
          <>
            <h3 className="wallpaper-group-title">Uploaded by you</h3>
            <div className="wallpaper-grid" role="group" aria-label="Uploaded wallpaper">
              {customs.map(renderOption)}
            </div>
          </>
        ) : null}
        <label className="upload-wallpaper">
          <input
            type="file"
            accept="image/*"
            multiple
            hidden
            onChange={(event) => {
              if (event.target.files?.length) onAddCustomWallpapers(event.target.files);
              event.target.value = "";
            }}
          />
          <span className="upload-wallpaper-title">＋ Use your own wallpaper</span>
          <small>Pick any image from your own folders. It is resized and kept only in this browser — nothing is uploaded.</small>
        </label>
        <p className="appearance-note">Currently showing “{wallpaper.name}”. No wallpaper images ship in this repo: add your own files under `web/public/mine/` on this machine (git-ignored) or upload above. Everything stays in this browser.</p>
      </section>
      {loading && !data ? <LoadingState label="Loading settings" /> : error && !data ? <ErrorState message={error} /> : (
        <>
          <section className="panel settings-panel"><PanelHeader title="Control-plane settings" /><dl className="inventory">{Object.entries(data || {}).map(([key, value]) => <div key={key}><dt>{key.replaceAll("_", " ")}</dt><dd>{value || "—"}</dd></div>)}</dl></section>
          <section className="panel"><PanelHeader title="Session and agent security" description="Admin sessions expire after 12 hours. Every node uses a separate token; a beta token cannot report for another machine." /><p className="control-explanation">Credentials are stored in private mode-0600 files outside the frontend and are never included in API responses.</p></section>
        </>
      )}
    </main>
  );
}
