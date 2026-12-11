import { FormEvent, useState } from "react";
import { Link } from "react-router-dom";
import { api, when } from "./api";
import { usePoll } from "./usePoll";
import { EmptyState, LoadingState, PanelHeader, StatusBadge } from "./ui";

type Summary = {
  text: string;
  generated_at: string;
  source: string;
  provider: string | null;
};

export function ActivitySummaryPanel() {
  const [question, setQuestion] = useState("");
  const [summary, setSummary] = useState<Summary | null>(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent) {
    event.preventDefault();
    setPending(true);
    setError("");
    try {
      const trimmed = question.trim();
      const body = await api<Summary>("/api/v1/summary", {
        method: "POST",
        body: JSON.stringify(trimmed ? { question: trimmed } : {}),
      });
      setSummary(body);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Summary request failed");
    } finally {
      setPending(false);
    }
  }

  return (
    <section className="panel summary-panel">
      <PanelHeader title="Activity Summary" description="Ask only what the recorded activity can support." action={<span className="panel-kicker">ON DEMAND</span>} />
      <form onSubmit={submit} className="summary-form">
        <label htmlFor="summary-question">Focus question <span>optional</span></label>
        <div className="summary-input-row">
          <input id="summary-question" value={question} maxLength={300} onChange={(event) => setQuestion(event.target.value)} placeholder="What needs attention?" />
          <button type="submit" disabled={pending}>{pending ? <><span className="button-spinner" aria-hidden="true" />Working</> : "Summarize"}</button>
        </div>
      </form>
      {error ? <p className="inline-error" role="alert">{error}</p> : null}
      {summary ? (
        <div className="summary-result" aria-live="polite">
          <p>{summary.text}</p>
          <footer><span>{summary.source}</span><span>{summary.provider || "Provider not reported"}</span><time>{when(summary.generated_at)}</time></footer>
        </div>
      ) : !pending && !error ? <p className="summary-placeholder">No summary generated yet. Activity itself remains visible below.</p> : null}
      {pending ? <p className="summary-placeholder" role="status">Generating from the current activity record…</p> : null}
    </section>
  );
}

type RadioState = {
  available: boolean;
  status: string;
  node: string;
  frequency_hz: number | null;
  audio_output: string;
  reason: string | null;
};

type LightningState = {
  available: boolean;
  status: string;
  node: string;
  events: { at: string; frequency_hz: number; level_db: number }[];
  note: string;
};

export function RadioStormPanel() {
  const radio = usePoll<RadioState>("/api/v1/radio");
  const lightning = usePoll<LightningState>("/api/v1/lightning");
  const [frequency, setFrequency] = useState("87.5");
  const [radioPending, setRadioPending] = useState(false);
  const [stormPending, setStormPending] = useState(false);
  const [radioError, setRadioError] = useState("");
  const [stormError, setStormError] = useState("");
  const [radioNotice, setRadioNotice] = useState("");
  const [stormNotice, setStormNotice] = useState("");
  const numericFrequency = Number(frequency);
  const frequencyValid = frequency.trim() !== "" && Number.isFinite(numericFrequency) && numericFrequency >= 87.5 && numericFrequency <= 108;

  async function radioCommand(path: string, withFrequency: boolean) {
    setRadioPending(true);
    setRadioError("");
    setRadioNotice("");
    try {
      await api(path, {
        method: "POST",
        ...(withFrequency ? { body: JSON.stringify({ frequency_hz: numericFrequency * 1_000_000 }) } : {}),
      });
      setRadioNotice(withFrequency ? "Play request accepted. Waiting for receiver state." : "Stop request accepted. Waiting for receiver state.");
      radio.refresh();
    } catch (reason) {
      setRadioError(reason instanceof Error ? reason.message : "Radio command failed");
    } finally {
      setRadioPending(false);
    }
  }

  async function stormCommand(action: "start" | "stop") {
    setStormPending(true);
    setStormError("");
    setStormNotice("");
    try {
      await api(`/api/v1/lightning/${action}`, { method: "POST" });
      setStormNotice(`${action === "start" ? "Start" : "Stop"} request accepted. Waiting for detector state.`);
      lightning.refresh();
    } catch (reason) {
      setStormError(reason instanceof Error ? reason.message : "Detector command failed");
    } finally {
      setStormPending(false);
    }
  }

  return (
    <section className="panel radio-storm-panel">
      <PanelHeader title="Radio & Storm" description="FM audio control and observed RF impulse events on their actual receiver nodes." action={<span className="panel-kicker">RECEIVE ONLY</span>} />
      <div className="radio-storm-grid">
        <article className="receiver-card">
          <header><div><span className="receiver-icon" aria-hidden="true">⌁</span><h3>FM receiver</h3></div>{radio.data ? <StatusBadge status={radio.data.status} /> : null}</header>
          {radio.loading && !radio.data ? <LoadingState label="Loading receiver state" /> : (
            <>
              {radio.error && !radio.data ? <p className="inline-error" role="alert">{radio.error}</p> : null}
              {radio.data ? (
                <>
                  <dl className="receiver-facts">
                    <div><dt>Node</dt><dd><Link to={`/nodes/${radio.data.node}`}>{radio.data.node}</Link></dd></div>
                    <div><dt>Tuned</dt><dd>{radio.data.frequency_hz == null ? "Not reported" : `${(radio.data.frequency_hz / 1_000_000).toFixed(1)} MHz`}</dd></div>
                    <div><dt>Audio output</dt><dd>{radio.data.audio_output || "Not reported"}</dd></div>
                  </dl>
                  {!radio.data.available ? <p className="availability-note">{radio.data.reason || radio.data.status}</p> : null}
                  <form onSubmit={(event) => { event.preventDefault(); if (frequencyValid) void radioCommand("/api/v1/radio/play", true); }}>
                    <label htmlFor="radio-frequency">Frequency <span>87.5–108 MHz</span></label>
                    <div className="frequency-control">
                      <input id="radio-frequency" type="number" min="87.5" max="108" step="0.1" value={frequency} onChange={(event) => setFrequency(event.target.value)} aria-describedby="frequency-help" />
                      <span>MHz</span>
                    </div>
                    {!frequencyValid ? <p className="field-error" id="frequency-help">Enter a frequency from 87.5 to 108 MHz.</p> : null}
                    <div className="button-row">
                      <button type="submit" disabled={!radio.data.available || radioPending || !frequencyValid}>{radioPending ? "Sending…" : "Play radio"}</button>
                      <button type="button" className="secondary" disabled={!radio.data.available || radioPending} onClick={() => void radioCommand("/api/v1/radio/stop", false)}>Stop</button>
                    </div>
                  </form>
                </>
              ) : null}
            </>
          )}
          {radioError ? <p className="inline-error" role="alert">{radioError}</p> : null}
          {radioNotice ? <p className="success-note" role="status">{radioNotice}</p> : null}
        </article>

        <article className="receiver-card storm-card">
          <header><div><span className="receiver-icon" aria-hidden="true">ϟ</span><h3>RF impulse detection</h3></div>{lightning.data ? <StatusBadge status={lightning.data.status} /> : null}</header>
          <p className="detector-disclaimer">Observed receiver events only—not lightning prediction or proof of a lightning strike. Correlate timestamps only with other actual observations.</p>
          {lightning.loading && !lightning.data ? <LoadingState label="Loading detector state" /> : (
            <>
              {lightning.error && !lightning.data ? <p className="inline-error" role="alert">{lightning.error}</p> : null}
              {lightning.data ? (
                <>
                  <div className="detector-node"><span>Receiver</span><Link to={`/nodes/${lightning.data.node}`}>{lightning.data.node}</Link></div>
                  {lightning.data.note ? <p className="availability-note">{lightning.data.note}</p> : null}
                  {lightning.data.events.length ? (
                    <div className="event-log">
                      <div className="event-log-head"><span>Observed at</span><span>Frequency</span><span>Level</span></div>
                      {lightning.data.events.slice(0, 8).map((event) => (
                        <div className="impulse-event" key={`${event.at}-${event.frequency_hz}-${event.level_db}`}>
                          <time>{when(event.at)}</time><span>{(event.frequency_hz / 1_000_000).toFixed(3)} MHz</span><strong>{event.level_db.toFixed(1)} dB</strong>
                        </div>
                      ))}
                    </div>
                  ) : <EmptyState>No RF impulse events have been reported.</EmptyState>}
                  <div className="button-row">
                    <button type="button" disabled={!lightning.data.available || stormPending} onClick={() => void stormCommand("start")}>{stormPending ? "Sending…" : "Start detection"}</button>
                    <button type="button" className="secondary" disabled={!lightning.data.available || stormPending} onClick={() => void stormCommand("stop")}>Stop</button>
                  </div>
                </>
              ) : null}
            </>
          )}
          {stormError ? <p className="inline-error" role="alert">{stormError}</p> : null}
          {stormNotice ? <p className="success-note" role="status">{stormNotice}</p> : null}
        </article>
      </div>
    </section>
  );
}
