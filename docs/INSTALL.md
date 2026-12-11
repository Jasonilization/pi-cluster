# ATLAS easy setup

One installer per operating system. It checks prerequisites, creates a Python
virtual environment, installs packages, builds the web UI, asks which services
to enable on this machine, writes a private config (`var/install/atlas.env`),
smoke-starts the app to prove it works, and leaves you start scripts.

> **Honesty box:** the control plane, agent reporting, bounded compute worker
> and radio agent code are implemented and locally tested. No Pi deployment is
> claimed by installing this on a laptop/Mac/PC — hardware steps (imaging,
> netboot, SDR, cameras) are in `docs/ATLAS.md` phases. Hosting creation,
> service restart and the terminal stay **disabled in the UI** because their
> backends are not built yet; the wizard does not pretend otherwise.

## Prerequisites

| Tool | Needed for | Get it |
|---|---|---|
| Python 3.9+ (3.11–3.12 recommended) | everything | https://www.python.org/downloads/ |
| Node.js 18+ with npm | building the web UI once | https://nodejs.org/ |
| Git (optional, for updates) | `git pull` later | https://git-scm.com/ |

Check what you have: `python tools/atlas_setup.py --check`
(macOS/Linux: `python3 tools/atlas_setup.py --check`).

## macOS / Linux (2 minutes)

```bash
git clone https://github.com/Jasonilization/pi-cluster.git
cd pi-cluster
./install.sh
```

`install.sh` creates `.venv/`, installs `requirements-atlas.txt`, runs
`npm ci && npm run build` in `web/`, then opens the configuration wizard.
If Node is missing it offers Homebrew (`brew install node`) / apt
(`sudo apt-get install nodejs npm`) installs; distro Node older than 18 will
be rejected with upgrade instructions.

Non-interactive example:

```bash
./install.sh --yes --bind 127.0.0.1 --port 8840
```

## Windows (exe, bat, or PowerShell)

Easiest: download `atlas-setup.exe` from the GitHub Release and put it in the
`pi-cluster` folder, then double-click it. It checks for Python/Node and runs
the same wizard. (`--check` mode prints prerequisites without installing.)

Equivalents without the exe:

```powershell
# PowerShell (from the pi-cluster folder)
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

```bat
:: or double-click install.bat
install.bat --yes --port 8840
```

If Node is missing, the installer prints the one-liner:
`winget install OpenJS.NodeJS.LTS`, then re-run from a fresh terminal.
`install.bat` is the double-click equivalent of the exe and needs no download.

## The wizard, question by question

| Question | Default | What it writes |
|---|---|---|
| Localhost only? | **Yes** | `ATLAS_HOST=127.0.0.1`. “No” binds `0.0.0.0` (whole LAN) — only on a trusted network/VPN. |
| Port | `8840` | `ATLAS_PORT` |
| Admin username | `jason` | `ATLAS_ADMIN_USERNAME` (used only on first start) |
| Set admin password now? | No → random generated | `ATLAS_ADMIN_PASSWORD` in the private env file, removed after first start once hashed into the database |
| Node agent on this machine? | No | `ATLAS_NODE_NAME` + `ATLAS_ENDPOINT`; token copied from the control plane |
| Compute worker (pi-iota only) | No | `ATLAS_COMPUTE_ENABLE=1` — bounded subprocess worker, see `docs/ATLAS.md` |
| Radio (pi-beta only) | No | `ATLAS_RADIO_ENABLE=1` — needs the RTL-SDR + audio hardware |
| NVIDIA planning/summaries | No | `ATLAS_AI_ENABLED=1` + `NVIDIA_API_KEY` (control plane only, mode-0600 file, never sent to worker Pis) |
| Public domain | blank | shown in Settings as info only |
| Auto-start service | none | generates a systemd unit / launchd plist / Windows scheduled-task script under `var/install/` (or `register-atlas-service.ps1`) with the exact install commands printed |

Hosting, service-restart and terminal controls are **not** wizard options
because those backends do not exist yet — they remain disabled in the UI.

## After install

```bash
# macOS / Linux
./start-atlas.sh          # control plane UI + API
./start-agent.sh          # only if you enabled an agent (reporting/compute/radio)

# Windows
.\start-atlas.ps1         # or double-click start-atlas.bat
```

Open `http://127.0.0.1:8840` (or your chosen port). Sign in as your admin
user; the password is in `var/atlas/admin.password` (mode 0600, git-ignored)
unless you set one in the wizard. Agent tokens live in `var/atlas/agents/`,
one private file per node.

Wallpapers: Settings → **Wallpaper, ambient & UI colour**. No images ship in
the repo. Put your own files in `web/public/mine/` (git-ignored) or use
“Use your own wallpaper” — uploads stay in your browser only, and the
gradient + main UI accent follow whichever image you pick.

## Updating

```bash
git pull
./install.sh --yes        # reuses .venv and rebuilds the UI
```

## Uninstall

```bash
python3 tools/atlas_setup.py --uninstall            # removes .venv, web build, start scripts, var/install/
python3 tools/atlas_setup.py --uninstall --yes --purge-data   # also deletes var/atlas (database + credentials!)
```

## Troubleshooting

- **“port already in use”** — pick another `--port`, or stop the old instance (`./start-atlas.sh` from another terminal / Ctrl-C).
- **Node too old / missing** — upgrade to Node ≥ 18 (nodejs.org, Homebrew, or NodeSource for Debian/Ubuntu), then re-run the installer.
- **Python not found (Windows)** — install from python.org and tick *“Add python.exe to PATH”*, open a fresh terminal, re-run `.\install.bat`.
- **Can’t reach it from another device** — you bound `127.0.0.1` (the safe default). Re-run the wizard and answer “No” to localhost-only, or edit `ATLAS_HOST=0.0.0.0` in `var/install/atlas.env`. Only do this on a trusted LAN/VPN; never port-forward the login page to the internet.
- **Smoke start failed** — the installer prints the server output. Common cause: an old `var/atlas` database from another checkout (`ATLAS_ROOT` in `atlas.env` points at it). Move it aside and re-run.
- **Change the admin password later** — there is no in-UI password change yet. Stop the server, then regenerate the hash:
  `python3 -c "from atlas.store import hash_password; import secrets; s=secrets.token_hex(16); print(s, hash_password('NEW-PASSWORD', s))"`
  and update the `users` row in `var/atlas/atlas.db` with sqlite3 using those two values. The preset-at-first-setup wizard path above is the easy route.

## Security notes

- Config with secrets lives in `var/install/atlas.env` (mode 0600, git-ignored). Nothing secret is committed.
- The NVIDIA key, agent tokens and admin password never leave this machine except as designed (agent → control plane on your LAN).
- No wallpapers are bundled. Files you add under `web/public/mine/` are git-ignored by design — a fresh clone simply doesn't have those entries until you add files or use the upload button (missing thumbnails hide themselves).
