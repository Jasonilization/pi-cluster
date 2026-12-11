"""Run the control plane on this Mac. It listens on localhost only."""

from __future__ import annotations

import os

import uvicorn

from atlas.app import REPO, create_app


def main() -> None:
    port = int(os.environ.get("ATLAS_PORT", "8840"))
    app = create_app()
    root = app.state.store.root
    print(f"ATLAS Control  http://127.0.0.1:{port}", flush=True)
    print(f"Password file  {root / 'admin.password'}", flush=True)
    print(f"Agent tokens   {root / 'agents'} (one per node)", flush=True)
    print(f"Repo           {REPO}", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="info")


if __name__ == "__main__":
    main()
