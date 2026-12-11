# Project Orbit

Orbit is the satellite and sky-observatory workload for this six-Pi cluster. It is installed after netboot, by `scripts/orbit-install.sh`. It does not replace the boot server, TFTP, NFS roots, hostnames, or Pi-hole. The target storage split is a 128GB SSD for alpha's OS/application/netboot state and the Hitachi 250GB HDD only for `/srv/nas` bulk data. This split is not installed or hardware-verified.

## What was inspected

The first inspection was from the Mac on 13 November 2026, before any Orbit service was started on a Pi.

The Mac's default route then was `172.20.10.1` on `en0` (`172.20.10.2`), a phone hotspot, not the apartment LAN. `pi-nas.local` and `pi-alpha.local` through `pi-zeta.local` did not resolve. `inventory.txt` still had blank serials and MACs. No Pi answered, so CPU, RAM, temperature, USB devices, cameras, and the RTL-SDR were not read from the boards.

A later discovery on 29 Nov also found alpha absent and no external disk attached to the Mac. **Checks on 5 December 2026 again found no reachable Pi.** There has been no hardware verification of the 128GB SSD, its image, the Hitachi attachment/mount, FM reception, storm detection, speaker output, or the existing capture services.

At the original inspection, the repo had no Kubernetes, Docker, or monitoring stack. The existing services were the netboot scripts: proxy dnsmasq, TFTP, and NFS. Those scripts were not changed by this documentation update. The restored applications in `docs/ATLAS.md` remain candidates, not installed Orbit dependencies.

OpenCode on the Mac points NVIDIA NIM at `https://integrate.api.nvidia.com/v1` with `moonshotai/kimi-k3.1-pro` and `stepfun-ai/step-5-preview`. `opencode.jsonc` does not contain an API key. Orbit was not called against that endpoint. A key, if you add one later, goes in `/etc/orbit/nim.key` mode `600`, owned by `jason`.

Placement therefore follows `roles.txt`, which puts both disks and the archive on alpha, the one dongle on beta, and the cameras on gamma and delta. `python -m orbit discover` on each board replaces that assumption with what that board can actually see.

Previously planned hardware, not confirmed as of 5 Dec 2026:

| Board | Planned job | Why |
|---|---|---|
| pi-alpha | archive, scheduler, dashboard, agents | 128GB SSD for OS/app/netboot state; Hitachi stays bulk-only at `/srv/nas` |
| pi-beta | one RTL-SDR, SatDump, planned receive-only FM/storm modes and local speaker output | one receiver, so every RF mode stays next to it and shares its lock |
| pi-gamma | camera | one camera per Pi |
| pi-delta | camera | one camera per Pi |
| pi-epsilon | none | Pi-hole keeps port 53. AdGuard Home is not installed here |
| pi-zeta | timelapse encode | AdGuard Home also listens on port 53 here, web UI on port 3000 |

The dongle discussed for this cluster is an RTL-SDR Blog V4. The cameras were described as two CSI ribbons. Neither was attached to the machine used for the inspections, and Orbit does not pretend they were.

## Receiver, antenna, and shared RF scope

Scheduled satellite targets are only the VHF LRPT downlinks a 137 MHz V-dipole can hear:

| Satellite | NORAD | Frequency | SatDump pipeline |
|---|---|---|---|
| METEOR-M2 3 | 57166 | 137.900 MHz | `meteor_m2-x_lrpt`, satellite `M2-3` |
| METEOR-M2 4 | 59051 | 137.900 MHz | `meteor_m2-x_lrpt`, satellite `M2-4` |

NOAA APT is not scheduled. NOAA-15, NOAA-18, and NOAA-19 APT are decommissioned. HRPT near 1.7 GHz is not scheduled because this antenna is a VHF dipole.

Build the antenna as a V with each leg about 52 cm and about 120° between the legs. That is a half-wave at 137 MHz (`300 / 137.9 / 4`, in metres, times 100 for centimetres, then shortened a little in practice). Put it in the clear, with the open side of the V toward north. There is no rotor. Passes below 20° elevation are ignored. The observer in `orbit/cluster.json` is an approximate Bangkok point, 13.7563 N, 100.5018 E, 100 m. Set the real window coordinates before trusting a pass time.

The Pi records at 1.024 MS/s, centered on 137.900 MHz, so SatDump's frequency shift stays zero. Gain starts at 32.8 dB. Bias tee stays off until an LNA that needs it is actually fitted. Those are starting values, not a calibrated station. The engineering agent may recommend a change. It does not apply one.

Both Meteors use 137.9 MHz. The scheduler keeps the higher-priority pass, M2-4 first and then the higher elevation, and marks the other `skipped_conflict`. A file lock plus a SQLite claim mean a second process cannot open the dongle.

### FM and storm monitoring: implemented, not installed or hardware-verified

Beta owns the **one RTL-SDR** for every RF mode. There is no second receiver and no simultaneous capture:

- **Broadcast FM:** receive-only across **87.5–108MHz**. `rtl_fm` pipes mono PCM directly to `aplay` without a shell, acquires the same SDR lock as satellite captures, and releases it on stop/failure. No transmission is in scope. Audio goes to beta's local **3.5mm speaker output** through `plughw:Headphones,0`. A Pi 4 3.5mm audio jack has **no microphone input**.
- **Storm observation:** the receiver near 30MHz converts unsigned RTL-SDR I/Q to signed samples, detects short impulses above an adaptive robust baseline, and retains bounded JSONL observations. ATLAS correlates timestamps within two seconds of actual gamma/delta event rows. Correlation is explicitly not proof of cause, classification, location, or prediction.
- **Safety language:** storm monitoring never claims to predict storms or lightning and never substitutes for official meteorological or emergency warnings. Keep those limitations beside any dashboard, notification, log export, or ATLAS Scientific view.
- **Receiver exclusion:** FM, storm monitoring, and satellite capture share one lock and one device-opening path. A busy receiver must produce an explicit conflict/skipped state, not a second attempt to open the SDR.

The code and hardware-free tests now cover the FM pipeline, lock conflicts, process cleanup, impulse detection, bounded persistence, and authenticated ATLAS action delivery. The normal installer does not enable these modes. After hardware/software validation on beta, install `rtl-sdr` and ALSA utilities, configure the per-node ATLAS agent, and set `ATLAS_RADIO_ENABLE=1`; only then can the UI queue `radio.play`, `radio.stop`, `lightning.start`, or `lightning.stop`. No live RF, impulse/flash correlation, or speaker test has been performed.

## What runs where

Alpha, once a minute:

- downloads a TLE from Celestrak when the stored one is older than 12 hours
- writes the next 36 hours of passes
- serves the dashboard on port 8088
- writes the daily report the first time that UTC day is seen

Beta claims a pass from 90 seconds before AOS until LOS, runs SatDump live, and writes the session under the archive. If `satdump` or the dongle is missing, the pass stays scheduled and is tried again after five minutes. The log says the capture did not start. That is not recorded as a decoded image. Planned FM/storm modes must use the same receiver exclusion rather than bypassing a pass.

Gamma and delta take a still on the day or night profile when `rpicam-still`, `libcamera-still`, or `/dev/video0` exists. The interval is five minutes. Original JPEGs stay in `camera/`. A frame-to-frame jump is stored as a candidate, with a note that it is not a confirmed meteor or transit. The same caution applies to a future flash/RF correlation.

Zeta, when the archive is mounted, builds that day's timelapse with ffmpeg. Original stills are not replaced by the mp4.

Clients mount `alpha:/srv/nas/orbit` only after the boot server exists. The export is appended between `# project-orbit begin` and `# project-orbit end` in `/etc/exports`. The netboot export block is left alone. The Orbit export is HDD-backed bulk data; the separate `/nfs` and `/tftpboot` exports must be SSD-backed.

## Archive and capacity

On the Hitachi disk, mounted at `/srv/nas`:

```
/srv/nas/orbit/
  raw/  sessions/   recordings and SatDump session folders
  decoded/          original decoded imagery
  camera/           original stills
  previews/         small JPEGs for the dashboard
  processed/        anything derived later
  timelapse/
  reports/
  logs/
  proposals/
  fixtures/         known-good recordings, added by hand
  calibration/
  nodes/            one JSON heartbeat per board
  orbit.db
```

The Hitachi may hold this Orbit bulk archive, Samba files, photos, and footage. It must not hold alpha's OS or netboot roots, the ATLAS database, container storage, Kubernetes/K3s state, or etcd. Orbit code and application/netboot state belong on the SSD; the archive is the explicit bulk-data exception.

Decoded images and camera originals are not silently deleted to free space. IQ from a pass whose status is `decoded`, and whose image file is still present, is removed after 7 days. Failed recordings are kept. A path outside `raw/` or `sessions/` is not deleted even if a row points at it.

Previews are generated beside the originals. The dashboard serves them from a different URL. They are not the scientific product.

The 250GB HDD is the reason the IQ hold is a week. A 1.024 MS/s complex capture is about 4 MB/s, so a 12 minute pass is a few gigabytes. The 128GB SSD does not make the archive larger and must not be filled with bulk captures.

**Retention and quotas are required.** Establish measured quotas for Orbit and other `/srv/nas` users, plus approved retention/export rules for originals and derived media. When a quota is reached, stop optional ingest or require an operator-approved export/retention action rather than silently destroying scientific originals. There is **no 24/7 original camera video by default**; the default remains five-minute stills and derived timelapses. Any future continuous-video option needs a separate capacity, quota, and retention decision.

Backups require a different physical device. The SSD is not a backup of `/srv/nas`, and a second directory on the Hitachi is not a backup.

## AI

Agents read redacted log excerpts and write proposals. The research note is generated from the database even when NVIDIA is down. The model call is skipped when `/etc/orbit/nim.key` is missing and refused when that file is a symlink, belongs to another user, or is readable by group/others. Hosted calls additionally require `ORBIT_AI_ENABLED=1`, allow only `https://integrate.api.nvidia.com/v1`, make one bounded request with no paid fallback, cap responses, and redact credentials/email-like strings. The same redacted prompt is not sent twice; the reply is stored in `ai_cache`.

Nothing in the agent path changes `orbit/cluster.json`, installs packages, deletes an observation, edits dnsmasq, or turns a storm observation into a prediction or official warning.

## Dashboard

`http://<pi-alpha>:8088/` shows passes, the archive, node heartbeats, and proposals. Empty sections stay empty. A node with no heartbeat does not get a fake CPU graph. Temperature is shown only when that board wrote one.

Filters are `satellite` and `status` on `/api/status`.

ATLAS Scientific includes FM and RF-impulse panels with receiver conflicts and observation-only/safety language. Controls stay disabled until beta reports explicit capability. The separate Orbit dashboard on port 8088 is unchanged.

## Install

Clone the five clients before installing anything extra on alpha. Confirm the SSD/HDD mount split first. Then, on each board:

```bash
# Export PI_WEB_PASSWORD from a local secret source, or create the root-owned
# mode-600 var/secrets/cluster.password file. Never commit the value.
sudo bash scripts/install-node.sh
```

That is the plug-in command. It calls `scripts/orbit-install.sh --install-packages` on alpha, beta, gamma, delta, and zeta. On epsilon it installs Pi-hole and does not install Orbit. On zeta it installs Orbit and then AdGuard Home. On alpha it also shares `/srv/nas` with Samba.

`orbit-install.sh` still refuses epsilon. Without `--install-packages` it copies the code, but the Pis will not have `rtl-sdr`, ffmpeg, or the camera apps until that flag is passed. `install-node.sh` passes it. The scripts do not image the SSD, validate the new storage split, or mount the Hitachi; those migrations remain required.

SatDump is installed from apt when the package exists. If it does not, the installer tries the upstream `satdump_1.2.2_arm64.deb`. If that package does not install, the script prints the SatDump project and the capture worker keeps recording `hardware_unavailable` until the binary is on `PATH`.

Pi-hole's lists are Steven Black's unified hosts, HaGeZi Pro, HaGeZi threat intelligence, OISD small, Peter Lowe, and the PhishTank/OpenPhish list. OISD big, and the fakenews, gambling, and porn variants, are not included. AdGuard Home uses its own DNS filter plus HaGeZi Pro, HaGeZi threat intelligence, OISD small, Peter Lowe, and the same phishing list. Both send clients to 1.1.1.1, 1.0.0.1, and 9.9.9.9. Neither runs DHCP. The router should hand out epsilon's address as the only LAN DNS server.

OpenCode uses the same NVIDIA endpoint as Orbit. `install-node.sh` installs it on beta, gamma, delta, epsilon, and zeta. It does not install it on alpha, and it does not start it at boot. The launcher is `opencode`. A second session on the same board gets its own database in `/run`, because two OpenCode processes on one database deadlock. Memory is capped (384M on epsilon, 512M on beta and zeta, 640M on the camera boards), swap for that process is off, and the managed config in `/etc/opencode/opencode.json` denies edits to the boot files, Pi-hole, Samba, AdGuard, and the Orbit archive. On beta the launcher waits while `satdump` is running; any future FM/storm launcher must respect the same SDR activity. The Mac's Blender MCP is not copied onto the Pis.

Check a board:

```bash
python3 -m orbit discover
python3 -m orbit status
python3 -m orbit retest
```

## What is not verified

As of the latest checks on 5 Dec 2026 (documented 6 Dec), no Pi was reachable. These were not run on the Pis, the dongle, the cameras, or the disks:

- 128GB SSD imaging, attachment, health, USB boot, OS/application state, or SSD-backed NFS/TFTP
- Hitachi attachment, health, filesystem, or bulk-only mount at `/srv/nas`
- a live IQ capture
- a SatDump decode and a real weather image
- receive-only FM audio, local 3.5mm speaker output, storm impulses near 30MHz, or flash/RF correlation
- camera stills, night exposure, and a timelapse
- TLE download from the apartment. On 29 Nov 2026 the Mac did download NORAD 57166 and 59051 from Celestrak and planned six passes into `var/orbit`. Alpha repeats that download when its stored TLE is older than 12 hours. The Pi itself has not run the scheduler yet.
- a NIM completion
- failover while a node is unplugged
- the NFS export, because alpha was not up
- Pi-hole, AdGuard Home, and Samba, because no board was reachable to install them

The unit tests cover pass conflicts, the exclusive lock, retention, the SatDump command line, a missing receiver, the sky heuristic, a refused world-readable key, and the dashboard reading an empty-of-hardware database. They do not substitute for a pass, FM/storm verification, storage verification, or a restore.

## Recovery

- Capture log: `/srv/nas/orbit/logs/capture-<job>.log`
- A pass left `scheduled` with `hardware_unavailable` observations means the dongle or SatDump was missing. Plug the dongle into beta and wait five minutes.
- `missed` means the pass ended before a capture started.
- An SDR busy by satellite, FM, or storm mode must be reported as a conflict, not bypassed.
- If the dashboard is down on alpha: `systemctl status orbit-dashboard orbit-dispatch.timer`
- Do not silently delete `decoded/` or `camera/` to make room. Shorten `iq_hold_days_after_decode` in `orbit/cluster.json` if IQ is the thing using the disk, and enforce the documented quota/retention policy.
- Backup is a copy of `/srv/nas/orbit` on a different device, especially `orbit.db`, `decoded/`, `camera/`, and `reports/`. The SSD-backed netboot roots under `/nfs` are a separate backup job and also require a different device.
