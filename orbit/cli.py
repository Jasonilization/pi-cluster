"""Commands used by the cluster timers and by hand."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone

from orbit import agents, sense, station
from orbit.config import hostname, load_cluster, roles_for
from orbit.dashboard import serve
from orbit.db import connect, iso, upsert_node, utcnow
from orbit.station import probe_rtlsdr


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="orbit", description="Project Orbit on the Pi cluster")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    sub.add_parser("discover")
    sub.add_parser("schedule")
    sub.add_parser("dispatch")
    sub.add_parser("report")
    sub.add_parser("retain")
    sub.add_parser("retest")
    dash = sub.add_parser("dashboard")
    dash.add_argument("--host")
    dash.add_argument("--port", type=int)
    args = parser.parse_args(argv)
    if args.cmd == "status":
        print(json.dumps(_status(), indent=2))
    elif args.cmd == "discover":
        local = sense.discover_local()
        local["lan"] = sense.lan_names()
        print(json.dumps(local, indent=2))
    elif args.cmd == "schedule":
        print(json.dumps({"tle": station.update_tles(), "plan": station.plan()}, indent=2))
    elif args.cmd == "dispatch":
        print(json.dumps(dispatch(), indent=2))
    elif args.cmd == "report":
        print(json.dumps({"report": agents.daily_report(), "engineering": agents.engineering_review()}, indent=2))
    elif args.cmd == "retain":
        print(json.dumps(station.apply_retention(), indent=2))
    elif args.cmd == "retest":
        print(json.dumps(retest(), indent=2))
    elif args.cmd == "dashboard":
        cluster = load_cluster()
        serve(args.host or cluster["dashboard_host"], args.port or cluster["dashboard_port"])
    return 0


def dispatch() -> dict:
    node = hostname()
    roles = roles_for(node)
    _heartbeat(node, roles)
    result = {"node": node, "roles": roles}
    if "scheduler" in roles:
        result["tle"] = station.update_tles()
        result["plan"] = station.plan()
    if "sdr" in roles:
        result["capture"] = station.capture_due(node)
    if "camera" in roles:
        result["camera"] = sense.camera_due(node)
    if "process" in roles:
        day = datetime.now(timezone.utc).strftime("%Y%m%d")
        result["timelapse"] = {
            name: sense.build_timelapse(name, day) for name in ("pi-gamma", "pi-delta")
        }
    if "agents" in roles:
        from orbit.config import archive_root

        stamp = datetime.now(timezone.utc).strftime("%Y%m%d")
        report_path = archive_root() / "reports" / f"{stamp}.md"
        if not report_path.exists():
            result["report"] = agents.daily_report()
            result["engineering"] = agents.engineering_review()
            result["retention"] = station.apply_retention()
    return result


def _heartbeat(node: str, roles: list[str]) -> None:
    payload = {
        "hostname": node,
        "roles": roles,
        "cpu_count": os.cpu_count(),
        "temperature_c": sense._temperature(),
        "sdr": probe_rtlsdr() if "sdr" in roles else {"present": False, "detail": "sdr role is not on this node"},
    }
    with connect() as con:
        upsert_node(con, node, payload, iso(utcnow()))


def retest() -> dict:
    """Run the local tests. A fixture decode waits until SatDump and a recording exist."""
    from orbit.config import REPO, archive_root

    completed = subprocess.run(
        [sys.executable, "-m", "unittest", "tests.test_orbit"],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
    )
    fixtures = [path for path in (archive_root() / "fixtures").glob("*") if path.is_file()]
    summary = {
        "unit_tests": "passed" if completed.returncode == 0 else "failed",
        "fixtures": len(fixtures),
        "satdump": shutil_which("satdump"),
        "fixture_decode": "not_run",
    }
    if fixtures and not summary["satdump"]:
        summary["fixture_decode"] = "satdump_missing"
    elif not fixtures:
        summary["fixture_decode"] = "no_fixtures"
    text = completed.stdout + "\n" + completed.stderr
    path = archive_root() / "reports" / f"retest-{utcnow().strftime('%Y%m%dT%H%M%SZ')}.log"
    path.write_text(text)
    summary["log"] = str(path)
    return summary


def shutil_which(name: str) -> bool:
    import shutil

    return shutil.which(name) is not None


def _status() -> dict:
    with connect() as con:
        passes = con.execute("SELECT COUNT(*) AS n FROM passes").fetchone()["n"]
        observations = con.execute("SELECT COUNT(*) AS n FROM observations").fetchone()["n"]
    return {"hostname": hostname(), "roles": roles_for(), "passes": passes, "observations": observations}
