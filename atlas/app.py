"""ATLAS HTTP API. Readings come from agents. Planned actions stay refused."""

from __future__ import annotations

import os
import shutil
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

from typing import Literal, Optional

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from atlas.catalog import COMPUTE_NODE, LAST_SWEEP, NODE_BY_NAME, NODES, ONLINE_SECONDS, SERVICES
from atlas.orbit_read import read_orbit
from atlas.store import Store, utcnow
from atlas.summary import make_summary
from atlas.work import MAX_PLAN_STEPS, make_work_plan

REPO = Path(__file__).resolve().parents[1]
DIST = REPO / "web" / "dist"


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(InputModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=512)


class DiskReading(InputModel):
    mount: str = Field(min_length=1, max_length=255)
    used: int = Field(ge=0)
    total: int = Field(ge=0)


class NetworkReading(InputModel):
    name: str = Field(min_length=1, max_length=64)
    rx_bytes: int = Field(ge=0)
    tx_bytes: int = Field(ge=0)


class ServiceReading(InputModel):
    name: str = Field(min_length=1, max_length=128)
    status: Literal["active", "inactive", "failed", "running", "unreported"]


class ImpulseEvent(InputModel):
    at: str = Field(min_length=20, max_length=40)
    frequency_hz: float = Field(gt=0, le=2_000_000_000, allow_inf_nan=False)
    level_db: float = Field(ge=-100, le=200, allow_inf_nan=False)


class RadioReport(InputModel):
    available: bool = False
    status: Literal["unavailable", "unreported", "idle", "playing", "failed", "stopping"] = "unreported"
    frequency_hz: Optional[float] = Field(default=None, ge=87_500_000, le=108_000_000, allow_inf_nan=False)
    audio_output: str = Field(default="3.5 mm headphone jack (ALSA plughw:Headphones,0)", max_length=160)
    reason: Optional[str] = Field(default=None, max_length=300)


class LightningReport(InputModel):
    available: bool = False
    status: Literal["unavailable", "unreported", "idle", "detecting", "failed", "stopping"] = "unreported"
    events: list[ImpulseEvent] = Field(default_factory=list, max_length=32)
    note: str = Field(default="Observed RF impulses only; not lightning or storm prediction.", max_length=400)


class ActionResult(InputModel):
    id: str = Field(pattern=r"^[a-f0-9]{32}$")
    ok: bool
    error: Optional[str] = Field(default=None, max_length=300)


class Report(InputModel):
    node: str = Field(min_length=1, max_length=40)
    hostname: str = Field(min_length=1, max_length=255)
    model: str = Field(min_length=1, max_length=255)
    os: str = Field(min_length=1, max_length=255)
    cpu_percent: Optional[float] = Field(default=None, ge=0, le=100, allow_inf_nan=False)
    memory_used: int = Field(ge=0)
    memory_total: int = Field(ge=0)
    temperature_c: Optional[float] = Field(default=None, ge=-100, le=200, allow_inf_nan=False)
    uptime_seconds: float = Field(ge=0, allow_inf_nan=False)
    disks: list[DiskReading] = Field(default_factory=list, max_length=24)
    net: list[NetworkReading] = Field(default_factory=list, max_length=32)
    services: list[ServiceReading] = Field(default_factory=list, max_length=64)
    offers_compute: bool = False
    radio: Optional[RadioReport] = None
    lightning: Optional[LightningReport] = None
    action_results: list[ActionResult] = Field(default_factory=list, max_length=4)


class SummaryIn(InputModel):
    question: str = Field(default="", max_length=300)


class RadioPlay(InputModel):
    frequency_hz: float = Field(ge=87_500_000, le=108_000_000, allow_inf_nan=False)


class WorkRequest(InputModel):
    ask: str = Field(min_length=1, max_length=2_000)


class WorkerCompletion(InputModel):
    status: Literal["completed", "failed"]
    log: str = Field(default="", max_length=65_536)
    result: Optional[str] = Field(default=None, max_length=16_000)


class JobIn(InputModel):
    name: str = Field(min_length=1, max_length=80)
    runtime: str
    script: str = Field(min_length=1, max_length=32768)
    memory_mb: int = Field(default=256, ge=64, le=512)
    timeout_seconds: int = Field(default=30, ge=1, le=120)


def create_app(root: Path | None = None) -> FastAPI:
    base = Path(root) if root else Path(os.environ.get("ATLAS_ROOT", REPO / "var" / "atlas"))
    store = Store(base)
    store.ensure()
    app = FastAPI(title="ATLAS", version="0.1.0")
    app.state.store = store
    app.state.failures = {}
    app.state.summary_requests = {}
    store.add_activity("atlas", "start", "Control plane process started")

    def bearer(request: Request) -> str:
        header = request.headers.get("authorization", "")
        if not header.lower().startswith("bearer "):
            raise HTTPException(status_code=401, detail="Sign in required")
        return header.split(" ", 1)[1].strip()

    def admin(request: Request) -> str:
        row = store.token_kind(bearer(request))
        if row is None or row["kind"] != "admin":
            raise HTTPException(status_code=401, detail="Sign in required")
        return row["username"]

    def agent(request: Request) -> str:
        row = store.token_kind(bearer(request))
        if row is None or row["kind"] != "agent" or not row["username"]:
            raise HTTPException(status_code=401, detail="A node-scoped agent token is required")
        return str(row["username"])

    @app.get("/api/v1/health")
    def health() -> dict:
        return {"ok": True}

    @app.post("/api/v1/auth/login")
    def login(body: Login, request: Request) -> dict:
        now = datetime.now(timezone.utc).timestamp()
        key = request.client.host if request.client else "local"
        attempts = [stamp for stamp in app.state.failures.get(key, []) if now - stamp < 600]
        if len(attempts) >= 8:
            raise HTTPException(status_code=429, detail="Too many refusals. Wait and try again.")
        if not store.check_password(body.username, body.password):
            attempts.append(now)
            app.state.failures[key] = attempts
            store.add_activity(body.username, "login refused", "Password did not match")
            raise HTTPException(status_code=401, detail="That password was refused")
        app.state.failures[key] = []
        store.add_activity(body.username, "login", "Signed in")
        return {"token": store.issue_admin_token(body.username), "username": body.username}

    @app.post("/api/v1/auth/logout")
    def logout(request: Request, username: str = Depends(admin)) -> dict:
        store.revoke(bearer(request))
        store.add_activity(username, "logout", "Signed out")
        return {"ok": True}

    @app.get("/api/v1/overview")
    def overview(_: str = Depends(admin)) -> dict:
        nodes = [_node(store, item["name"]) for item in NODES]
        online = [item for item in nodes if item["status"] == "online"]
        cpu_values = [item["cpu_percent"] for item in online if item["cpu_percent"] is not None]
        mem_used = [item["memory_used"] for item in online if item["memory_used"] is not None]
        mem_total = [item["memory_total"] for item in online if item["memory_total"] is not None]
        notices = []
        if not online:
            notices.append({"level": "info", "text": "No agent has reported. All nine nodes are offline."})
        return {
            "nodes_total": len(nodes),
            "online": len(online),
            "offline": len(nodes) - len(online),
            "cpu_percent": round(sum(cpu_values) / len(cpu_values), 1) if cpu_values else None,
            "memory_used": sum(mem_used) if mem_used else None,
            "memory_total": sum(mem_total) if mem_total else None,
            "network_bps": _cluster_rate(store),
            "jobs_active": sum(1 for job in store.jobs() if job["status"] in {"queued", "running"}),
            "apps": 0,
            "notices": notices,
            "activity": store.activity(8),
            "nodes": nodes,
        }

    @app.get("/api/v1/nodes")
    def nodes(_: str = Depends(admin)) -> dict:
        return {"nodes": [_node(store, item["name"]) for item in NODES]}

    @app.get("/api/v1/nodes/{name}")
    def node_detail(name: str, _: str = Depends(admin)) -> dict:
        if name not in NODE_BY_NAME:
            raise HTTPException(status_code=404, detail="Unknown node")
        samples = store.samples(name, 60)
        public = []
        for index, item in enumerate(samples):
            row = _public_sample(item)
            row["network_bps"] = _rate(samples[: index + 1])
            public.append(row)
        online = _fresh(store.latest().get(name))
        return {"node": _node(store, name), "samples": public, "rate_bps": _rate(samples) if online else None}

    @app.get("/api/v1/network")
    def network(_: str = Depends(admin)) -> dict:
        return {
            "sweep": LAST_SWEEP,
            "dns": {
                "dhcp": "router",
                "apartment": "pi-epsilon",
                "spare": "pi-zeta",
                "alpha_dnsmasq": "port 0, TFTP proxy only",
            },
            "nodes": [_node(store, item["name"]) for item in NODES],
            "throughput_bps": _cluster_rate(store),
            "tunnel": "not configured",
            "public": [],
        }

    @app.get("/api/v1/services")
    def services(_: str = Depends(admin)) -> dict:
        latest = store.latest()
        rows = []
        for spec in SERVICES:
            reported = _service_status(latest, spec)
            rows.append({**spec, "status": reported or "unreported"})
        return {"services": rows}

    @app.post("/api/v1/services/{name}/restart")
    def restart_service(name: str, _: str = Depends(admin)) -> dict:
        if name not in {item["name"] for item in SERVICES}:
            raise HTTPException(status_code=404, detail="Unknown service")
        raise HTTPException(status_code=409, detail="Service actions are phase 4 and are not available yet.")

    @app.get("/api/v1/storage")
    def storage(_: str = Depends(admin)) -> dict:
        alpha = _node(store, "pi-alpha")
        samba = next((item for item in alpha["services"] if item["name"] == "smbd"), None)
        return {
            "alpha": alpha,
            "disks": alpha["disks"] if alpha["status"] == "online" else [],
            "shares": [{"name": "nas", "path": "/srv/nas", "status": samba["status"] if samba else "unreported"}],
            "backup": {"last_success": None, "status": "no backup device"},
        }

    @app.post("/api/v1/summary")
    def summary(body: SummaryIn, username: str = Depends(admin)) -> dict:
        now = datetime.now(timezone.utc).timestamp()
        recent = [stamp for stamp in app.state.summary_requests.get(username, []) if now - stamp < 60]
        if len(recent) >= 6:
            raise HTTPException(status_code=429, detail="Summary request limit reached. Try again in a minute.")
        recent.append(now)
        app.state.summary_requests[username] = recent
        nodes = [_node(store, item["name"]) for item in NODES]
        return make_summary(nodes, store.jobs(), store.activity(30), body.question)

    @app.get("/api/v1/radio")
    def radio(_: str = Depends(admin)) -> dict:
        return _radio_state(store)

    @app.post("/api/v1/radio/play")
    def radio_play(body: RadioPlay, username: str = Depends(admin)) -> dict:
        return _queue_radio_action(store, username, "radio.play", {"frequency_hz": body.frequency_hz})

    @app.post("/api/v1/radio/stop")
    def radio_stop(username: str = Depends(admin)) -> dict:
        return _queue_radio_action(store, username, "radio.stop", {})

    @app.get("/api/v1/lightning")
    def lightning(_: str = Depends(admin)) -> dict:
        return _lightning_state(store)

    @app.post("/api/v1/lightning/start")
    def lightning_start(username: str = Depends(admin)) -> dict:
        return _queue_radio_action(store, username, "lightning.start", {})

    @app.post("/api/v1/lightning/stop")
    def lightning_stop(username: str = Depends(admin)) -> dict:
        return _queue_radio_action(store, username, "lightning.stop", {})

    @app.get("/api/v1/scientific")
    def scientific(_: str = Depends(admin)) -> dict:
        return _orbit_bundle()

    @app.get("/api/v1/dashboard")
    def dashboard(_: str = Depends(admin)) -> dict:
        nodes = [_node(store, item["name"]) for item in NODES]
        orbit = _orbit_bundle()
        by_name = {item["name"]: item for item in nodes}
        def camera(node_name: str) -> dict:
            node = by_name[node_name]
            still = next((row for row in orbit["cameras"] if row.get("node") == node_name and row.get("image_url")), None)
            return {
                "node": node_name,
                "status": node["status"],
                "live": False,
                "still_url": still["image_url"] if still else None,
                "taken_at": still.get("taken_at") if still else None,
            }
        latest = next((row for row in orbit["observations"] if row.get("image_url")), None)
        return {
            "online": sum(1 for item in nodes if item["status"] == "online"),
            "nodes_total": len(nodes),
            "nodes": nodes,
            "notices": [] if any(item["status"] == "online" for item in nodes) else [
                {"level": "info", "text": "No agent has reported. Pass times still come from the stored TLEs. Images appear only after a node stores a file."}
            ],
            "satellite": {
                "sdr": _radio_state(store)["status"],
                "image_url": latest["image_url"] if latest else None,
                "taken_at": latest.get("started_at") if latest else None,
                "name": latest.get("name") if latest else None,
                "passes": orbit["passes"],
                "tles": orbit.get("tles") or [],
            },
            "cameras": {"gamma": camera("pi-gamma"), "delta": camera("pi-delta")},
            "timelapse": {"status": "ready" if orbit["timelapses"] else "unreported", "clips": orbit["timelapses"]},
            "jobs": store.jobs()[:8],
            "activity": store.activity(8),
        }

    @app.get("/api/v1/media/observation/{observation_id}")
    def observation_image(observation_id: int, _: str = Depends(admin)) -> FileResponse:
        path = _observation_file(observation_id)
        if path is None:
            raise HTTPException(status_code=404, detail="No image for that observation")
        return FileResponse(path)

    @app.get("/api/v1/media/camera")
    def camera_still(at: str, node: str, _: str = Depends(admin)) -> FileResponse:
        if node not in {"pi-gamma", "pi-delta"}:
            raise HTTPException(status_code=404, detail="Unknown camera node")
        for row in _orbit_bundle()["cameras"]:
            if row.get("taken_at") == at and row.get("node") == node and row.get("path"):
                path = Path(row["path"])
                if path.is_file() and _inside_archive(path):
                    return FileResponse(path)
        raise HTTPException(status_code=404, detail="No still for that node and time")

    @app.get("/api/v1/media/timelapse/{name}")
    def timelapse_file(name: str, _: str = Depends(admin)) -> FileResponse:
        path = _timelapse_file(name)
        if path is None:
            raise HTTPException(status_code=404, detail="No timelapse with that name")
        return FileResponse(path)

    @app.get("/api/v1/hosting")
    def hosting(_: str = Depends(admin)) -> dict:
        return {
            "apps": [],
            "create": "planned",
            "domain": os.environ.get("ATLAS_DOMAIN") or None,
            "reason": "Phase 5. No domain is published, and theta has not reported.",
        }

    @app.post("/api/v1/hosting/apps")
    def create_app_route(_: str = Depends(admin)) -> dict:
        raise HTTPException(status_code=409, detail="Application hosting is phase 5 and is not available yet.")

    @app.get("/api/v1/terminal")
    def terminal(_: str = Depends(admin)) -> dict:
        return {"execute": "planned", "reason": "Phase 4. Commands are refused until an allowlist exists."}

    @app.post("/api/v1/terminal")
    def run_terminal(_: str = Depends(admin)) -> dict:
        raise HTTPException(status_code=409, detail="Remote commands are refused.")

    @app.get("/api/v1/activity")
    def activity(_: str = Depends(admin)) -> dict:
        return {"events": store.activity(80)}

    @app.get("/api/v1/settings")
    def settings(_: str = Depends(admin)) -> dict:
        return {
            "admin": store.admin_username() or os.environ.get("ATLAS_ADMIN_USERNAME") or "jason",
            "listen": os.environ.get("ATLAS_HOST") or "127.0.0.1",
            "agent_token_directory": store.agent_dir.name,
            "agent_tokens": "one private token per node",
            "domain": os.environ.get("ATLAS_DOMAIN") or None,
            "cloudflare": "configured" if os.environ.get("CLOUDFLARE_API_TOKEN") else "not configured",
            "tailscale": "installed" if shutil.which("tailscale") else "not installed",
            "authentik": "not configured",
            "forgejo": "not installed",
            "work_planning": (
                "NVIDIA configured"
                if os.environ.get("ATLAS_AI_ENABLED") == "1" and os.environ.get("NVIDIA_API_KEY")
                else "disabled"
            ),
        }

    @app.post("/api/v1/agents/report")
    def report(body: Report, agent_node: str = Depends(agent)) -> dict:
        if body.node not in NODE_BY_NAME:
            raise HTTPException(status_code=422, detail="Unknown node")
        if body.node != agent_node:
            raise HTTPException(status_code=403, detail="This agent token belongs to a different node")
        if body.memory_total and body.memory_used > body.memory_total:
            raise HTTPException(status_code=422, detail="Memory reading is larger than the machine")
        for event in (body.lightning.events if body.lightning else []):
            try:
                datetime.fromisoformat(event.at.replace("Z", "+00:00"))
            except ValueError as exc:
                raise HTTPException(status_code=422, detail="Impulse event time is invalid") from exc
        for result in body.action_results:
            store.complete_action(body.node, result.id, result.ok, result.error)
        payload = body.model_dump(exclude={"action_results"})
        payload["offers_compute"] = bool(body.offers_compute and body.node == COMPUTE_NODE)
        if body.node != "pi-beta":
            payload["radio"] = None
            payload["lightning"] = None
        previous = store.latest().get(body.node)
        store.add_sample(body.node, payload)
        if not _fresh(previous):
            store.add_activity("agent", "report", f"{body.node} reported")
        return {"ok": True, "commands": "refused", "actions": store.pending_actions(body.node)}

    @app.post("/api/v1/work/plans", status_code=201)
    def create_work_plan(body: WorkRequest, username: str = Depends(admin)) -> dict:
        if not body.ask.strip():
            raise HTTPException(status_code=422, detail="Describe the work you want planned.")
        if os.environ.get("ATLAS_AI_ENABLED") != "1":
            raise HTTPException(
                status_code=409,
                detail="Set ATLAS_AI_ENABLED=1 and NVIDIA_API_KEY on the control plane to enable work planning.",
            )
        now = datetime.now(timezone.utc).timestamp()
        recent = [stamp for stamp in app.state.summary_requests.get(username, []) if now - stamp < 60]
        if len(recent) >= 6:
            raise HTTPException(status_code=429, detail="AI request limit reached. Try again in a minute.")
        recent.append(now)
        app.state.summary_requests[username] = recent
        try:
            generated = make_work_plan(body.ask)
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail="NVIDIA did not return a valid bounded work plan.") from exc
        if not 1 <= len(generated["steps"]) <= MAX_PLAN_STEPS:
            raise HTTPException(status_code=502, detail="NVIDIA returned too many work steps.")
        plan = {
            "id": uuid.uuid4().hex[:12],
            "owner": username,
            "ask": body.ask.strip(),
            "summary": generated["summary"],
            "source": "NVIDIA approved endpoint",
            "steps": generated["steps"],
            "status": "draft",
            "created_at": utcnow(),
            "queued_at": None,
        }
        store.add_work_plan(plan)
        store.add_activity(username, "work plan", plan["id"])
        return plan

    @app.post("/api/v1/work/plans/{plan_id}/queue", status_code=201)
    def queue_work_plan(plan_id: str, username: str = Depends(admin)) -> dict:
        try:
            jobs = store.queue_work_plan(plan_id, username)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if jobs is None:
            raise HTTPException(status_code=404, detail="Unknown work plan")
        store.add_activity(username, "work queue", f"{plan_id}: {len(jobs)} job(s)")
        return {"plan_id": plan_id, "jobs": jobs}

    @app.post("/api/v1/worker/jobs/claim")
    def claim_worker_job(agent_node: str = Depends(agent)) -> dict:
        if agent_node != COMPUTE_NODE:
            raise HTTPException(status_code=403, detail="Only the pi-iota agent can claim compute work")
        job = store.claim_job(agent_node)
        return {"job": job}

    @app.post("/api/v1/worker/jobs/{job_id}/complete")
    def complete_worker_job(
        job_id: str, body: WorkerCompletion, agent_node: str = Depends(agent)
    ) -> dict:
        if agent_node != COMPUTE_NODE:
            raise HTTPException(status_code=403, detail="Only the pi-iota agent can complete compute work")
        job = store.finish_job(job_id, agent_node, body.status, body.log, body.result)
        if job is None:
            raise HTTPException(status_code=409, detail="Job is not running on this worker")
        store.add_activity(agent_node, f"job {job['status']}", job_id)
        return job

    @app.get("/api/v1/jobs")
    def list_jobs(_: str = Depends(admin)) -> dict:
        return {"jobs": store.jobs()}

    @app.post("/api/v1/jobs", status_code=201)
    def submit_job(body: JobIn, username: str = Depends(admin)) -> dict:
        if body.runtime != "python":
            raise HTTPException(status_code=422, detail="Only a Python runtime is accepted")
        now = utcnow()
        job = {
            "id": uuid.uuid4().hex[:12],
            "name": body.name,
            "owner": username,
            "runtime": body.runtime,
            "script": body.script,
            "memory_mb": body.memory_mb,
            "timeout_seconds": body.timeout_seconds,
            "status": "queued",
            "created_at": now,
            "updated_at": now,
        }
        store.add_job(job)
        store.add_activity(username, "job submit", job["id"])
        saved = store.job(job["id"])
        assert saved is not None
        return saved

    @app.get("/api/v1/jobs/{job_id}")
    def get_job(job_id: str, _: str = Depends(admin)) -> dict:
        job = store.job(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Unknown job")
        return job

    @app.post("/api/v1/jobs/{job_id}/cancel")
    def cancel_job(job_id: str, username: str = Depends(admin)) -> dict:
        job = store.job(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Unknown job")
        if job["status"] != "queued":
            raise HTTPException(status_code=409, detail="Only queued jobs can be cancelled; running jobs end or time out.")
        if not store.cancel_queued_job(job_id):
            raise HTTPException(status_code=409, detail="The job was claimed before it could be cancelled.")
        store.add_activity(username, "job cancel", job_id)
        saved = store.job(job_id)
        assert saved is not None
        return saved

    @app.get("/api/v1/jobs/{job_id}/logs")
    def job_logs(job_id: str, _: str = Depends(admin)) -> dict:
        job = store.job(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Unknown job")
        return {"worker": job["worker"], "lines": job["log"].splitlines() if job["log"] else []}

    @app.get("/api/v1/jobs/{job_id}/results")
    def job_results(job_id: str, _: str = Depends(admin)) -> dict:
        job = store.job(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Unknown job")
        return {"ready": job["status"] == "completed", "result": job["result"]}

    @app.get("/api/v1/workers")
    def workers(_: str = Depends(admin)) -> dict:
        latest = store.latest()
        found = []
        for name, sample in latest.items():
            if _fresh(sample) and sample.get("offers_compute") and name == COMPUTE_NODE:
                found.append({"name": name, "status": "online"})
        return {"workers": found}

    if (DIST / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    if (DIST / "index.html").is_file():
        @app.get("/{path:path}")
        def spa(path: str) -> FileResponse:
            if path == "api" or path.startswith("api/"):
                raise HTTPException(status_code=404, detail="API route not found")
            root = DIST.resolve()
            target = (root / path).resolve()
            if path and (target == root or root not in target.parents):
                raise HTTPException(status_code=404, detail="File not found")
            if path and target.is_file():
                return FileResponse(target)
            return FileResponse(root / "index.html")

    return app


def _orbit_db() -> Path:
    configured = os.environ.get("ATLAS_ORBIT_DB")
    return Path(configured) if configured else REPO / "var" / "orbit" / "orbit.db"


def _archive_root() -> Path:
    database = _orbit_db()
    return database.parent if database.is_file() else REPO / "var" / "orbit"


def _orbit_bundle() -> dict:
    database = _orbit_db()
    bundle = read_orbit(database if database.is_file() else None)
    for row in bundle["observations"]:
        row["image_url"] = f"/api/v1/media/observation/{row['id']}" if row.get("preview_path") or row.get("image_path") else None
    for row in bundle["cameras"]:
        row["image_url"] = (
            f"/api/v1/media/camera?at={quote(row['taken_at'])}&node={quote(str(row.get('node') or ''))}"
            if row.get("path") else None
        )
    clips = []
    folder = _archive_root() / "timelapse"
    if folder.is_dir():
        for path in sorted(folder.glob("*.mp4"), reverse=True)[:8]:
            clips.append({"name": path.name, "url": f"/api/v1/media/timelapse/{path.name}"})
    bundle["timelapses"] = clips
    bundle["tles"] = _stored_tles()
    return bundle


def _stored_tles() -> list[dict]:
    database = _orbit_db()
    if not database.is_file():
        return []
    conn = sqlite3.connect(f"file:{database}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        return [dict(row) for row in conn.execute("SELECT norad, name, fetched_at FROM tle ORDER BY norad")]
    except sqlite3.Error:
        return []
    finally:
        conn.close()


def _inside_archive(path: Path) -> bool:
    root = _archive_root().resolve()
    try:
        resolved = path.resolve()
    except OSError:
        return False
    return resolved == root or root in resolved.parents


def _observation_file(observation_id: int) -> Path | None:
    database = _orbit_db()
    if not database.is_file():
        return None
    conn = sqlite3.connect(f"file:{database}?mode=ro", uri=True)
    try:
        row = conn.execute(
            "SELECT image_path, preview_path FROM observations WHERE id = ?",
            (observation_id,),
        ).fetchone()
    except sqlite3.Error:
        return None
    finally:
        conn.close()
    if row is None:
        return None
    for raw in (row[1], row[0]):
        if not raw:
            continue
        path = Path(raw)
        if path.is_file() and _inside_archive(path):
            return path
    return None


def _timelapse_file(name: str) -> Path | None:
    if "/" in name or name.startswith("."):
        return None
    path = _archive_root() / "timelapse" / name
    if path.suffix.lower() != ".mp4" or not path.is_file() or not _inside_archive(path):
        return None
    return path


def _radio_state(store: Store) -> dict:
    sample = store.latest().get("pi-beta")
    reported = (sample or {}).get("radio") if _fresh(sample) else None
    if not isinstance(reported, dict):
        return {
            "available": False,
            "status": "unreported",
            "node": "pi-beta",
            "frequency_hz": None,
            "audio_output": "3.5 mm headphone jack (ALSA plughw:Headphones,0)",
            "reason": "pi-beta has not reported a verified receiver capability.",
        }
    return {
        "available": bool(reported.get("available")),
        "status": str(reported.get("status") or "unreported"),
        "node": "pi-beta",
        "frequency_hz": reported.get("frequency_hz"),
        "audio_output": str(reported.get("audio_output") or "Not reported"),
        "reason": reported.get("reason"),
    }


def _lightning_state(store: Store) -> dict:
    sample = store.latest().get("pi-beta")
    fresh = _fresh(sample)
    reported = (sample or {}).get("lightning") or {}
    if not isinstance(reported, dict):
        reported = {}
    events = reported.get("events")
    events = events if isinstance(events, list) else []
    note = str(reported.get("note") or "Observed RF impulses only; not lightning or storm prediction.")
    if not fresh:
        note += " No fresh detector report is available."
    return {
        "available": bool(fresh and reported.get("available")),
        "status": str(reported.get("status") or "unreported") if fresh else "unreported",
        "node": "pi-beta",
        "events": events[:32],
        "correlations": _camera_correlations(events[:32]),
        "note": note,
    }


def _queue_radio_action(store: Store, username: str, kind: str, payload: dict) -> dict:
    state = _lightning_state(store) if kind.startswith("lightning.") else _radio_state(store)
    if not state["available"]:
        raise HTTPException(status_code=409, detail=state.get("reason") or "The receiver is not available.")
    action = {"id": uuid.uuid4().hex, "node": "pi-beta", "kind": kind, "payload": payload}
    store.add_action(action)
    store.add_activity(username, "receiver request", f"{kind} queued for pi-beta")
    saved = store.action(action["id"])
    assert saved is not None
    return {"accepted": True, "action": saved}


def _camera_correlations(events: list[dict]) -> list[dict]:
    database = _orbit_db()
    if not events or not database.is_file():
        return []
    try:
        impulses = [(event, datetime.fromisoformat(str(event["at"]).replace("Z", "+00:00"))) for event in events]
    except (KeyError, TypeError, ValueError):
        return []
    conn = sqlite3.connect(f"file:{database}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        camera_rows = conn.execute(
            "SELECT id, node, taken_at, kind, note FROM events ORDER BY id DESC LIMIT 100"
        ).fetchall()
    except sqlite3.Error:
        return []
    finally:
        conn.close()
    correlated = []
    for event, impulse_at in impulses:
        matches = []
        for row in camera_rows:
            try:
                camera_at = datetime.fromisoformat(row["taken_at"].replace("Z", "+00:00"))
            except (TypeError, ValueError):
                continue
            if abs((impulse_at - camera_at).total_seconds()) <= 2:
                matches.append(dict(row))
        if matches:
            correlated.append({
                "impulse_at": event["at"],
                "camera_observations": matches,
                "note": "Timestamp proximity only; this does not establish a common cause or a lightning strike.",
            })
    return correlated


def _fresh(sample: dict | None) -> bool:
    if not sample or "taken_at" not in sample:
        return False
    seen = datetime.fromisoformat(sample["taken_at"])
    if seen.tzinfo is None:
        seen = seen.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - seen).total_seconds() <= ONLINE_SECONDS


def _node(store: Store, name: str) -> dict:
    spec = NODE_BY_NAME[name]
    sample = store.latest().get(name)
    online = _fresh(sample)
    live = sample if online else None
    disks = (live or {}).get("disks") or []
    return {
        "name": spec["name"],
        "letter": spec["letter"],
        "role": spec["role"],
        "plane": spec["plane"],
        "boot": spec["boot"],
        "serial": spec["serial"],
        "mac": spec["mac"],
        "status": "online" if online else "offline",
        "last_seen": sample.get("taken_at") if sample else None,
        "hostname": (live or {}).get("hostname"),
        "model": (live or {}).get("model"),
        "os": (live or {}).get("os"),
        "cpu_percent": (live or {}).get("cpu_percent"),
        "memory_used": (live or {}).get("memory_used"),
        "memory_total": (live or {}).get("memory_total"),
        "temperature_c": (live or {}).get("temperature_c"),
        "uptime_seconds": (live or {}).get("uptime_seconds"),
        "disks": disks if online else [],
        "net": ((live or {}).get("net") or []) if online else [],
        "services": ((live or {}).get("services") or []) if online else [],
    }


def _public_sample(sample: dict) -> dict:
    return {
        "taken_at": sample.get("taken_at"),
        "cpu_percent": sample.get("cpu_percent"),
        "memory_used": sample.get("memory_used"),
        "memory_total": sample.get("memory_total"),
        "temperature_c": sample.get("temperature_c"),
        "net": sample.get("net") or [],
    }


def _rate(samples: list[dict]) -> float | None:
    if len(samples) < 2:
        return None
    first, second = samples[-2], samples[-1]
    try:
        start = datetime.fromisoformat(first["taken_at"])
        end = datetime.fromisoformat(second["taken_at"])
    except (KeyError, TypeError, ValueError):
        return None
    seconds = (end - start).total_seconds()
    if seconds <= 0:
        return None
    delta = _bytes(second) - _bytes(first)
    if delta < 0:
        return None
    return round(delta / seconds, 1)


def _bytes(sample: dict) -> int:
    return sum(int(item.get("rx_bytes") or 0) + int(item.get("tx_bytes") or 0) for item in sample.get("net") or [])


def _cluster_rate(store: Store) -> float | None:
    rates = []
    for name in NODE_BY_NAME:
        rate = _rate(store.samples(name, 2))
        if rate is not None and _fresh(store.latest().get(name)):
            rates.append(rate)
    if not rates:
        return None
    return round(sum(rates), 1)


def _service_status(latest: dict, spec: dict) -> str | None:
    sample = latest.get(spec["node"])
    if not _fresh(sample) or not spec.get("unit"):
        return None
    for item in sample.get("services") or []:
        if item.get("name") == spec["unit"]:
            return str(item.get("status") or "unreported")
    return None
