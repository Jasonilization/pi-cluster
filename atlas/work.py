"""Natural-language work requests become reviewed, bounded Python plans."""

from __future__ import annotations

import ast
import json
import os

from atlas.summary import hosted_summary, redact

MAX_PLAN_STEPS = 4
ALLOWED_IMPORTS = {
    "array", "bisect", "calendar", "cmath", "collections", "copy", "csv",
    "dataclasses", "datetime", "decimal", "difflib", "fractions", "functools",
    "hashlib", "heapq", "itertools", "json", "math", "operator", "random",
    "re", "statistics", "string", "textwrap", "time", "typing",
}
BANNED_CALLS = {
    "open", "exec", "eval", "compile", "__import__", "input", "breakpoint",
    "exit", "quit", "help", "memoryview", "globals", "locals", "vars",
    "getattr", "setattr", "delattr",
}


def validate_generated_script(script: str) -> None:
    """Restrict hosted plans to a small computational Python subset.

    This is plan validation, not a security sandbox. Execution still requires
    explicit user approval and the separate, unprivileged iota worker.
    """
    try:
        tree = ast.parse(script)
    except SyntaxError as exc:
        raise ValueError("Generated Python is invalid") from exc
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [alias.name for alias in node.names] if isinstance(node, ast.Import) else [node.module or ""]
            if any(name.split(".", 1)[0] not in ALLOWED_IMPORTS for name in names):
                raise ValueError("Generated plan uses a disallowed import")
            if any(alias.name.startswith("__") or (alias.asname or "").startswith("__") for alias in node.names):
                raise ValueError("Generated plan uses a disallowed import name")
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in BANNED_CALLS:
            raise ValueError("Generated plan uses a disallowed operation")
        elif isinstance(node, ast.Name) and node.id.startswith("__"):
            raise ValueError("Generated plan uses a disallowed name")
        elif isinstance(node, ast.Attribute) and node.attr.startswith("__"):
            raise ValueError("Generated plan uses a disallowed attribute")
        elif isinstance(node, (ast.AsyncFunctionDef, ast.Await, ast.AsyncFor, ast.AsyncWith)):
            raise ValueError("Generated plan must use synchronous Python")


def _bounded_step(value: object) -> dict:
    if not isinstance(value, dict) or set(value) != {"name", "script", "memory_mb", "timeout_seconds"}:
        raise ValueError("Invalid plan step fields")
    name = value["name"]
    script = value["script"]
    memory = value["memory_mb"]
    timeout = value["timeout_seconds"]
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 80:
        raise ValueError("Invalid plan step name")
    if not isinstance(script, str) or not script.strip() or len(script) > 32_768:
        raise ValueError("Invalid plan script")
    if isinstance(memory, bool) or not isinstance(memory, int) or not 64 <= memory <= 512:
        raise ValueError("Plan memory must be 64–512 MiB")
    if isinstance(timeout, bool) or not isinstance(timeout, int) or not 1 <= timeout <= 120:
        raise ValueError("Plan timeout must be 1–120 seconds")
    validate_generated_script(script)
    return {"name": name.strip(), "script": script, "memory_mb": memory, "timeout_seconds": timeout}


def make_work_plan(ask: str) -> dict:
    """Make one hosted request; never invent a plan when AI is unavailable."""
    if os.environ.get("ATLAS_AI_ENABLED") != "1":
        raise RuntimeError("Natural-language planning is not enabled")
    prompt = (
        "Convert the user's request into a small computational Python plan for an unprivileged Raspberry Pi worker. "
        "Return ONLY JSON with this exact shape: "
        '{"summary":"one sentence","steps":[{"name":"short name","script":"Python source",'
        '"memory_mb":256,"timeout_seconds":30}]}. Use 1–4 steps. Each script must be self-contained synchronous '
        "Python 3 and print its result. Use computation/data-standard-library imports only; no filesystem, network, "
        "process, shell, credential, hardware, service, package-installation, or cluster changes. Do not claim the work "
        "has run. Memory must be 64–512 and timeout 1–120. If the request needs unavailable files, hardware, external "
        "data, or system changes, instead make a plan that prints a clear explanation of what input is required.\n\n"
        "User request:\n" + redact(ask.strip(), 2_000)
    )
    try:
        raw = hosted_summary(prompt, max_tokens=1_800, result_limit=24_000).strip()
        if raw.startswith("```"):
            lines = raw.splitlines()
            if lines[0].strip().lower() in {"```", "```json"} and lines[-1].strip() == "```":
                raw = "\n".join(lines[1:-1])
        body = json.loads(raw)
        if not isinstance(body, dict) or set(body) != {"summary", "steps"}:
            raise ValueError("Invalid plan fields")
        summary = body["summary"]
        if not isinstance(summary, str) or not summary.strip() or len(summary.strip()) > 400:
            raise ValueError("Invalid plan summary")
        steps = body["steps"]
        if not isinstance(steps, list) or not 1 <= len(steps) <= MAX_PLAN_STEPS:
            raise ValueError("A plan must contain 1–4 steps")
        return {"summary": summary.strip(), "steps": [_bounded_step(step) for step in steps]}
    except (json.JSONDecodeError, RuntimeError, ValueError, TypeError) as exc:
        raise RuntimeError("NVIDIA did not return a valid bounded work plan") from exc
