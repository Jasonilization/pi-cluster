# Pi Cluster

<h3 align="center">Nine Raspberry Pis, one honest dashboard — NAS, satellite observatory, DNS pair, and bounded compute, documented as-built.</h3>

<p align="center">
  <a href="https://github.com/Jasonilization/pi-cluster/actions"><img src="https://img.shields.io/github/actions/workflow/status/Jasonilization/pi-cluster/ci.yml?branch=main&style=flat-square&label=CI" alt="CI"></a>
  <img src="https://img.shields.io/badge/nodes-9-79e2b3?style=flat-square" alt="9 nodes">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-000000?style=flat-square" alt="MIT"></a>
  <a href="https://github.com/Jasonilization/pi-cluster/releases"><img src="https://img.shields.io/badge/installer-atlas--setup.exe-333333?style=flat-square" alt="Installer"></a>
</p>

---

Nine Pi-class boards, each named by the Greek letter on its tape — **α β γ δ ε ζ η θ ι** — each with one job, all watched by a single dark control plane called **ATLAS Control**. Alpha serves the files and the shared boot disk. Beta listens to the sky with the cluster's one RTL-SDR. Gamma and delta watch through cameras. Epsilon and zeta are two independent DNS resolvers. Eta runs ATLAS itself, theta will host applications, and iota does the compute.

No cloud account, no invented telemetry. Every number in the dashboard comes from an agent report, a health check, or a stored record — and a silent node simply shows as **offline**.

> **Status, honestly:** no Pi responded to the latest hardware checks on 5 December 2026. Everything below that says *implemented* is built and tested locally (70 tests, CI green on Ubuntu/macOS/Windows); everything about disks, netboot, and live hardware is the **target layout, not an installation report**. Neither alpha's 128GB SSD nor its Hitachi 250GB HDD has been verified as imaged, attached, mounted, or healthy yet. The phase-by-phase plan is [docs/ATLAS.md](docs/ATLAS.md).

<p align="center">
  <img src="docs/ui/desktop/02-overview.png" alt="ATLAS Control overview: cluster metrics, Ask ATLAS, and the nine-node topology with Greek-letter node cards" width="760">
</p>
<p align="center"><em>Cluster overview. The topology is the cluster — boot plane on the left (α serves five netboot clients), ATLAS plane on the right (η, θ, ι on their own media), each card watermarked with its Greek letter. Offline means no agent has reported; nothing here is measured until a Pi says so.</em></p>

## Why this exists

A cluster built from spare boards only stays useful if every job can die without taking the others with it. So the rules are boring on purpose:

- **The hostname is the tape.** α is always `pi-alpha`. What a board *does* lives in `roles.txt` and can move with the dongle or the camera — if the SDR moves from beta to zeta, you move the dongle and edit one file; nobody gets re-imaged or renamed.
- **ATLAS is a guest, not the landlord.** DNS, Samba, satellite capture, and cameras keep working if the dashboard dies. Eta, theta, and iota boot from their own media and never borrow alpha's disks.
- **The dashboard refuses to pretend.** Missing backends say so and their controls don't click. RF events are observations, never predictions. A stopped agent turns its node offline instead of freezing the last number in space.

## What it does

- **ATLAS Control** — an authenticated React + TypeScript dashboard (FastAPI behind it) with the nine-node topology, live CPU/memory/temperature/network readings, historical charts with keyboard inspection, storage state, activity records, and per-node inventory. Sessions expire after 12 hours; every node authenticates with its own private token.
- **Ask ATLAS** — describe a computation in plain English on Overview or Compute. NVIDIA generates a bounded 1–4 step Python plan *on the control plane only*; you read every script and limit, and nothing queues until you separately approve it. Drafts expire in 30 minutes. The NVIDIA key never reaches a worker Pi.
- **Bounded compute on ι** — the real `pi-iota` worker runs one reviewed Python job at a time in an isolated-interpreter subprocess: stripped environment, private temp dir, separate session, CPU/wall-time/output bounds, Linux memory limits, persisted logs and results. This is subprocess isolation, **not** a container or a complete sandbox, and the docs say so.
- **Orbit archive on α** — satellite pass planning and products (one Meteor capture at a time, scheduled around the single SDR), camera stills every five minutes from γ and δ, and derived timelapses — with explicit retention windows because 128GB + 250GB is finite. No 24/7 original video by default.
- **Receive-only radio on β** — FM audio (87.5–108 MHz, headphone jack), SatDump, and atmospheric impulse detection near 30 MHz share one RTL-SDR lock and can never open the receiver simultaneously. Impulse events are *observed RF events* — correlated with camera flashes by timestamp only, never lightning predictions, strike proof, or weather warnings.
- **A DNS pair that stays apart** — ε runs Pi-hole (the apartment's DNS), ζ runs AdGuard Home as the spare resolver (its web UI is `http://pi-zeta:3000`). The router keeps DHCP; both resolvers want port 53, which is exactly why they live on different boards.
- **Adaptive wallpapers (yours, not ours)** — no images ship in this repo. Drop your own files into `web/public/mine/` on your machine (git-ignored) or use upload-your-own in Settings. The ambient gradient *and the main UI accent* — buttons, active nav, focus, meters, logo, chart lines — are sampled from whichever image you pick, verified in-browser with temporary test images.
- **Easy installer, every OS** — `./install.sh`, `.\install.ps1`, double-click `install.bat`, or `atlas-setup.exe` from Releases. One wizard checks Python/Node, builds everything, asks which services this machine should run (control plane, node agent, compute, radio, NVIDIA), writes a private config, and smoke-starts the app to prove it works. See [docs/INSTALL.md](docs/INSTALL.md).

<details>
<summary>More screenshots</summary>
<br>

<img src="docs/ui/desktop/13-settings.png" alt="Settings with the wallpaper picker, accent swatch, and upload-your-own" width="760">

<p><em>Settings → Wallpaper, ambient & UI colour, with the live sampled accent shown as a swatch. No wallpaper images ship in the repo — yours join via the git-ignored `web/public/mine/` folder or the upload button, and missing thumbnails hide themselves on a fresh clone.</em></p>

<img src="docs/ui/mobile-contact-sheet.png" alt="Every ATLAS page at mobile width" width="520">

<p><em>Every page at 390px — no horizontal scrolling, sign-out included.</em></p>

</details>

## The nine nodes

| Tape | Hostname | First role (can switch) | Boot |
|---|---|---|---|
| α | `pi-alpha` | NAS + SSD boot/state + HDD `/srv/nas` + TFTP/NFS, Orbit archive & scheduler | 128GB SSD (planned; unverified) |
| β | `pi-beta` | SatDump / the one RTL-SDR; receive-only FM, storm impulses, local speaker | NFS from α |
| γ | `pi-gamma` | Camera stills every 5 minutes | NFS from α |
| δ | `pi-delta` | Camera stills every 5 minutes | NFS from α |
| ε | `pi-epsilon` | Pi-hole (apartment DNS). Router keeps DHCP | NFS from α |
| ζ | `pi-zeta` | AdGuard Home (spare resolver) + timelapse encoding | NFS from α |
| η | `pi-eta` | ATLAS control plane | Own media. Prefer the Pi 5 |
| θ | `pi-theta` | Hosting: sites, applications, APIs | Own media |
| ι | `pi-iota` | Compute worker | Own media |

α through ζ are six planned Pi 4 4GB boards; η, θ, ι are three more (eight Pi 4s and one Pi 5 claimed in total, none confirmed by discovery yet).

## 📦 Requirements

| | |
|---|---|
| **Hardware (target)** | 9 Pi-class boards, α's 128GB SSD (OS/state) + Hitachi 250GB HDD (`/srv/nas` only), one RTL-SDR, 2 ribbon cameras, Ethernet |
| **Software** | Python 3.9+ (3.11–3.12 recommended), Node 18+ to build the UI, Raspberry Pi OS on the boards |
| **Verified locally** | ✅ 70 Python tests · web build · installer smoke start · CI green on Ubuntu + macOS + Windows |
| **Not yet verified** | ❌ any physical Pi, disk, netboot, SDR/audio/camera capture, or on-Pi deployment |

## 🚀 Installation

The full walkthrough — every wizard question explained — is **[docs/INSTALL.md](docs/INSTALL.md)**. The short version:

```bash
# macOS / Linux
git clone https://github.com/Jasonilization/pi-cluster.git
cd pi-cluster
./install.sh            # deps + web build + setup wizard + smoke start
./start-atlas.sh        # → http://127.0.0.1:8840
```

```powershell
# Windows — atlas-setup.exe from Releases, or:
.\install.bat           # double-clickable equivalent
.\start-atlas.ps1
```

Non-interactive: `./install.sh --yes --bind 127.0.0.1 --port 8840`. The wizard writes `var/install/atlas.env` (mode 0600, git-ignored) and generated `start-atlas.*` scripts; your password lands in `var/atlas/admin.password`. It can also generate a systemd unit, a launchd plist, or a Windows scheduled-task script — ask for one with `--service systemd|launchd|windows-task`.

## 💾 Storage boundaries

The two alpha disks are **not interchangeable**, and this table is the contract everything else obeys:

| Media | Planned location | Allowed use | Must not contain |
|---|---|---|---|
| 128GB SSD | α; `/`, `/tftpboot`, `/nfs`, app state | OS, applications, netboot roots, approved local container state | Bulk Samba/photo/footage/Orbit data |
| Hitachi 250GB HDD | α; mounted at `/srv/nas` | Samba bulk files, photos, footage, Orbit bulk archive | OS/netboot roots, ATLAS DB, container/K3s state, etcd |
| Local media on η/θ/ι | each node's own OS + app state | ATLAS/hosting/compute state; K3s only after suitable local media is confirmed | An assumed NFS root from either α disk |
| A different backup device | not currently verified | Independent backups + restore tests | The only copy of anything |

`/srv/nas` must resolve to the Hitachi while `/`, `/nfs`, `/tftpboot` resolve to the SSD — before netboot or any role install. A copy on either disk alone is **not** a backup.

## 🔒 Honest limitations

- **No Pi has answered yet.** Discovery, imaging, the SSD/HDD split, netboot, live telemetry, SDR reception, headphone audio, camera and satellite validation are all still to do — in that order ([docs/ATLAS.md](docs/ATLAS.md) phases).
- **Hosting creation, service restart, and the terminal are disabled in the UI** because their backends don't exist yet. Phase 4 may add allowlisted operations on a named node by the signed-in user, audited — never a root shell.
- **Compute limits are honest about the host.** Linux enforces the memory rlimit; macOS and Windows workers print that the limit is unavailable instead of pretending. Subprocess isolation is not a sandbox.
- **RF impulses are observations.** Neither proof of a lightning strike nor a substitute for official weather warnings, ever.
- **No wallpapers in the repo.** `web/public/mine/` is git-ignored and the repo ships none at all: a fresh clone starts with the plain dark ambience, and your images join via that folder or the Settings upload (browser-local only).
- **No in-UI password change yet.** Set it at first setup (the wizard can preset it), or follow the documented hash rotation in [docs/INSTALL.md](docs/INSTALL.md).
- **Serials/MACs stay local.** This public repo carries no serial numbers, MAC addresses, or LAN addresses from discovery sweeps — those live in local notes only. Hostnames (`pi-alpha`…) are generic by design.

## 🖥️ Cluster bring-up (hardware)

The software above installs anywhere; the Pis themselves come up in this order ([docs/ATLAS.md](docs/ATLAS.md) has the full phase list with exit checks — don't start a phase's installs before the previous exit check passes):

1. **Discovery (power off for changes).** Confirm all nine boards — model, RAM, serial, MAC, OS, addresses, disks, running services, which board is the Pi 5, which disk is really the SSD — and write it into `inventory.txt`.
2. **Alpha first.** Prepare the SSD as OS/boot and the Hitachi as a separate `/srv/nas` filesystem; verify the split with the OS. Reserve α's MAC on the router. Clone all five netboot clients (EEPROM shuttle moves *that same SSD* board to board — never the Hitachi) before installing roles anywhere.
3. **One client, then the rest.** `scripts/setup-boot-server.sh`, then `scripts/add-netboot-client.sh pi-beta <serial8>`; watch `journalctl -u dnsmasq -f`. Repeat for γ, δ, ε, ζ.
4. **Roles per board** (`scripts/install-node.sh`): α gets Samba + Orbit; β gets SatDump/SDR (+ OpenCode, paused while SatDump runs); γ/δ cameras; ε Pi-hole only, DHCP stays off; ζ AdGuard + timelapses. FM/storm/audio are **not** installed by default.

Credentials: keep the password in a password manager or a root-only file outside git (`PI_WEB_PASSWORD` env or `var/secrets/cluster.password`, regular file, owner-only, mode 600 — never on a command line, never in this README). `scripts/repair-alpha-login.sh` additionally refuses any target that isn't a confirmed 100–140GB physical disk carrying α's boot partition — implemented and syntax-tested, never run against the real SSD yet.

## 🛠️ Development

```bash
.venv/bin/python -m unittest discover -s tests -p 'test_*.py'   # 70 tests, hardware-free
(cd web && npm ci && npm run build)                              # UI
python3 tools/atlas_setup.py --check                             # prerequisites
python3 tools/atlas_setup.py --dry-run --yes                     # installer plan, writes nothing
```

CI runs all of the above on Ubuntu, macOS, and Windows for every push, and cross-compiles `atlas-setup.exe` on every run.

```
atlas/        ATLAS Control (app, store, agents, compute worker, metrics, radio)
orbit/        archive, scheduler, dashboard, predictions, station, radio, sensing
web/          React + TypeScript UI · public/ bundled wallpapers (mine/ is git-ignored)
scripts/      Pi bring-up: netboot, per-role installers, OpenCode guards
tools/        atlas_setup.py wizard · launcher/main.go (the .exe)
docs/         ATLAS.md (platform plan) · ORBIT.md · INSTALL.md · ui/ visual gallery
tests/        70 hardware-free tests (API, worker, orbit, radio, installer, …)
systemd/      Orbit service units · pihole/ adguard/ role configs
```

## 🗺️ Roadmap

- [x] ATLAS Control UI + API + scoped agent reporting (local)
- [x] Ask ATLAS work plans + bounded pi-iota compute worker (local API→subprocess tested)
- [x] Orbit archive/dashboard code + receive-only radio code (shared SDR lock)
- [x] Adaptive wallpapers: sampled gradient + main-UI accent, personal + uploaded images
- [x] Easy installer — `install.sh` / `install.ps1` / `install.bat` / `atlas-setup.exe`, CI green on 3 OSes
- [ ] Phase 0: discover all nine boards; confirm media, serials, MACs, the Pi 5
- [ ] Phase 1: SSD/HDD split verified on α; five clients netbooting
- [ ] Phase 2–3: agents live on real hardware; SDR, audio, cameras, captures validated
- [ ] Phase 4: allowlisted operations + audited service actions (no root shell)
- [ ] Hosting backend on θ, a separate backup device, and a demonstrated restore

## 🤝 Contributing

This is primarily my cluster's own documentation and showcase, so expect strong opinions about Greek letters. Issues are welcome; run the test suite before sending changes, and don't break the storage contract.

## 📜 License

MIT — see [LICENSE](LICENSE).

## ⚠️ Disclaimer

An independent personal project, unaffiliated with the Raspberry Pi Foundation, NVIDIA, or the CelesTrak/SatDump projects it uses. Satellite and RF tooling here is for education and observation; for weather safety, official warnings always win.
