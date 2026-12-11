# ATLAS / Orbit feature guide

This is the intended nine-Pi platform and its current implementation boundary. **Local software verification is not hardware deployment.** No Pi responded to the latest hardware checks on 5 December 2026.

## Implemented and verified locally

### Control and security
- Authenticated dark React + TypeScript control plane served by FastAPI.
- Administrator sessions expire after 12 hours; sign-out revokes the session.
- A separate private, node-scoped agent token for each of nine nodes; legacy shared tokens are refused.
- Private SQLite state and mode-`0600` credential files; credentials are never displayed in Settings.
- Single-page navigation with direct-route support and JSON API errors.
- Bounded persistence, requests, responses, summaries, receiver actions, and activity records.

### Overview and node inspection
- Interactive nine-node boot/ATLAS topology with mouse and keyboard inspection.
- Clear online/offline/unreported states based only on fresh agent reports.
- Searchable node inventory with written identity kept separate from measured state.
- Current CPU, memory, board temperature, uptime, network throughput, mounts, interfaces, and reported services when supplied by an agent.
- Historical CPU, memory, temperature, and network charts with pointer, button, and keyboard inspection.
- Stale nodes lose current metrics and throughput instead of displaying invented values.

### Network and storage
- Historical discovery record, DNS ownership, reported interfaces, and live aggregate throughput when available.
- Explicit SSD/state versus HDD/bulk-data contract.
- Alpha disk usage and Samba share health from actual reports; no attached disk is inferred.
- Router DHCP and the two independent DNS roles remain outside ATLAS.

### Scientific and receive-only radio
- Orbit archive browser for satellite passes, observation products, camera rows, and encoded timelapses.
- Actual archive status remains distinct: scheduled, missed, failed, and completed are not interchangeable.
- Authenticated stored-image/video loading with explicit unavailable-media states.
- Receive-only 87.5–108 MHz FM controls for beta's headphone output, disabled until a fresh verified capability report.
- Shared RTL-SDR locking across FM, satellite capture, and atmospheric observation.
- Unsigned-I/Q atmospheric impulse detection near 30 MHz with adaptive baseline and bounded JSONL retention.
- RF event list and timestamp-only camera correlation. Events are observations, never lightning predictions, strike proof, location, or official warnings.
- Queued `radio.play`, `radio.stop`, `lightning.start`, and `lightning.stop` actions are the only agent action allowlist; generic commands are refused.

### Summaries and bounded AI
- On-demand deterministic activity summaries from persisted records.
- **Ask ATLAS** natural-language work requests on Overview and Compute.
- Optional hosted summaries and one-to-four-step Python work plans only when explicitly enabled with the approved NVIDIA endpoint; the key stays on the control plane.
- Redaction, request/response limits, one request with no paid/provider fallback, and deterministic summary fallback records.
- Generated plan scripts and resource limits are visible for administrator review; drafts expire after 30 minutes and require separate approval before queueing.

### Compute and operations records
- Authenticated direct Python submission and reviewed AI-generated plan submission with bounded source, memory, and timeout settings.
- Real single-job pi-iota worker enabled only by `ATLAS_COMPUTE_ENABLE=1`, using its node-scoped token.
- Isolated-interpreter subprocesses, private temporary directories, stripped environments, separate process sessions, CPU/wall-time limits, Linux memory limits, and bounded logs/results.
- Persistent queue records, queued-job cancellation, log/result views, and worker visibility.
- Local API-to-subprocess execution is tested. No worker is currently deployed on a Pi, and subprocesses are not represented as containers or a complete security sandbox.
- Bounded activity history for authentication, agent arrivals, plans, jobs, and receiver requests.
- Non-secret configuration and security status in Settings.
- Hosting creation, native-service restart, and terminal execution stay disabled because their backends are not implemented.

### Appearance
- **No wallpaper images ship in this repo** (public repo, no binaries — and no personal images). The default is a plain dark ambience with the classic mint accent.
- Your own images join two ways: files you place in `web/public/mine/` on your machine (git-ignored), or **upload-your-own** in Settings — any local image is resized and kept only in the browser (persisted, removable).
- A wallpaper picker in Settings with selected state, persisted only in the current browser.
- Ambient gradients sampled from the selected image on the client, with per-image brightness so telemetry contrast remains controlled.
- The **main UI accent** (buttons, active nav, focus rings, meters, logo, chart line, selection) is derived from the sampled palette and clamped for readable dark-on-accent text; grey images fall back to a slate-blue accent. Verified in-browser with temporary test images: distinct sampled accents drive the primary button's computed colour.
- No third-party image requests; fonts are bundled.

### Interface quality
- Desktop and mobile layouts, including every route at 390 px without page-level horizontal overflow.
- Local bundled fonts and no third-party font requests.
- Loading, error, empty, offline, stale-data, validation, and unavailable-media states.
- Accessible navigation, mobile sign-out, status labels, forms, charts, and reduced-motion support.

## Cluster services present in the repository, but not installed or hardware-verified

- **Alpha:** Samba NAS for `/srv/nas`, Orbit archive/scheduler/dashboard, and TFTP/NFS netboot for five clients.
- **Beta:** SatDump Meteor-M2-3/M2-4 capture, one RTL-SDR, FM/audio and atmospheric observation code.
- **Gamma and delta:** periodic camera stills and sky/change metrics; not continuous original video by default.
- **Epsilon:** Pi-hole DNS while the router retains DHCP.
- **Zeta:** AdGuard Home as the separate spare resolver and Orbit timelapse encoding.
- **Eta:** ATLAS control plane on its own confirmed local media.
- **Theta:** later application/API hosting on its own confirmed local media.
- **Iota:** implemented bounded compute worker for explicit installation on suitable confirmed local media; not currently deployed.
- Orbit, DNS, Samba, and capture schedules are designed to run independently of ATLAS Control.

All physical discovery, imaging, SSD/HDD assignment and mounts, netboot, live telemetry, SDR reception, headphone audio, camera capture, satellite products, and timelapses still require hardware validation.

## Planned capabilities, currently refused or deferred

- **Operations phase:** audited, allowlisted service start/stop/restart; logs; configuration backup; capacity controls. No root shell.
- **Terminal:** a future named-node operation allowlist only. It is disabled now.
- **Hosting:** real application deployment, health checks, rollback, domains, and private/outbound-tunnel ingress after the foundation exists.
- **Compute hardening:** container isolation, running-job cancellation, retries, and optional MPI/Ray only after resource review.
- **Kubernetes:** optional K3s on eta/theta/iota only after suitable local media is confirmed; never required for hosting and never used for Orbit, DNS, Samba, or capture services.
- **Backup:** an independent device and demonstrated restore. SSD/HDD copies alone do not qualify.

## Deferred application candidates, not selected or installed

- Filebrowser and Syncthing for selected, quota-bound data.
- Homepage, Uptime Kuma, and ntfy for dashboards, health checks, and notifications.
- Vaultwarden, Home Assistant, Immich, Jellyfin direct-play, Nextcloud, Navidrome, and Paperless, each subject to resource, storage, backup, and security review.
- Forgejo and a private registry for a later Git deployment phase.
- Restic only after a separate backup device exists.
- MinIO only if a real object-storage need and suitable media justify it.

## Hardware still required before deployment claims

1. Discover all nine boards and confirm models, serials, MAC addresses, local media, and resource capacity.
2. Confirm alpha's 128 GB SSD and 250 GB HDD, image/mount them correctly, and verify `/srv/nas` separation.
3. Validate netboot, per-node agents, service independence, retention, and failure behavior.
4. Test the single RTL-SDR, FM headphone output, atmospheric observations, cameras, satellite captures, and timelapses.
5. Add a suitable worker only after hardware review; evaluate hosting/Kubernetes and deferred apps in phases rather than installing everything at once.
