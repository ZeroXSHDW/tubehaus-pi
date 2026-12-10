# TubeHaus on Raspberry Pi 4 - Complete Kiosk Setup

This guide covers deploying TubeHaus as a dedicated TV kiosk on a Raspberry Pi 4, with full CEC remote control, hardware-accelerated video playback, and auto-play functionality.

## 🎯 What You Get

- **TubeHaus server** running in Docker (ARM64)
- **Caddy** reverse proxy on port 80 (plain HTTP for LAN)
- **CEC volume bridge** - TV remote volume/mute/navigation over HDMI
- **Chromium kiosk mode** with AutoPlay extension
- **Auto-play channel** (DJ ICEK by default) - walks catalogue by view count
- **TV remote control** - volume, play/pause, next/prev, navigation
- **Watchdog** - auto-recovers Chromium/X11/CEC on failure
- **Log rotation** - prevents disk fill

## 📋 Requirements

- Raspberry Pi 4 (2GB, 4GB, or 8GB)
- Raspberry Pi OS (64-bit recommended)
- HDMI-CEC capable TV + HDMI cable
- CEC adapter (built into Pi 4 HDMI port works with `vc4-hdmi` overlay)
- 16GB+ microSD card

## ⚡ Quick Install (One Command)

```bash
# Run as the pi user (not root)
curl -L https://raw.githubusercontent.com/ZeroXSHDW/tubehaus-pi/main/deploy/config/install-kiosk.sh | bash
```

This will:
1. Install Docker + docker compose if missing
2. Clone the repo to `~/tubehaus`
3. Start TubeHaus + Caddy + bgutil (PO tokens)
4. Configure CEC adapter + udev rules + systemd override
5. Install systemd services (CEC bridge, control dashboard, watchdog)
6. Set up X11 autologin + Chromium kiosk session
7. Configure HDMI audio (vc4hdmi)
8. Optionally apply Pi 4 firmware HDMI settings

## 🔧 Post-Install Steps

### 1. Reboot
```bash
sudo reboot
```

After reboot, the Pi will:
- Auto-login on tty1
- Start X11 + openbox
- Launch Chromium in kiosk mode at `http://localhost/`
- Auto-play the DJ ICEK channel (most popular videos first)
- Connect to CEC bridge for remote control

### 2. Access Interfaces
- **TubeHaus UI**: `http://<pi-ip>:80` (your LAN IP)
- **Control Dashboard**: `http://<pi-ip>:8766` (CEC status, now-playing, remote control)
- **CEC Bridge API**: `http://localhost:8765` (volume, track, power endpoints)

### 3. Map Your TV Remote (if needed)
The default CEC key map covers common remotes. If your remote buttons don't work:

```bash
# Run for 30 seconds, press every button on your remote
sudo bash ~/cec-discover-keymap.sh 30
```

This will show unmapped CEC operands. Add them to the systemd override:

```bash
sudo mkdir -p /etc/systemd/system/tubehaus-cec-volume.service.d
cat > /etc/systemd/system/tubehaus-cec-volume.service.d/override.conf <<'EOF'
[Service]
Environment="CEC_ADAPTER=/dev/cec0"
Environment="CEC_NAME=TubeHaus"
Environment="CEC_HANDLE_POWER=1"
Environment="CEC_KEY_MAP={"0x5a":"volume_up","0x5b":"volume_down"}"
EOF
sudo systemctl daemon-reload
sudo systemctl restart tubehaus-cec-volume.service
```

### 4. Customize Channels
Edit your private preferences (not in this repo):
```bash
mkdir -p ~/.config/tubehaus
cat > ~/.config/tubehaus/preferences.env <<'EOF'
CHANNEL_IDS='UCtqJjb-miZrlCYrQq4iXfgQ,UCxxxxxxxxxxxxxxxxxxxx'
EOF
```

The xinitrc sources this and uses the first channel ID.

## 🛠️ Pi 4 Optimizations Included

### Video Playback (Hardware Decode)
- **H.264 only** - VP9/AV1 are software decode and stutter on Pi 4
- Server patches `tubehaus_server.py` to offer only `avc1` codec
- Chromium flags: `--enable-accelerated-video-decode`, `--use-gl=egl`, `--enable-gpu-rasterization`

### Memory Management
- `--js-flags=--max-old-space-size=128` (2GB Pi) or 256 (4GB+) 
- `--renderer-process-limit=1`
- `--disable-renderer-accessibility` (saves ~50MB RAM)

### GPU Memory
- `gpu_mem=128` in `/boot/firmware/config.txt` (required for 1080p60 decode)

### HDMI Reliability
```
hdmi_force_hotplug=1
hdmi_drive=2
disable_overscan=1
hdmi_group=1
hdmi_mode=16          # 1080p60Hz (use 4 for 720p60Hz)
max_framebuffer_width=1920
max_framebuffer_height=1080
```

### Chromium Flags (Pi 4 Specific)
```bash
--enable-gpu --ignore-gpu-blocklist --enable-gpu-rasterization
--enable-oop-rasterization --enable-accelerated-video-decode
--enable-accelerated-mjpeg-decode --enable-accelerated-webm-decoding
--enable-gpu-memory-buffer-video-frames --enable-hardware-overlays
--enable-zero-copy --use-angle=gles --enable-native-gpu-memory-buffers
--alsa-output-device=hw:1,0 --allow-autoplay-with-sound
```

## 📁 File Layout

```
~/tubehaus/                          # Main repo (docker compose, web, server)
├── deploy/
│   ├── config/
│   │   ├── install-kiosk.sh         # One-command installer
│   │   ├── xinitrc                  # X11 session (sources pi-detect.sh)
│   │   ├── pi-detect.sh             # Auto-detects Pi model, HDMI, ALSA
│   │   ├── cec-auto-connect.sh      # CEC adapter + udev + systemd
│   │   ├── cec-discover-keymap.sh   # Maps your remote's CEC codes
│   │   ├── setup-hdmi-audio.sh      # ALSA config for vc4hdmi
│   │   ├── kiosk_watchdog.sh        # Watchdog: chromium/X11/CEC/audio
│   │   ├── logrotate.conf           # Log rotation
│   │   ├── asoundrc                 # HDMI audio default
│   │   └── bash_profile             # Auto-startx on tty1 login
│   ├── tubehaus-cec-volume.service  # CEC bridge systemd unit
│   ├── control-dashboard.service    # Web dashboard systemd unit
│   └── kiosk-watchdog.service       # Watchdog systemd unit
├── cec_volume.py                    # CEC bridge (copied to ~/cec_volume.py)
├── tubehaus_ext/
│   ├── manifest.json                # Chromium extension manifest
│   └── autoplay.js                  # Auto-play content script
└── .env                             # Your config (copy from .env.example)
```

## 🎮 TV Remote Controls (Default Mapping)

| CEC Code | Action |
|----------|--------|
| 0x41 | Volume Up |
| 0x42 | Volume Down |
| 0x43 | Mute Toggle |
| 0x46 | Next Video |
| 0x47 | Previous Video |
| 0x44 | Play/Pause |
| 0x36 | Power Off TV |
| 0x01/0x02/0x03/0x04 | Up/Down/Left/Right |
| 0x00 | Select/Enter |
| 0x05 | Back/Escape |
| 0x06 | Home |
| 0x07 | Info (OSD) |

## 🔍 Troubleshooting

### CEC not working?
```bash
# Check adapter
ls -la /dev/cec*
cec-client -s -d 1 -t p -o TubeHaus

# Check service
systemctl status tubehaus-cec-volume
journalctl -u tubehaus-cec-volume -f

# Re-run auto-connect
sudo bash ~/tubehaus/deploy/config/cec-auto-connect.sh
```

### No audio?
```bash
# Check ALSA cards
cat /proc/asound/cards
# Should show vc4hdmi at card 1

# Test
speaker-test -c 2 -t wav -D hw:1,0
```

### Chromium crashes / black screen?
```bash
# Check watchdog logs
tail -f ~/kiosk_watchdog.log

# Check X11
cat ~/.local/share/xorg/Xorg.0.log

# Restart watchdog
sudo systemctl restart tubehaus-kiosk-watchdog
```

### Video stuttering?
- Ensure `gpu_mem=128` in `/boot/firmware/config.txt` and rebooted
- Check `TUBEHAUS_MAX_HEIGHT=1080` in `.env` (forces 1080p max)
- Verify hardware decode: `chrome://gpu` in Chromium (remote debugging port 9222)

## 🎧 Genre Hubs (Rap + EDM)

One-tap hubs for trending music, under **Genre hubs** in the guide menu
(`/feed/hubs`), with matching chips on the Music page:

| Hub | Key | Sources |
|-----|-----|---------|
| 🇺🇸 US Rap | `us-rap` | 17 seed artists' channels + search, `gl=US` |
| 🇷🇺 Russian Rap | `ru-rap` | 14 seed artists (Моргенштерн, Элджей, FEDUK…), `gl=RU`, `hl=ru` |
| 🇬🇧 UK Rap | `uk-rap` | 14 seed artists (Central Cee, Skepta, Dave…), `gl=GB` |
| 🎧 EDM Live sets | `edm-live` | 14 EDM channels (Cercle, Boiler Room…) + live-set search |

Modes per hub: **Trending** (newest uploads + this week's search),
**All-time / previously trending** (channels' popular tabs, merged with the
snapshot archive — see below), and **Live** (EDM only: streams happening now).
**Play all** plays video (queue), **Audio only** sends it to the music player,
**Shuffle** shuffles the video queue, **Refresh** rebuilds the list bypassing
the 30-minute cache.

- Server endpoint: `GET /api/p/yt/hub?key=<key>&mode=<mode>` (add `&fresh=1`
  to rebuild). Seed channels and queries live in the `HUBS` dict in
  `server/tubehaus_server.py` — edit there to tune a hub.
- The server keeps the seed-channel items it serves under Trending/Live in
  `/data/hub-snapshots.json` (the `tubehaus-data` volume, ~1 MB) and merges
  them into All-time, so "previously trending" accumulates real history.
- **Kiosk autoplay**: the hub page's **TV kiosk** button sets
  `localStorage["th_hub_profile"] = "<key>:<mode>"`; the Chromium extension
  (`tubehaus_ext/autoplay.js`, the canonical copy — the repo-root and
  `~/tubehaus_ext/` copies are mirrors) then queues that hub instead of the
  EDM channel walk. Switching takes effect without restarting Chromium:
  the hub page fires a `th-hub-profile` document event and the extension
  also re-reads the profile on every queue fetch (hourly background
  refresh), so the video playing now finishes and playback continues in
  the new hub. The dashboard (http://<pi-ip>:8766, Genre Hubs card) can
  also set it from a phone: control-server.py proxies the choice to
  `POST /api/p/yt/hub/profile` on TubeHaus (stored in
  `/data/hub-profile.txt`), and the extension polls that endpoint every
  30s. Rap hubs and `edm-live:live` use the hub endpoint;
  `edm-live:now`/`evergreen` keep the channel walk. To revert to the default
  EDM channels: `localStorage.removeItem("th_hub_profile")` in the kiosk
  browser console, or set it to `edm-live:now`. A hub outage falls back to
  the channel walk automatically.

Deploying hub changes to an existing Pi (the server and web are
bind-mounted, so no image rebuild is needed):

```bash
cd ~/tubehaus && git pull
docker compose restart tubehaus caddy
cp tubehaus_ext/autoplay.js ~/tubehaus_ext/autoplay.js   # kiosk extension
# then restart Chromium (or reboot) so it reloads the extension
```

Verify: open `/feed/hubs?key=ru-rap&mode=now`, or
`curl 'http://localhost/api/p/yt/hub?key=us-rap&mode=now' | head -c 300`.
Tests: `python3 -m unittest tests.test_server.HubTests`.

Bare `/feed/hubs` (no key/mode) reopens the last-used hub
(`localStorage["yt.hubLast"]`). The dashboard Genre Hubs card includes
Classics (`evergreen`) buttons for every hub.

On **this Pi**, the live :8766 dashboard is the richer
`tubehaus-cec-tweaks` tree, deployed to `~/control-server.py` +
`~/control-dashboard.html` and run by `tubehaus-control-dashboard.service`
(it carries the same `/hub-profile` proxy and Genre Hubs card). The repo's
`deploy/config/` copies are the simpler variant for fresh installs — don't
overwrite `~/` from them on this Pi without porting the tweaks dashboard.
Note the `tubehaus` container must be restarted after editing the
bind-mounted `server/tubehaus_server.py`, or it keeps serving the old code
(hub endpoints 404); web edits need no restart (Caddy mounts `./web`).

## 🔄 Updating

```bash
cd ~/tubehaus
git pull
docker compose pull
docker compose up -d
sudo bash deploy/config/install-kiosk.sh  # Re-runs config steps
```

## 💾 Backup & Restore

```bash
# Create backup (includes config, prefs, extension, systemd override, Docker library)
sudo bash ~/tubehaus/deploy/config/backup-kiosk.sh backup

# Restore from backup
sudo bash ~/tubehaus/deploy/config/backup-kiosk.sh restore /home/user/tubehaus-backup-20241207-120000
```

Backups include:
- All config files (.env, .xinitrc, .bash_profile, .asoundrc)
- CEC bridge, dashboard, watchdog scripts
- Chromium extension (tubehaus_ext/)
- Private preferences (~/.config/tubehaus/preferences.env)
- Systemd override (/etc/systemd/system/tubehaus-cec-volume.service.d/override.conf)
- Docker volume (ytlib.json - your library: subscriptions, history, playlists)

## 📊 System Info Dashboard

Open `http://<pi-ip>:8766` → **System Info** card (auto-refreshes every 30s):
- Pi model, OS, kernel, uptime
- Temperature (color-coded: green <70°C, yellow 70-75°C, red >75°C)
- Memory usage, disk space
- CEC adapter status
- Docker container status (TubeHaus, Caddy, bgutil)
- Systemd service status (CEC, Dashboard, Watchdog, Docker)
- Copy JSON button for debugging/support

## 📚 Related Repos

- **tubehaus-pi** (this repo): Main deployment, Pi 4 kiosk config
- **tubehaus-cec-tweaks**: Advanced CEC tools, extended watchdog, control dashboard

## 📄 License

AGPL-3.0 — same as upstream TubeHaus. See [LICENSE](LICENSE).