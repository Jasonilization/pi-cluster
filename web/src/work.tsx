import { useState } from "react";
import type { FormEvent } from "react";
import { api } from "./api";
import { PanelHeader, StatusBadge } from "./ui";

type WorkStep = {
  name: string;
  script: string;
  memory_mb: number;
  timeout_seconds: number;
};

type WorkPlan = {
  id: string;
  ask: string;
  summary: string;
  source: string;
  steps: WorkStep[];
  status: "draft" | "queued";
  created_at: string;
};

export function WorkRequestPanel({ onQueued }: { onQueued?: () => void }) {
  const [ask, setAsk] = useState("");
  const [plan, setPlan] = useState<WorkPlan | null>(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  async function generate(event: FormEvent) {
    event.preventDefault();
    if (!ask.trim()) return;
    setPending(true);
    setError("");
    setNotice("");
    setPlan(null);
    try {
      const generated = await api<WorkPlan>("/api/v1/work/plans", {
        method: "POST",
        body: JSON.stringify({ ask: ask.trim() }),
      });
      setPlan(generated);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Work planning failed");
    } finally {
      setPending(false);
    }
  }

  async function approve() {
    if (!plan || plan.status !== "draft") return;
    setPending(true);
    setError("");
    setNotice("");
    try {
      const queued = await api<{ jobs: { id: string }[] }>(`/api/v1/work/plans/${plan.id}/queue`, { method: "POST" });
      setPlan({ ...plan, status: "queued" });
      setNotice(`${queued.jobs.length} job${queued.jobs.length === 1 ? "" : "s"} queued for pi-iota.`);
      onQueued?.();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not queue this plan");
    } finally {
      setPending(false);
    }
  }

  return (
    <section className="panel work-request-panel">
      <PanelHeader
        title="Ask ATLAS"
        description="Describe the computation you need. NVIDIA generates a bounded Python plan on the control plane; you review it before anything is queued."
        action={<span className="panel-kicker">REVIEW BEFORE RUN</span>}
      />
      <form className="work-request-form" onSubmit={generate}>
        <label htmlFor="work-request">Work request</label>
        <div className="work-request-input">
          <textarea
            id="work-request"
            required
            maxLength={2000}
            value={ask}
            onChange={(event) => setAsk(event.target.value)}
            placeholder="For example: calculate the first 20 Fibonacci numbers and summarize their ratios"
          />
          <button type="submit" disabled={pending || !ask.trim()}>{pending && !plan ? "Planning…" : "Generate plan"}</button>
        </div>
      </form>
      {error ? <p className="inline-error" role="alert">{error}</p> : null}
      {notice ? <p className="success-note" role="status">{notice}</p> : null}
      {plan ? (
        <div className="work-plan" aria-live="polite">
          <header>
            <div><span>Generated plan</span><p>{plan.summary}</p></div>
            <StatusBadge status={plan.status} label={plan.status === "draft" ? "Awaiting approval" : "Queued"} />
          </header>
          <div className="work-plan-steps">
            {plan.steps.map((step, index) => (
              <article key={`${plan.id}-${index}`}>
                <div className="work-step-heading">
                  <span>{String(index + 1).padStart(2, "0")}</span>
                  <strong>{step.name}</strong>
                  <small>{step.memory_mb} MiB · {step.timeout_seconds}s</small>
                </div>
                <details>
                  <summary>Review Python</summary>
                  <pre>{step.script}</pre>
                </details>
              </article>
            ))}
          </div>
          <div className="work-plan-actions">
            <p>Plans expire after 30 minutes. Jobs run only when the enabled pi-iota worker is available.</p>
            <div className="button-row">
              {plan.status === "draft" ? <button type="button" disabled={pending} onClick={() => void approve()}>{pending ? "Queueing…" : "Approve & queue"}</button> : null}
              <button className="secondary" type="button" disabled={pending} onClick={() => { setPlan(null); setNotice(""); setError(""); }}>New request</button>
            </div>
          </div>
        </div>
      ) : null}
    </section>
  );
}
