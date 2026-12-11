# ATLAS

Self-hosted platform for the nine-node cluster. This file is the plan. Follow it in order. The full product is one platform: control, internet, hosting, compute, storage, and the existing scientific services. Build it in phases. Do not install the whole stack at once.

Orbit stays the satellite, camera, and planned shared-receiver observation system. Its dashboard on pi-alpha port 8088 stays. ATLAS Control is a separate application and does not replace that dashboard.

## What is real today

Status updated **9 December 2026**. No Pi responded to the latest hardware checks on 5 December. No new hardware, attachment, imaging, mount, capacity, or service state has been verified. Earlier observations below are history, not current reachability.

| Node | Last evidence | Planned role | Target boot/state media |
|---|---|---|---|
| pi-alpha | Identified 22 Nov. It did not answer on 29 Nov or 5 Dec. Serial/MAC are kept in local inventory notes only, not in this public repo. The old image was still named `pi-nas` and had a truncated password hash; whether that image or fault exists on the SSD is unknown. | Samba, Orbit archive, pass scheduler, Orbit dashboard :8088, TFTP/NFS for the other five | Planning assumption: 128GB SSD for OS/application/netboot/container state. Hitachi 250GB HDD only at `/srv/nas`. Neither disk verified as imaged or attached. |
| pi-beta | Not seen; no response on 5 Dec | SatDump, Meteor-M2-3 and M2-4, one RTL-SDR, one capture at a time; planned FM/storm observation and local speaker output | NFS root from alpha's SSD |
| pi-gamma | Not seen; no response on 5 Dec | Camera stills every 5 minutes | NFS root from alpha's SSD |
| pi-delta | Not seen; no response on 5 Dec | Camera stills every 5 minutes | NFS root from alpha's SSD |
| pi-epsilon | Not seen; no response on 5 Dec | Pi-hole, existing lists. Router keeps DHCP | NFS root from alpha's SSD |
| pi-zeta | Not seen; no response on 5 Dec | AdGuard Home :3000, timelapse encoding | NFS root from alpha's SSD |
| pi-eta | Not seen; no response on 5 Dec | ATLAS control plane | Own media. Prefer the Pi 5 only after inspection. |
| pi-theta | Not seen; no response on 5 Dec | Web, app, and API hosting | Own media |
| pi-iota | Not seen; no response on 5 Dec | Compute workers, builds, experiments | Own media |

Hardware claimed for the nine: eight Pi 4 4GB and one Pi 5. Only one Pi 4 has been identified. The Pi 5 has not been seen. Eta, theta, and iota are not NFS clients of either alpha disk.

OpenCode, on demand only, memory-capped, not started at boot: pi-beta, pi-gamma, pi-delta, pi-epsilon, pi-zeta. It stays off pi-alpha. Eta, theta, and iota are not OpenCode nodes.

Discovery pass, 29 Nov 2026: a home-LAN sweep from the Mac found the router and one non-cluster device (SSH closed); specific addresses/MACs from that sweep are kept in local notes only, not this public repo. Alpha did not answer. No external disk was attached to the Mac. Checks on 5 Dec again found no reachable Pi. Phase 0 is not finished.

`repair-alpha-login.sh` has been migrated to a protected local secret and requires an explicitly selected external 100–140GB SSD plus alpha's cloud-init marker. It no longer selects the Hitachi or reads README. Those checks are implemented but have not been exercised with the physical SSD; hardware identification remains a Phase 0/1 exit requirement.

## Storage contract

| Media | Planned host and mount | Allowed content | Forbidden content | Verification state |
|---|---|---|---|---|
| 128GB SSD | Alpha: `/`, `/tftpboot`, `/nfs`, application state | Main OS, applications, five netboot roots, approved local container state | Bulk Samba, photo, footage, and Orbit archive data | Not verified as imaged, attached, mounted, or healthy; alpha assignment must be confirmed |
| Hitachi 250GB HDD | Alpha: `/srv/nas` | Samba bulk files, photos, footage, Orbit bulk archive | OS, netboot roots, ATLAS DB, container storage, Kubernetes/K3s storage, etcd | Not verified as attached, mounted, or healthy |
| Eta/theta/iota local media | Each node's own root and application paths | ATLAS DB on eta, hosting/compute state, and only later suitable K3s state | Any assumption that alpha's HDD can hold these workloads | Media type, capacity, and health unknown |
| Separate backup device | To be selected later | Independent backup copies and restore tests | Serving as the only copy or as an extension of the same disk | No device currently verified |

Orbit's archive, including its existing archive database, remains under `/srv/nas/orbit`; the **ATLAS** datastore remains on eta's own media. Container/Kubernetes/etcd state must never be placed on the Hitachi. The SSD is not a backup of the HDD, and the HDD is not a backup of the SSD.

The combined 128GB + 250GB capacity is finite. Default camera capture remains periodic stills, **not 24/7 original video**. Retention windows and quotas are required for Orbit and every bulk-media candidate. Raw IQ keeps its existing short retention; scientific originals must not be silently deleted to make room. Stop optional ingest or export under an approved retention policy instead. Backups require a different device and a demonstrated restore.

## What can run on the Mac before Pi discovery

The control plane and Control UI can run here before any Pi is plugged in. They listen on `127.0.0.1:8840` only. Nodes stay offline until an agent posts a real report. Planned hosting, service-restart, and terminal buttons stay disabled. Jobs wait until an explicitly enabled pi-iota worker claims them; no Pi worker is currently deployed. Building the UI requires Node.js 20 or newer; fonts are bundled locally rather than requested from a third-party font service.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-atlas.txt
npm install --prefix web
npm run build --prefix web
.venv/bin/python -m atlas
```

The admin password is created in `var/atlas/admin.password`. Each node has a separate credential at `var/atlas/agents/<node>.token`; all are private mode-`600` files outside git. Legacy shared `agent.token` credentials are refused. Admin sessions expire after 12 hours. For example: `ATLAS_NODE_NAME=pi-iota ATLAS_AGENT_TOKEN=$(cat var/atlas/agents/pi-iota.token) .venv/bin/python -m atlas.agent --once`. Generic commands are refused; only the four bounded beta receiver actions can be queued after a fresh capability report. The Python client is `atlas.sdk.Client`.

The UI includes the interactive topology, accessible historical charts, activity summaries, receiver controls, and **Ask ATLAS** work requests. Summaries are deterministic by default. Hosted summaries and work plans require `ATLAS_AI_ENABLED=1`, `NVIDIA_API_KEY`, and the exact approved `https://integrate.api.nvidia.com/v1` endpoint; records are redacted, requests are bounded, and there is no alternate provider. Receiver controls require `ATLAS_RADIO_ENABLE=1` and the actual binaries on beta. No RF/audio hardware success is claimed.

### Ask ATLAS and the iota worker

A work request is sent only to the NVIDIA endpoint on the control plane. NVIDIA returns one to four Python steps with per-step limits. ATLAS validates the response and displays every script for administrator review. Drafts expire after 30 minutes and do not queue themselves; **Approve & queue** is a separate authenticated action. The NVIDIA key is not needed on iota or any other worker.

Run the agent on pi-iota as a dedicated unprivileged user with `ATLAS_NODE_NAME=pi-iota`, its node-scoped `ATLAS_AGENT_TOKEN`, the control-plane `ATLAS_ENDPOINT`, and `ATLAS_COMPUTE_ENABLE=1`. Start it with `.venv/bin/python -m atlas.agent` from the installed repository. The worker executes one job at a time in an isolated-interpreter subprocess (`-I -S`), a private temporary working directory, a stripped environment without the agent/NVIDIA credentials, and a separate process session. It enforces CPU/wall timeouts, file/output/result bounds, and Linux address-space limits. The UI exposes persisted logs and results. Queued jobs can be cancelled before claiming; running jobs finish or reach their timeout.

This is an unprivileged subprocess worker, **not a container or a complete security sandbox**. Direct Python jobs have the filesystem/network access of the agent's operating-system user, so install that user with minimal permissions on confirmed local media. Hosted plans have a narrower import/operation validation step plus mandatory review. On non-Linux development hosts, the worker reports that address-space memory enforcement is unavailable; production memory enforcement requires Linux. Container isolation and running-job cancellation remain later work.

Hardware-free verification on 9 December passed all 60 Python tests, `pip check`, Python/shell syntax checks, TypeScript, the production build, and production/full npm audits with zero known vulnerabilities. Tests include a real job submitted through the HTTP API, claimed with the iota credential, executed locally, and returned with logs/results. Headless Chrome exercised login/logout, every route, topology focus, historical charts, deterministic summaries, queue/log/cancel records, disabled controls, loading/error/empty/offline states, and every route at 390px without page overflow or JavaScript errors. Temporary fixture telemetry and credentials were deleted. This verifies the local UI/API/worker only, not a Pi deployment.

Free names, checked 29 Nov 2026, none of them assumed:

- EU.org delegates a subdomain and only publishes NS records. Names of four characters or more can be registered; shorter names are manual. The holder then runs their own DNS. It is aimed at individuals and non-profits. Refusal is allowed.
- is-a.dev is a pull request to their domains list from a personal GitHub account. The site has to be a software-related personal or non-commercial project, and maintainers can deny it.
- DuckDNS gives one dynamic hostname and an A or AAAA update. It is not a zone for the rest of the records.

Public ingress still waits until phase 5, and it stays an outbound tunnel.

## Two planes

**Boot plane.** Alpha through zeta. Alpha's 128GB SSD holds the OS, applications, TFTP, and NFS roots; its Hitachi HDD holds only `/srv/nas` bulk data. Samba, SatDump, the cameras, Pi-hole, AdGuard, and the Orbit timers belong to this plane. They start from their own systemd units. They keep running when eta is off, when ATLAS Control is down, and when no tunnel is connected. Removing or losing the HDD must not remove the OS or netboot roots, although Samba and the Orbit archive will be unavailable.

**ATLAS plane.** Eta, theta, and iota. Each one boots from its own SD card, SSD, or other confirmed local media. The control plane, public ingress, and compute workers live here. Alpha is not a member of this plane. The Hitachi is not the ATLAS database disk, container disk, Kubernetes disk, or etcd disk.

Losing the ATLAS plane must leave the boot plane working. Losing the boot plane must leave a hosted site on theta able to tell the truth that storage is unavailable, rather than taking alpha's disks down with it.

## Binding choices

- Router DHCP stays on the TP-Link. Reserve a MAC for each node. Do not put static addresses in systemd-networkd. Rediscover LAN addresses rather than treating the 29 Nov values as current.
- Apartment DNS stays on pi-epsilon (Pi-hole). Pi-zeta (AdGuard Home) stays the spare resolver. Alpha's dnsmasq stays `port=0` and only proxies TFTP. Internal names are records in that existing DNS, not a third server on port 53.
- Public reachability is an outbound Cloudflare Tunnel, or an equivalent that also needs no open ports. No router port forwarding. SSH, any Kubernetes API, databases, Samba, and ATLAS Control stay off the public tunnel. Remote admin uses Tailscale, or an equivalent private network.
- **K3s is optional and later.** It may run only on eta, theta, and iota, and only after at least one has confirmed suitable SSD/local media for its container, Kubernetes, and etcd state. It is not required for hosting. Never put that state on the Hitachi. Never move Orbit, satellite/FM/storm/camera capture, Pi-hole, AdGuard, other DNS, or Samba into Kubernetes; those remain on their existing systemd-managed nodes.
- The first control-plane datastore is SQLite on eta's own disk. PostgreSQL, Redis, Prometheus, and Loki wait until a phase needs them and eta's memory can hold them. A Pi 4 with 4GB does not run that set beside an existing job.
- Authentik waits for the same memory check. Until then, ATLAS has one local administrator and API tokens stored outside git. State-changing actions require that login. Nothing on the public internet can call them.
- Compute starts as authenticated, explicitly enabled unprivileged Python subprocess jobs on iota with CPU, Linux memory, temporary-file, output, and time limits. Container isolation is a later hardening step. Alpha does not run those jobs. Beta does not run one while `satdump` or another SDR mode is running. Gamma and delta keep the five-minute capture.
- The Python SDK remains in scope. Replication is not backup. There is one planned 250GB bulk disk and one planned 128GB state disk until discovery finds otherwise; do not invent a second copy of the archive.
- EU.org, is-a.dev, and DuckDNS are candidates to investigate. Registration is not assumed. An externally registered domain is the path that does not depend on a free-subdomain approval.
- No plaintext login password and no API keys in git. Service installers use `PI_WEB_PASSWORD` or the protected local `var/secrets/cluster.password` (override with `PI_CLUSTER_PASSWORD_FILE`). README fallback parsing and Hitachi boot-disk selection have been removed. Do not put secrets in command arguments or shell history.

## Restored options: phased candidates, not installed

None of the following is installed, selected for immediate deployment, or verified on hardware. The phase is an earliest consideration point, not permission to skip an earlier exit check. Each candidate still needs a resource budget, authentication where applicable, retention/quota rules, and a decision about whether it is useful. Application/database/container state goes on confirmed SSD/local media, never the Hitachi; only bulk user/library data belongs under `/srv/nas`.

| Candidate | Earliest phase | Boundary |
|---|---|---|
| Filebrowser | 4, Operations | Optional authenticated LAN file UI for selected `/srv/nas` paths; enforce quotas and do not expose it publicly by default. |
| Syncthing | 4, Operations | Selected folders and quotas only. Synchronization is not backup. |
| Homepage, Uptime Kuma, ntfy | 4, Operations | Optional dashboard, health checks, and notifications; they must report real state and must not control capture services outside existing Orbit/ATLAS operations. |
| Vaultwarden | 5, Internet and hosting | Private/LAN-first deployment on confirmed local SSD/media, with independent backup before credentials are entrusted to it. |
| Home Assistant | 5, Internet and hosting | Separate optional service with memory/storage review; it must not absorb Orbit, DNS, Samba, or capture duties. |
| Immich | 5, Internet and hosting | Photos can be bulk data on `/srv/nas`; app, database, machine-learning, and container state need confirmed SSD/local media, quotas, and a separate backup. |
| Jellyfin | 5, Internet and hosting | **Direct-play only** as the candidate default; no transcoding assumption. Media is bulk data, with retention and quotas. |
| Nextcloud | 5, Internet and hosting | App/database state on confirmed SSD/local media, bulk files under `/srv/nas`, resource limits and quotas; avoid deploying overlapping file tools without a need. |
| Navidrome | 5, Internet and hosting | Optional music library from bulk storage with application/database state on SSD/local media and read-only access where practical. |
| Paperless | 6 or later | Optional document workload with app/database state on SSD/local media, bounded document storage, OCR resource limits, retention, and independent backup. |
| Forgejo and private registry | 7, Git deploy | Existing later-phase candidates only. Repositories, registry, builds, and container state need confirmed suitable SSD/local media and resource limits, never Hitachi container storage. |
| Restic | 9, Hardening | Candidate backup tool only after a **different backup device** exists. Running Restic to the SSD or Hitachi alone does not satisfy backup requirements. |
| MPI and Ray | 6, Compute | Optional later compute frameworks on eta/theta/iota only, after suitable local media and memory/CPU limits are confirmed; they do not displace capture, DNS, or Samba. |

MinIO also remains deferred rather than installed; reconsider it only if a real object-storage need, suitable SSD/local media, capacity, and backup exist.

## Control interface

ATLAS Control is its own dark interface: its own type, spacing, and components. It is not a Grafana skin, a Kubernetes dashboard, or a set of framed admin sites.

Modules, in the nav: Overview, Nodes, Network, Hosting, Services, Storage, Scientific, Compute, Terminal, Activity, Settings. Internet details live under Network and Hosting. Job submission for a signed-in user lives under Compute.

Every number comes from an agent, a health check, or a stored job record. A missing node is offline. A module whose backend is not built yet says planned, and its controls do not click. The terminal is currently refused and disabled. If phase 4 is implemented, it may run only an allowlisted operation on a named node as the signed-in user and must write an activity row; it will not be a root shell.

No wallpaper images ship in this repo. Settings supports your own files under `web/public/mine/` on your machine (git-ignored) and upload-your-own images kept only in the browser. The ambient gradient and the main UI accent (buttons, nav, focus, meters, logo, charts) are sampled locally from the selected image; the wallpaper choice is browser-local decoration only and no image request leaves the machine.

Build the UI in React and TypeScript. Verify the running app in a browser: click through the live path, including the empty and offline states.

## Phases

Each phase ends with the exit check. Do not start the next phase's installs before that.

**0. Discovery.** Power is off for changes. Record model, RAM, serial, MAC, OS, addresses, disks, and running services for all nine. Confirm which board is the Pi 5. Confirm the five OpenCode clients. Identify the 128GB SSD and Hitachi by model/serial, verify their actual attachment and health, and confirm alpha as the SSD boot-plane assumption or correct the plan. Confirm whether anything is imaged and where `/`, `/tftpboot`, `/nfs`, and `/srv/nas` actually reside. Check eta/theta/iota local media for capacity and suitability; do not infer K3s suitability. Write results into `inventory.txt`. Exit: the tables above are either confirmed or corrected from the machines themselves.

**1. Secrets, boot plane, then addresses.** First migrate credential handling away from README and migrate any repair/setup scripts that still assume a Hitachi OS disk. Prepare the SSD OS/application/netboot state and mount the Hitachi only at `/srv/nas`; verify the split with the operating system. Finish the existing six-node bring-up: alpha login repair if still needed, SSD USB boot, rename to pi-alpha, router reservation, SSD-based EEPROM shuttle for the five clients, SSD-backed TFTP/NFS, then `install-node.sh` on the clients and only afterwards on alpha. Then reserve eta, theta, and iota. Exit: alpha through zeta boot into their roles, the three new boards answer on reserved addresses, and no OS/netboot/ATLAS/container/K3s/etcd path is on the Hitachi.

**2. Agents.** A small Python agent on each reachable node. It reports CPU, memory, temperature, disk, NIC counters, uptime, and the health of the services that node already runs. Generic commands are refused; the later beta-only FM/storm allowlist is separate and requires explicit enablement. Traffic is authenticated with a different token for every node. Exit: eta has a sample from each node that is actually on, and an offline mark for each node that is not.

**3. ATLAS Control.** FastAPI on eta. The React app shows Overview, Nodes, node detail, Network, Services, and Activity from those samples. Login required. Exit: the running UI matches the live agents, and a stopped agent turns that node offline without touching SatDump or the cameras.

**4. Operations.** Allowlisted service start, stop, and restart; logs; storage capacity for Samba and the Orbit archive; configuration backup before any write. Establish actual retention windows and quotas before enabling optional bulk ingest. Consider Filebrowser, Syncthing, and the Homepage/Uptime Kuma/ntfy group only as individual candidates. Exit: an action on one service leaves the other boot-plane services running, the action is in the activity log, and capacity controls are visible and enforced.

**5. Internet and hosting.** DNS records for a real domain, Traefik on theta, certificates, Cloudflare Tunnel for published hostnames only, one real static site and one real API hostname. K3s remains optional: consider it only on eta/theta/iota after confirmed suitable SSD/local media and a demonstrated need. Console stays on Tailscale. Evaluate restored hosting candidates one at a time, not as a bundle. Exit: a public hostname serves a real page, and the SSH port is not reachable from the internet.

**6. Compute.** The job API, reviewed NVIDIA work plans, queue, single-job iota subprocess worker, logs, results, history, queued-job cancellation, OpenAPI, and Python SDK are implemented locally. Deploy the explicitly enabled unprivileged worker only on confirmed suitable local media. Container isolation, running-job cancellation, and retries remain later work. MPI/Ray and Paperless remain optional candidates with separate resource reviews. Hardware exit: a job submitted from the Mac finishes on the actual iota, and an unauthenticated request is rejected.

**7. Git deploy.** Optionally adopt Forgejo and a private registry on confirmed SSD/local media, then build from a repo, deploy, and roll back. Neither is installed by this plan today. Exit, if adopted: one application deployed from git, then rolled back, with both revisions in history.

**8. Scientific.** Read Orbit's archive, pass schedule, SDR lock, camera stills, and zeta's timelapse jobs into the Scientific module. Include FM/storm observations only if those planned modes are later implemented and verified. Controls that already exist in Orbit stay the ones that change capture. Storm output remains observed RF/camera correlation, never prediction or an official-warning replacement. Exit: a real still and a real pass show in Control, and capture continues while the Control process is stopped.

**9. Hardening.** Select a different backup device, then consider Restic and perform backups restored on purpose. Rehearse failure of eta and temporary loss of the Hitachi without losing SSD boot/netboot state. Check memory on the 4GB boards and update docs to match what was actually installed. No backup claim is valid until a restore succeeds on a different device.

## Service rules

A managed service has a name, a host, a port, a health check, and a status taken from that check. The registry starts with what install-node already configures: Samba, Orbit scheduler, Orbit dashboard, SatDump, the two cameras, Pi-hole, AdGuard Home, and the timelapse timer. FM, storm monitoring, and every restored option get a row only when installed, not before.

Public hostnames are chosen when a domain exists. Until then, do not publish console, git, or the API. Internal names, when DNS records exist, use `atlas.internal` and point at the machine that actually runs the service.

## Recovery

Before a script changes a config file on a node, copy the old file next to it with a timestamp. A deploy remembers the previous revision and can start it again. Job rows and activity rows are kept. A backup of `/srv/nas` is a copy on a different device, written only after one exists. SSD application/netboot state needs its own independent backup. Neither the 128GB SSD nor the 250GB HDD is its own backup, and neither is a backup of the other.
