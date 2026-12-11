import { useId, useMemo, useState } from "react";
import type { KeyboardEvent, PointerEvent } from "react";
import { bytes, percent, rate, when } from "./api";

export type TelemetrySample = {
  taken_at: string;
  cpu_percent?: number | null;
  memory_used?: number | null;
  memory_total?: number | null;
  temperature_c?: number | null;
  network_bps?: number | null;
  net?: { name: string; rx_bytes: number; tx_bytes: number }[];
};

type ChartKind = "percent" | "temperature" | "rate";

type TelemetryChartProps = {
  title: string;
  description: string;
  samples: TelemetrySample[];
  value: (sample: TelemetrySample) => number | null;
  kind: ChartKind;
  color: string;
  emptyMessage: string;
  fixedDomain?: [number, number];
  includeZero?: boolean;
  detail?: (sample: TelemetrySample) => string;
};

type PlacedValue = {
  sample: TelemetrySample;
  value: number;
  sourceIndex: number;
  x: number;
  y: number;
};

const WIDTH = 640;
const HEIGHT = 224;
const MARGIN = { top: 20, right: 18, bottom: 34, left: 54 };
const PLOT_WIDTH = WIDTH - MARGIN.left - MARGIN.right;
const PLOT_HEIGHT = HEIGHT - MARGIN.top - MARGIN.bottom;

export function TelemetryChart({
  title,
  description,
  samples,
  value,
  kind,
  color,
  emptyMessage,
  fixedDomain,
  includeZero = false,
  detail,
}: TelemetryChartProps) {
  const [selected, setSelected] = useState<number | null>(null);
  const gradientId = `area-${useId().replace(/:/g, "")}`;
  const readings = useMemo(() => samples.map((sample, sourceIndex) => ({ sample, sourceIndex, value: value(sample) }))
    .filter((item): item is { sample: TelemetrySample; sourceIndex: number; value: number } => item.value != null && Number.isFinite(item.value)), [samples, value]);

  if (readings.length < 2) {
    return (
      <section className="telemetry-chart chart-empty">
        <ChartHeader title={title} description={description} value={readings[0]?.value ?? null} kind={kind} />
        <div className="chart-empty-message"><span aria-hidden="true">∿</span><p>{readings.length === 1 ? "One reading is available. " : ""}{emptyMessage}</p></div>
      </section>
    );
  }

  const rawValues = readings.map((item) => item.value);
  let minimum = fixedDomain?.[0] ?? Math.min(...rawValues);
  let maximum = fixedDomain?.[1] ?? Math.max(...rawValues);
  if (includeZero) minimum = 0;
  if (!fixedDomain) {
    const padding = Math.max((maximum - minimum) * 0.16, kind === "temperature" ? 1.5 : maximum * 0.08, 0.1);
    maximum += padding;
    if (!includeZero) minimum = Math.max(0, minimum - padding);
  }
  if (maximum <= minimum) maximum = minimum + 1;

  const timestamps = readings.map((item) => Date.parse(item.sample.taken_at));
  const firstTime = Math.min(...timestamps);
  const lastTime = Math.max(...timestamps);
  const hasValidTime = Number.isFinite(firstTime) && Number.isFinite(lastTime) && lastTime > firstTime;
  const placed: PlacedValue[] = readings.map((item, index) => {
    const progress = hasValidTime
      ? (Date.parse(item.sample.taken_at) - firstTime) / (lastTime - firstTime)
      : index / (readings.length - 1);
    return {
      ...item,
      x: MARGIN.left + Math.min(1, Math.max(0, progress)) * PLOT_WIDTH,
      y: MARGIN.top + (1 - (item.value - minimum) / (maximum - minimum)) * PLOT_HEIGHT,
    };
  });
  const linePath = placed.map((point, index) => `${index === 0 ? "M" : "L"}${point.x.toFixed(2)},${point.y.toFixed(2)}`).join(" ");
  const areaPath = `${linePath} L${placed[placed.length - 1].x},${MARGIN.top + PLOT_HEIGHT} L${placed[0].x},${MARGIN.top + PLOT_HEIGHT} Z`;
  const activeIndex = Math.min(selected ?? placed.length - 1, placed.length - 1);
  const active = placed[activeIndex];
  const ticks = Array.from({ length: 4 }, (_, index) => minimum + ((maximum - minimum) * index) / 3).reverse();

  function moveSelection(next: number) {
    setSelected(Math.min(placed.length - 1, Math.max(0, next)));
  }

  function onPointerMove(event: PointerEvent<SVGRectElement>) {
    const bounds = event.currentTarget.getBoundingClientRect();
    const x = ((event.clientX - bounds.left) / bounds.width) * WIDTH;
    let nearest = 0;
    for (let index = 1; index < placed.length; index += 1) {
      if (Math.abs(placed[index].x - x) < Math.abs(placed[nearest].x - x)) nearest = index;
    }
    setSelected(nearest);
  }

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === "ArrowLeft") { event.preventDefault(); moveSelection(activeIndex - 1); }
    if (event.key === "ArrowRight") { event.preventDefault(); moveSelection(activeIndex + 1); }
    if (event.key === "Home") { event.preventDefault(); moveSelection(0); }
    if (event.key === "End") { event.preventDefault(); moveSelection(placed.length - 1); }
  }

  return (
    <section className="telemetry-chart">
      <div className="chart-heading">
        <div><h3>{title}</h3><p>{description}</p></div>
        <strong>{formatChartValue(active.value, kind)}</strong>
      </div>
      <div
        className="chart-frame"
        tabIndex={0}
        onKeyDown={onKeyDown}
        onBlur={() => setSelected(null)}
        aria-label={`${title} chart. Use left and right arrow keys to inspect ${placed.length} readings.`}
      >
        <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} role="img" aria-label={`${title} historical samples`} preserveAspectRatio="none">
          <defs>
            <linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" style={{ stopColor: color }} stopOpacity="0.28" />
              <stop offset="100%" style={{ stopColor: color }} stopOpacity="0" />
            </linearGradient>
          </defs>
          {ticks.map((tick) => {
            const y = MARGIN.top + (1 - (tick - minimum) / (maximum - minimum)) * PLOT_HEIGHT;
            return (
              <g key={tick} className="chart-grid">
                <line x1={MARGIN.left} x2={WIDTH - MARGIN.right} y1={y} y2={y} />
                <text x={MARGIN.left - 10} y={y + 4} textAnchor="end">{formatAxisValue(tick, kind)}</text>
              </g>
            );
          })}
          <path d={areaPath} fill={`url(#${gradientId})`} />
          <path d={linePath} fill="none" style={{ stroke: color }} strokeWidth="2.25" strokeLinejoin="round" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
          {placed.map((point) => <circle key={`${point.sample.taken_at}-${point.sourceIndex}`} cx={point.x} cy={point.y} r="2.4" style={{ fill: color }} opacity="0.65" />)}
          {selected != null ? (
            <g className="chart-crosshair">
              <line x1={active.x} x2={active.x} y1={MARGIN.top} y2={MARGIN.top + PLOT_HEIGHT} />
              <circle cx={active.x} cy={active.y} r="7" style={{ fill: color }} fillOpacity="0.16" />
              <circle cx={active.x} cy={active.y} r="3.5" style={{ fill: color }} stroke="#0d1218" strokeWidth="2" />
            </g>
          ) : null}
          <text className="chart-time" x={MARGIN.left} y={HEIGHT - 8}>{shortTime(placed[0].sample.taken_at)}</text>
          <text className="chart-time" x={WIDTH - MARGIN.right} y={HEIGHT - 8} textAnchor="end">{shortTime(placed[placed.length - 1].sample.taken_at)}</text>
          <rect
            className="chart-hit-area"
            x={MARGIN.left}
            y={MARGIN.top}
            width={PLOT_WIDTH}
            height={PLOT_HEIGHT}
            fill="transparent"
            onPointerMove={onPointerMove}
            onPointerDown={onPointerMove}
            onPointerLeave={() => setSelected(null)}
          />
        </svg>
        {selected != null ? (
          <div className={`chart-tooltip ${active.x > WIDTH * 0.68 ? "align-right" : ""}`} style={{ left: `${(active.x / WIDTH) * 100}%`, top: `${Math.max(8, (active.y / HEIGHT) * 100 - 8)}%` }}>
            <strong>{formatChartValue(active.value, kind)}</strong>
            <span>{when(active.sample.taken_at)}</span>
            {detail ? <small>{detail(active.sample)}</small> : null}
          </div>
        ) : null}
      </div>
      <footer className="chart-footer">
        <span>Low <b>{formatChartValue(Math.min(...rawValues), kind)}</b></span>
        <span>High <b>{formatChartValue(Math.max(...rawValues), kind)}</b></span>
        <div className="chart-steps">
          <button type="button" className="icon-button" onClick={() => moveSelection(activeIndex - 1)} disabled={activeIndex === 0} aria-label={`Previous ${title} reading`}>←</button>
          <span aria-live="polite">{activeIndex + 1} / {placed.length}</span>
          <button type="button" className="icon-button" onClick={() => moveSelection(activeIndex + 1)} disabled={activeIndex === placed.length - 1} aria-label={`Next ${title} reading`}>→</button>
        </div>
      </footer>
    </section>
  );
}

function ChartHeader({ title, description, value: current, kind }: { title: string; description: string; value: number | null; kind: ChartKind }) {
  return <div className="chart-heading"><div><h3>{title}</h3><p>{description}</p></div><strong>{current == null ? "—" : formatChartValue(current, kind)}</strong></div>;
}

function formatChartValue(value: number, kind: ChartKind): string {
  if (kind === "percent") return percent(value);
  if (kind === "temperature") return `${value.toFixed(1)}°C`;
  return rate(value);
}

function formatAxisValue(value: number, kind: ChartKind): string {
  if (kind === "percent") return `${Math.round(value)}%`;
  if (kind === "temperature") return `${value.toFixed(0)}°`;
  return bytes(value);
}

function shortTime(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

export function archivedNetworkSamples(samples: TelemetrySample[]): TelemetrySample[] {
  const result: TelemetrySample[] = [];
  let previous: TelemetrySample | null = null;
  let previousBytes = 0;
  for (const sample of samples) {
    if (sample.network_bps != null && Number.isFinite(sample.network_bps)) {
      result.push({ taken_at: sample.taken_at, network_bps: sample.network_bps });
    } else if (sample.net && previous) {
      const elapsed = (Date.parse(sample.taken_at) - Date.parse(previous.taken_at)) / 1000;
      const currentBytes = sample.net.reduce((sum, item) => sum + (Number(item.rx_bytes) || 0) + (Number(item.tx_bytes) || 0), 0);
      if (elapsed > 0 && currentBytes >= previousBytes) {
        result.push({ taken_at: sample.taken_at, network_bps: (currentBytes - previousBytes) / elapsed });
      }
      previousBytes = currentBytes;
    } else if (sample.net) {
      previousBytes = sample.net.reduce((sum, item) => sum + (Number(item.rx_bytes) || 0) + (Number(item.tx_bytes) || 0), 0);
    }
    if (sample.net) previous = sample;
  }
  return result;
}
