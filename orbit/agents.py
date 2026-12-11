"""AI reports. The observatory keeps running when the NIM endpoint is down.

Agents may read logs and write proposals. They do not change gain, delete
observations, install packages, or edit the netboot configuration.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from orbit.config import archive_root, load_cluster
from orbit.db import add_proposal, connect, iso, rows, utcnow


APPROVED_NVIDIA_BASE = "https://integrate.api.nvidia.com/v1"
SECRET = re.compile(r"(?i)(bearer\s+)[^\s,;]+|((?:api[_ -]?key|token|password|secret)\s*[:=]\s*)[^\s,;]+")
EMAIL = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)


class NimUnavailable(RuntimeError):
    pass


def _redact(text: str, limit: int = 12_000) -> str:
    text = SECRET.sub(lambda match: (match.group(1) or match.group(2)) + "[redacted]", text)
    return EMAIL.sub("[redacted-email]", text)[:limit]


def load_api_key() -> str | None:
    env = os.environ.get("NVIDIA_API_KEY")
    if env:
        return env.strip()
    path = Path(load_cluster()["nim"]["key_file"])
    if not path.is_file():
        return None
    details = path.lstat()
    if not stat.S_ISREG(details.st_mode) or path.is_symlink():
        raise PermissionError(f"{path} is not a regular private key file")
    # POSIX ownership/mode checks; Windows has no getuid or equivalent bits here.
    if hasattr(os, "getuid") and (details.st_uid != os.getuid() or details.st_mode & 0o077):
        raise PermissionError(f"{path} is not owned by this user or is readable by group/others; refusing to use it")
    return path.read_text().strip()[:512] or None


def cached_completion(agent: str, prompt: str, model: str | None = None) -> dict:
    cluster = load_cluster()["nim"]
    model = model or cluster["analysis_model"]
    if not isinstance(model, str) or not model or len(model) > 120 or any(char.isspace() for char in model):
        raise ValueError("Invalid NVIDIA model")
    prompt = _redact(prompt)
    digest = hashlib.sha256(f"{agent}\n{model}\n{prompt}".encode()).hexdigest()
    with connect() as con:
        hit = con.execute("SELECT result FROM ai_cache WHERE input_hash=?", (digest,)).fetchone()
        if hit:
            return {"cached": True, "text": hit["result"], "model": model}
    key = load_api_key()
    if not key:
        return {"cached": False, "skipped": True, "reason": "no NVIDIA API key configured"}
    if os.environ.get("ORBIT_AI_ENABLED") != "1":
        return {"cached": False, "skipped": True, "reason": "hosted AI is not explicitly enabled"}
    text = _post_chat(cluster["base_url"], key, model, prompt)
    with connect() as con:
        con.execute(
            """
            INSERT INTO ai_cache (input_hash, agent, model, result, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (digest, agent, model, text, iso(utcnow())),
        )
    return {"cached": False, "skipped": False, "text": text, "model": model}


def _post_chat(base_url: str, key: str, model: str, prompt: str) -> str:
    base = base_url.rstrip("/")
    parsed = urlsplit(base)
    approved = urlsplit(APPROVED_NVIDIA_BASE)
    if (parsed.scheme, parsed.netloc, parsed.path) != (approved.scheme, approved.netloc, approved.path):
        raise NimUnavailable("only the approved NVIDIA endpoint is allowed")
    payload = json.dumps(
        {
            "model": model,
            "messages": [{"role": "user", "content": _redact(prompt)}],
            "temperature": 0.1,
            "max_tokens": 500,
            "stream": False,
        }
    ).encode()
    request = urllib.request.Request(
        base + "/chat/completions",
        data=payload,
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=25) as response:
            raw = response.read(1_000_001)
        if len(raw) > 1_000_000:
            raise NimUnavailable("NVIDIA response exceeded the size limit")
        body = json.loads(raw)
        text = body["choices"][0]["message"]["content"]
        if not isinstance(text, str) or not text.strip():
            raise NimUnavailable("NVIDIA returned no text")
        return text.strip()[:6000]
    except urllib.error.HTTPError as exc:
        # No paid fallback and no retry loop: 429 and outages leave Orbit running.
        raise NimUnavailable(f"NVIDIA HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, KeyError, IndexError, TypeError, ValueError) as exc:
        raise NimUnavailable("approved NVIDIA request failed") from exc


def daily_report() -> dict:
    with connect() as con:
        observations = rows(con, "SELECT status, kind, COUNT(*) AS n FROM observations GROUP BY status, kind")
        passes = rows(con, "SELECT status, COUNT(*) AS n FROM passes GROUP BY status")
        events = rows(
            con,
            "SELECT kind, note FROM events ORDER BY id DESC LIMIT 10",
        )
    lines = [
        "# Orbit daily report",
        "",
        "Counts below are records in the observatory database. They are not a claim that a satellite image was decoded unless status is `decoded`.",
        "",
        "## Observations",
    ]
    if observations:
        for row in observations:
            lines.append(f"- {row['kind']} / {row['status']}: {row['n']}")
    else:
        lines.append("- none")
    lines.append("")
    lines.append("## Passes")
    if passes:
        for row in passes:
            lines.append(f"- {row['status']}: {row['n']}")
    else:
        lines.append("- none")
    lines.append("")
    lines.append("## Candidate camera events")
    if events:
        for row in events:
            lines.append(f"- {row['kind']}: {row['note']}")
    else:
        lines.append("- none")
    text = "\n".join(lines) + "\n"
    path = archive_root() / "reports" / f"{utcnow().strftime('%Y%m%d')}.md"
    path.write_text(text)
    prompt = (
        "You are the Orbit research analyst. Summarise this station report. "
        "Separate observations from hypotheses. Do not claim an image was received "
        "unless the report lists a decoded observation.\n\n" + text
    )
    try:
        analysis = cached_completion("research", prompt)
    except (NimUnavailable, PermissionError) as exc:
        analysis = {"skipped": True, "reason": str(exc)}
    if not analysis.get("skipped") and analysis.get("text"):
        with connect() as con:
            add_proposal(
                con,
                "research",
                f"Daily research note {path.name}",
                analysis["text"],
                iso(utcnow()),
            )
    return {"report": str(path), "analysis": analysis}


def engineering_review() -> dict:
    root = archive_root()
    logs = sorted((root / "logs").glob("*.log"))[-5:]
    excerpts = []
    for path in logs:
        excerpts.append(f"## {path.name}\n" + _redact(path.read_text(errors="replace")[-1500:], 1500))
    if not excerpts:
        body = "No capture logs yet. No receiver setting was changed."
        with connect() as con:
            add_proposal(con, "satellite-engineering", "No capture logs", body, iso(utcnow()))
        return {"status": "no_logs"}
    prompt = (
        "You are the Orbit satellite engineering agent. Review these SatDump or capture logs. "
        "Recommend receiver changes, but do not pretend a change has been applied. "
        "Production gain stays at the configured value until a person approves it.\n\n"
        + "\n\n".join(excerpts)
    )
    try:
        analysis = cached_completion("satellite-engineering", prompt)
    except (NimUnavailable, PermissionError) as exc:
        analysis = {"skipped": True, "reason": str(exc)}
    body = analysis.get("text") or analysis.get("reason") or "unavailable"
    with connect() as con:
        add_proposal(con, "satellite-engineering", "Capture log review", body, iso(utcnow()))
    return {"status": "proposed", "analysis": analysis}
