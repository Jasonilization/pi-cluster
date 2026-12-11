"""Bounded, deterministic cluster summaries with an opt-in NVIDIA provider."""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from datetime import datetime, timezone
from urllib.parse import urlsplit

APPROVED_NVIDIA_BASE = "https://integrate.api.nvidia.com/v1"
DEFAULT_MODEL = "moonshotai/kimi-k3.1-pro"
SECRET = re.compile(
    r"(?i)(bearer\s+)[^\s,;]+|((?:api[_ -]?key|token|password|secret)\s*[:=]\s*)[^\s,;]+"
)
EMAIL = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)


def redact(text: str, limit: int = 12_000) -> str:
    text = SECRET.sub(lambda match: (match.group(1) or match.group(2)) + "[redacted]", text)
    return EMAIL.sub("[redacted-email]", text)[:limit]


def deterministic_summary(nodes: list[dict], jobs: list[dict], activity: list[dict], question: str = "") -> str:
    online = [node for node in nodes if node.get("status") == "online"]
    offline = [node["name"] for node in nodes if node.get("status") != "online"]
    active = [job for job in jobs if job.get("status") in {"queued", "running"}]
    failed = [job for job in jobs if job.get("status") in {"failed", "cancelled"}]
    parts = [f"{len(online)} of {len(nodes)} nodes have fresh telemetry."]
    if offline:
        parts.append("Offline or unreported: " + ", ".join(offline) + ".")
    hot = [node for node in online if node.get("temperature_c") is not None and node["temperature_c"] >= 75]
    if hot:
        parts.append("Temperature attention: " + ", ".join(f"{node['name']} {node['temperature_c']:.1f}°C" for node in hot) + ".")
    if active:
        parts.append(f"{len(active)} job(s) are queued or running; no completion is implied without a worker report.")
    else:
        parts.append("No jobs are queued or running.")
    if failed:
        parts.append(f"{len(failed)} recorded job(s) ended failed or cancelled.")
    if activity:
        latest = activity[0]
        parts.append(f"Latest recorded activity: {latest['action']} by {latest['actor']} ({latest['detail']}).")
    else:
        parts.append("The activity log is empty.")
    if question.strip():
        parts.append("This deterministic answer uses only current telemetry, jobs, and activity; it cannot infer facts beyond those records.")
    return " ".join(parts)


def hosted_summary(prompt: str, max_tokens: int = 350, result_limit: int = 4_000) -> str:
    """One approved-endpoint request. There is no alternate or paid fallback."""
    max_tokens = max(1, min(int(max_tokens), 2_048))
    result_limit = max(1, min(int(result_limit), 24_000))
    if os.environ.get("ATLAS_AI_ENABLED") != "1":
        raise RuntimeError("Hosted AI is not explicitly enabled")
    key = os.environ.get("NVIDIA_API_KEY", "").strip()
    if not key:
        raise RuntimeError("NVIDIA_API_KEY is not configured")
    base = os.environ.get("NVIDIA_BASE_URL", APPROVED_NVIDIA_BASE).rstrip("/")
    parsed = urlsplit(base)
    approved = urlsplit(APPROVED_NVIDIA_BASE)
    if (parsed.scheme, parsed.netloc, parsed.path) != (approved.scheme, approved.netloc, approved.path):
        raise RuntimeError("Only the approved NVIDIA endpoint is allowed")
    model = os.environ.get("NVIDIA_MODEL", DEFAULT_MODEL)
    if not model or len(model) > 120 or any(character.isspace() for character in model):
        raise RuntimeError("Invalid NVIDIA model")
    payload = json.dumps(
        {
            "model": model,
            "messages": [{"role": "user", "content": redact(prompt)}],
            "temperature": 0.1,
            "max_tokens": max_tokens,
            "stream": False,
        }
    ).encode()
    request = urllib.request.Request(
        base + "/chat/completions",
        data=payload,
        method="POST",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            raw = response.read(1_000_001)
        if len(raw) > 1_000_000:
            raise RuntimeError("NVIDIA response exceeded the size limit")
        body = json.loads(raw)
        text = body["choices"][0]["message"]["content"]
        if not isinstance(text, str) or not text.strip():
            raise RuntimeError("NVIDIA returned no content")
        return text.strip()[:result_limit]
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError, IndexError, TypeError) as exc:
        raise RuntimeError("Approved NVIDIA summary request failed") from exc


def make_summary(nodes: list[dict], jobs: list[dict], activity: list[dict], question: str = "") -> dict:
    fallback = deterministic_summary(nodes, jobs, activity, question)
    source = "deterministic local records"
    provider = None
    text = fallback
    if os.environ.get("ATLAS_AI_ENABLED") == "1":
        prompt = (
            "Summarize only the supplied ATLAS records. Do not invent health, deployments, weather, or completed work. "
            "Answer this focus question if the records support it: " + redact(question, 300) + "\n\n"
            "Current deterministic summary:\n" + fallback + "\n\nRecent activity:\n"
            + "\n".join(redact(f"{row['at']} {row['actor']} {row['action']}: {row['detail']}", 600) for row in activity[:30])
        )
        try:
            text = hosted_summary(prompt)
            source = "redacted ATLAS records"
            provider = "NVIDIA (approved endpoint)"
        except RuntimeError:
            source = "deterministic local records; hosted AI unavailable"
    return {
        "text": text,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": source,
        "provider": provider,
    }
