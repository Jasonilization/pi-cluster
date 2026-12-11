import { useState } from "react";
import { Link } from "react-router-dom";
import { bytes, NodeRow, percent, when } from "./api";
import { StatusBadge } from "./ui";

export function Topology({ nodes }: { nodes: NodeRow[] }) {
  const [inspected, setInspected] = useState("pi-alpha");
  const boot = nodes.filter((node) => node.plane === "boot");
  const atlas = nodes.filter((node) => node.plane !== "boot");
  const alpha = boot.find((node) => node.name === "pi-alpha");
  const clients = boot.filter((node) => node.name !== "pi-alpha");
  const selected = nodes.find((node) => node.name === inspected) || nodes[0];

  return (
    <div className="topology">
      <div className="topology-planes">
        <section className="plane boot-plane" aria-labelledby="boot-plane-title">
          <header className="plane-header">
            <div><span className="plane-index">01</span><h3 id="boot-plane-title">Boot plane</h3></div>
            <span>{boot.filter((node) => node.status === "online").length}/{boot.length} online</span>
          </header>
          <p className="plane-description">Alpha serves the shared disk. Five NFS clients continue independently of ATLAS Control.</p>
          <div className="boot-tree">
            <div className="boot-root">
              {alpha ? <NodeCard node={alpha} inspected={inspected} onInspect={setInspected} /> : null}
            </div>
            <div className="nfs-link" aria-hidden="true"><span>TFTP / NFS</span></div>
            <div className="boot-clients">
              {clients.map((node) => <NodeCard key={node.name} node={node} inspected={inspected} onInspect={setInspected} />)}
            </div>
          </div>
        </section>

        <section className="plane atlas-plane" aria-labelledby="atlas-plane-title">
          <header className="plane-header">
            <div><span className="plane-index">02</span><h3 id="atlas-plane-title">ATLAS plane</h3></div>
            <span>{atlas.filter((node) => node.status === "online").length}/{atlas.length} online</span>
          </header>
          <p className="plane-description">Control, hosting, and compute. Each machine boots from its own media.</p>
          <div className="atlas-nodes">
            {atlas.map((node) => <NodeCard key={node.name} node={node} inspected={inspected} onInspect={setInspected} />)}
          </div>
          <p className="plane-footnote"><span aria-hidden="true">↳</span> ATLAS Control runs independently of Alpha’s storage services</p>
        </section>
      </div>
      {selected ? (
        <div className="topology-inspector" aria-live="polite">
          <span className="inspector-letter">{selected.letter}</span>
          <div><strong>{selected.name}</strong><p>{selected.role}</p></div>
          <dl>
            <div><dt>Boot</dt><dd>{selected.boot}</dd></div>
            <div><dt>Last report</dt><dd>{when(selected.last_seen)}</dd></div>
          </dl>
          <StatusBadge status={selected.status} />
        </div>
      ) : null}
    </div>
  );
}

function NodeCard({ node, inspected, onInspect }: { node: NodeRow; inspected: string; onInspect: (name: string) => void }) {
  const memory = node.memory_used != null && node.memory_total ? (node.memory_used / node.memory_total) * 100 : null;
  return (
    <Link
      to={`/nodes/${node.name}`}
      className={`topology-node ${node.status} ${inspected === node.name ? "inspected" : ""}`}
      data-letter={node.letter}
      onMouseEnter={() => onInspect(node.name)}
      onFocus={() => onInspect(node.name)}
      aria-label={`${node.name}, ${node.status}. Open node details.`}
    >
      <span className="node-letter">{node.letter}</span>
      <span className="node-identity"><strong>{node.name.replace("pi-", "")}</strong><small><i aria-hidden="true" />{node.status}</small></span>
      <span className="node-readings"><b>{percent(node.cpu_percent)}</b><small>CPU</small></span>
      <span className="node-memory" title={memory == null ? "No memory report" : `${bytes(node.memory_used)} of ${bytes(node.memory_total)}`}>
        <i style={{ width: `${memory ?? 0}%` }} className={memory == null ? "unknown" : ""} />
      </span>
    </Link>
  );
}
