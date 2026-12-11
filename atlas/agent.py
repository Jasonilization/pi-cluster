"""Outbound node agent with resilient reports and allowlisted beta receivers."""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request

from atlas.catalog import COMPUTE_NODE
from atlas.compute_agent import ComputeWorker
from atlas.metrics import collect
from atlas.radio_agent import RadioRuntime


def build_report(node: str, radio: RadioRuntime | None = None) -> dict:
    report = collect()
    report["node"] = node
    report["offers_compute"] = node == COMPUTE_NODE and os.environ.get("ATLAS_COMPUTE_ENABLE") == "1"
    if radio is not None and node == "pi-beta":
        radio_state, lightning_state, results = radio.report()
        report["radio"] = radio_state
        report["lightning"] = lightning_state
        report["action_results"] = results
    return report


def post_report(endpoint: str, token: str, report: dict) -> dict:
    body = json.dumps(report, allow_nan=False).encode()
    request = urllib.request.Request(
        endpoint.rstrip("/") + "/api/v1/agents/report",
        data=body,
        method="POST",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        raw = response.read(1_000_001)
    if len(raw) > 1_000_000:
        raise RuntimeError("Control-plane response exceeded the size limit")
    payload = json.loads(raw)
    if payload.get("commands") != "refused":
        raise RuntimeError("The control plane offered a command. The agent will not run it.")
    actions = payload.get("actions", [])
    if not isinstance(actions, list) or len(actions) > 4:
        raise RuntimeError("Control plane returned an invalid action batch")
    return payload


def main() -> None:
    node = os.environ.get("ATLAS_NODE_NAME", "").strip()
    token = os.environ.get("ATLAS_AGENT_TOKEN", "").strip()
    endpoint = os.environ.get("ATLAS_ENDPOINT", "http://127.0.0.1:8840").strip()
    if not node or not token:
        sys.exit("Set ATLAS_NODE_NAME and ATLAS_AGENT_TOKEN. The agent will not invent a node.")
    once = "--once" in sys.argv
    radio = RadioRuntime() if node == "pi-beta" else None
    compute = (
        ComputeWorker(endpoint, token)
        if node == COMPUTE_NODE and os.environ.get("ATLAS_COMPUTE_ENABLE") == "1"
        else None
    )
    failures = 0
    try:
        while True:
            try:
                # A one-shot telemetry report must never claim and abort work.
                if compute is not None and not once:
                    compute.poll()
                response = post_report(endpoint, token, build_report(node, radio))
                failures = 0
                if radio is not None:
                    for action in response.get("actions", []):
                        radio.execute(action)
                print(f"reported {node}", flush=True)
            except urllib.error.HTTPError as exc:
                failures += 1
                print(exc.read(300).decode("utf-8", "replace"), file=sys.stderr, flush=True)
                if once:
                    sys.exit(1)
            except (urllib.error.URLError, TimeoutError, ConnectionError, OSError, ValueError, RuntimeError) as exc:
                failures += 1
                print(f"report failed: {str(exc)[:300]}", file=sys.stderr, flush=True)
                if once:
                    sys.exit(1)
            if once:
                return
            time.sleep(15 if failures == 0 else min(60, 2 ** min(failures, 6)))
    except KeyboardInterrupt:
        return
    finally:
        if compute is not None:
            compute.close()
        if radio is not None:
            radio.close()


if __name__ == "__main__":
    main()
