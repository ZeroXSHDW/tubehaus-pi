> [!NOTE]
> # 🍺 TubeHaus Pi 4 Kiosk — Raspberry Pi 4 TV Kiosk with HDMI-CEC
> This is **ZeroXSHDW's fork** of TubeHaus with **Pi 4 kiosk tweaks** — HDMI-CEC remote control, autoplay, watchdog, and thermal management.
> 
> **The original TubeHaus is at:** https://github.com/biolend83/tubehaus
> **This repo is a kiosk-optimized fork** — it runs TubeHaus as a dedicated TV appliance on a Raspberry Pi 4.

<div align="center">

<img src="docs/icon.svg" width="120" height="120" alt="TubeHaus Pi 4 Kiosk">

# TubeHaus Pi 4 Kiosk

### YouTube on your Raspberry Pi 4 TV, controlled by your TV remote (HDMI-CEC)

A complete, self-contained TV kiosk: auto-plays your channels, remembers position across reboots, and lets your TV remote control everything — volume, playback, navigation, power.

[![License: AGPL-3.0](https://img.shields.io/badge/license-AGPL--3.0-blue)](LICENSE)
![Docker: arm64](https://img.shields.io/badge/docker-arm64-2496ED?logo=docker&logoColor=white)
![Pi 4](https://img.shields.io/badge/pi-4-009244?logo=raspberry-pi&logoColor=white)
![Kiosk](https://img.shields.io/badge/kiosk-ready-FF6B35?logo=raspberry-pi&logoColor=white)

**[⚡ One-Command Install](#-one-command-install)** &nbsp;·&nbsp; **[📖 Full Setup Guide](DEPLOY_PI4.md)** &nbsp;·&nbsp; **[🔧 Tweaks](https://github.com/ZeroXSHDW/tubehaus-cec-tweaks)** &nbsp;·&nbsp; **[📺 Demo](https://github.com/ZeroXSHDW/tubehaus-cec-tweaks#demo-video)**

</div>

---

## 🎯 What This Is

| Feature | How It Works on Pi 4 |
|---------|---------------------|
| **🎮 TV Remote Control** | HDMI-CEC bridge exposes volume/mute/next/prev/play/pause/navigation/power on `:8765` |
| **📺 Auto-Play Kiosk** | Chromium extension walks channel catalogues by view count, persists queue in localStorage |
| **🔄 Self-Healing** | Watchdog restarts Chromium, X11, CEC bridge, audio if any component dies |
| **📱 QR Code Pairing** | Scan QR on TV → opens Send-to-TV UI on phone → tap video → plays on TV |
| **🌡️ Thermal Guard** | Auto-reduces quality when Pi throttles, restores when cool |
| **📊 Control Dashboard** | Glass-themed web UI at `:8766` — volume, now-playing, queue, CEC keymap, logs |

---

## 📸 Screenshots

### TV Kiosk — Auto-Playing DJ ICEK Channel
![TV Kiosk](docs/screenshot-home.jpg)

### Control Dashboard — Glass Theme
![Control Dashboard](docs/screenshot-home.jpg)

### QR Code Pairing — "Send to TV"
![QR Code](docs/social-preview.png)

> **Live demo:** See the CEC tweaks repo for a demo video: https://github.com/ZeroXSHDW/tubehaus-cec-tweaks#demo-video

---

## ⚡ One-Command Install

Run as the `pi` user (not root) on a fresh Raspberry Pi OS (64-bit):

```bash
curl -L https://raw.githubusercontent.com/ZeroXSHDW/tubehaus-pi/main/deploy/config/install-kiosk.sh | bash
```

**What it does:**
1. Installs Docker + docker compose
2. Clones this repo to `~/tubehaus`
3. Starts TubeHaus + Caddy + bgutil (PO tokens for live streams)
4. Detects CEC adapter, installs udev rules, creates systemd override
5. Installs 3 systemd services: CEC bridge (`:8765`), Dashboard (`:8766`), Watchdog
6. Sets up X11 autologin + Chromium kiosk session (loads AutoPlay extension)
7. Configures HDMI audio (vc4hdmi, card 1)
8. Optionally applies Pi 4 firmware HDMI settings (1080p60, no overscan)

**After reboot:** Pi auto-logs in, starts X11, launches Chromium kiosk at `http://localhost/`, auto-plays DJ ICEK channel, connects to CEC bridge.

---

## 🎮 TV Remote Controls (Default CEC Mapping)

| Remote Button | CEC Code | Action |
|--------------|----------|--------|
| Volume + | 0x41 | Volume up (5%) |
| Volume - | 0x42 | Volume down (5%) |
| Mute | 0x43 | Toggle mute |
| Next Track | 0x46 | Next video |
| Previous Track | 0x47 | Previous video |
| Play/Pause | 0x44 | Play / Pause |
| Power | 0x36 | TV standby |
| ▲ / ▼ / ◀ / ▶ | 0x01-0x04 | Navigate TubeHaus UI |
| OK / Select | 0x00 | Select / Enter |
| Back | 0x05 | Back / Escape |
| Home | 0x06 | Go home |
| Info | 0x07 | Show OSD |
| Number 1-9 | — | Jump to playlist channel |
| Number 0 | — | Next playlist channel |

**Custom remote?** Run `sudo bash ~/cec-discover-keymap.sh 30` and press every button — it outputs a CEC_KEY_MAP for your systemd override.

---

## 📱 QR Code "Send to TV" Pairing

The kiosk displays a QR code on first boot (and on demand via `?cast=<deviceId>` URL):

1. **TV shows QR** with `tubehaus-pi` device ID
2. **Scan with phone camera** → opens `http://<pi-ip>/?cast=<deviceId>`
3. **TubeHaus web UI opens** with "TV connected — pick a video to send"
4. **Tap any video** → instantly plays on TV via CEC bridge

This uses the standard **Send to TV** protocol (DIAL/CAST) — no Chromecast needed, works with any browser.

---

## 🏗️ Pi 4 Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                    RASPBERRY PI 4                            │
├─────────────────────────────────────────────────────────────┤
│  HDMI ────► TV (CEC)                                         │
│    │                                                         │
│    ▼                                                         │
│  ┌────────────────────────────────────────────────────────┐  │
│  │ X11 + openbox + Chromium (kiosk, --load-extension)     │  │
│  │   └─ tubehaus_ext/autoplay.js (content script)         │  │
│  │       └─ Connects to CEC bridge :8765                   │  │
│  └────────────────────────────────────────────────────────┘  │
│    │                    │                    │               │
│    ▼                    ▼                    ▼               │
│ ┌─────────┐        ┌──────────┐        ┌──────────┐        │
│ │ TubeHaus│        │  CEC     │        │ Control  │        │
│ │ Server  │◄──────►│  Bridge  │◄──────►│ Dashboard│        │
│ │ :3010   │  HTTP  │  :8765   │  HTTP  │  :8766   │        │
│ └────┬────┘        └────┬─────┘        └────┬─────┘        │
│      │                  │                   │               │
│      ▼                  ▼                   ▼               │
│ ┌────────────────────────────────────────────────────────┐  │
│ │              Docker Compose Stack                       │  │
│ │  tubehaus (server) + caddy (web) + bgutil (PO tokens)  │  │
│ └────────────────────────────────────────────────────────┘  │
│      │                                                       │
│      ▼                                                       │
│  YouTube (via Cloudflare WARP proxy)                         │
└─────────────────────────────────────────────────────────────┘
```

---

## 🔧 Manual Setup (If Not Using Install Script)

```bash
# 1. Clone repo
git clone https://github.com/ZeroXSHDW/tubehaus-pi.git
cd tubehaus

# 2. Configure (Pi 4 kiosk defaults: no auth, 720p max, prefetch 2)
cp .env.example .env
# Edit .env if needed (TUBEHAUS_SITE, TUBEHAUS_NAME, TUBEHAUS_CHANNEL)

# 3. Start TubeHaus
docker compose up -d

# 4. CEC auto-connect (detects adapter, udev rules, systemd override)
sudo bash deploy/config/cec-auto-connect.sh

# 5. Install systemd services
sudo cp deploy/tubehaus-cec-volume.service /etc/systemd/system/
sudo cp deploy/control-dashboard.service /etc/systemd/system/
sudo cp deploy/kiosk-watchdog.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now tubehaus-cec-volume tubehaus-control-dashboard tubehaus-kiosk-watchdog

# 6. X11 + Chromium kiosk config
cp deploy/config/xinitrc ~/.xinitrc
cp deploy/config/bash_profile ~/.bash_profile
cp deploy/config/asoundrc ~/.asoundrc
chmod +x ~/.xinitrc

# 7. HDMI audio
bash deploy/config/setup-hdmi-audio.sh

# 8. (Optional) Firmware HDMI settings for 1080p60 reliability
# Adds to /boot/firmware/config.txt: hdmi_force_hotplug=1, hdmi_drive=2, etc.
```

---

## 📊 Control Dashboard (Port 8766)

Open `http://<pi-ip>:8766` from any device on your LAN:

- **Bridge Status** — CEC connection, volume, mute, TV power, VPN/WARP
- **Now Playing** — Title, channel, progress bar (from CEC now-playing sync)
- **Volume Slider** — Hardware-synced slider + quick buttons (0/40/75%)
- **Playback Controls** — Next, Previous, Play/Pause, TV Standby, Input Switch
- **Channel Switcher** — Dropdown to jump between playlist channels
- **Settings Panel** — Auto-standby, channel rotation, history size, max height, channel IDs
- **Queue & History** — Refresh queue, clear history
- **Bridge Logs** — Real-time CEC bridge log tail
- **CEC Devices** — Discovered HDMI-CEC devices on the bus
- **Key Discovery** — Web UI to map your remote's CEC codes (requires CEC_DEBUG=1)
- **System Controls** — Restart CEC bridge, restart kiosk, check TubeHaus, shut down Pi
- **Sleep Timer** — Set minutes until TV standby
- **TV Remote Navigator** — On-screen D-pad for testing

---

## 🛡️ Watchdog (Auto-Recovery)

The `kiosk_watchdog.sh` runs as a systemd service and monitors:

| Component | Check | Recovery Action |
|-----------|-------|-----------------|
| **Chromium** | Process alive, remote debugging port 9222 responds | `systemctl restart tubehaus-kiosk-watchdog` (respawns X11) |
| **X11** | `xset q` succeeds | Restart getty@tty1 → respawns startx |
| **CEC Bridge** | `curl localhost:8765/health` | `systemctl restart tubehaus-cec-volume` |
| **Audio** | ALSA card RUNNING state, speaker-test | Re-run `setup-hdmi-audio.sh`, reload ALSA |
| **TubeHaus** | HTTP 200 on `/channel/<id>` | Log warning, wait for docker healthcheck |
| **Thermal** | CPU temp > 80°C | Reduce quality via `/api/p/thermal/quality` |

Logs: `~/kiosk_watchdog.log` (rotated daily, 7 days kept via logrotate)

---

## 🌡️ Thermal Quality Management

Pi 4 throttles at 80°C. The watchdog detects this and calls:

```bash
curl -X POST http://localhost:3010/api/p/thermal/quality \
  -H "Content-Type: application/json" \
  -d '{"max_height": 480}'
```

TubeHaus server then serves only ≤480p streams (H.264, hardware decode). When temp drops < 70°C, quality restores to your configured max.

---

## 📁 Key Files in This Repo

```
tubehaus-pi/
├── DEPLOY_PI4.md                    # Complete Pi 4 setup guide
├── docker-compose.yml               # TubeHaus + Caddy + bgutil
├── .env.example                     # Pi 4 kiosk defaults
├── cec_volume.py                    # CEC bridge (copied to ~/cec_volume.py)
├── tubehaus_ext/
│   ├── manifest.json                # Chromium extension manifest v3
│   └── autoplay.js                  # Auto-play content script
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
│   │   ├── control-dashboard.html   # Glass-themed control UI
│   │   ├── control-server.py        # Dashboard HTTP server
│   │   ├── asoundrc                 # HDMI audio default (card 1)
│   │   └── bash_profile             # Auto-startx on tty1 login
│   ├── tubehaus-cec-volume.service  # CEC bridge systemd unit
│   ├── control-dashboard.service    # Dashboard systemd unit
│   └── kiosk-watchdog.service       # Watchdog systemd unit
└── server/tubehaus_server.py        # Patched: H.264 only for Pi 4 HW decode
```

---

## 🔗 Related Repos

| Repo | Purpose |
|------|---------|
| **tubehaus-pi** (this) | Main deployment, Pi 4 kiosk config, Docker stack |
| **tubehaus-cec-tweaks** | Advanced CEC tools, extended watchdog, private prefs |

---

## 📜 Original TubeHaus (Minimal Reference)

> This fork is built on **TubeHaus** by [biolend83](https://github.com/biolend83/tubehaus). The original project provides:
> - YouTube-like web UI (home, search, channels, player, library)
> - Own YouTube engine (no Invidious since 1.6) — talks to YouTube directly
> - Cloudflare WARP proxy mode for residential IP egress
> - Live captions via whisper.cpp, SponsorBlock, DeArrow, Return YouTube Dislike
> - Offline downloads (1080p/4K merged with ffmpeg), watch-together rooms
> - 16 languages, import/export (Google Takeout, NewPipe, FreeTube, OPML)
> - Apps for Android, Windows, macOS, Linux, iOS (connect to your server)
> 
> **For the full original README, apps, and documentation:** https://github.com/biolend83/tubehaus

---

## 📄 License

AGPL-3.0 — same as upstream TubeHaus. See [LICENSE](LICENSE).

---

## 🙏 Credits

- **biolend83** — Original TubeHaus (engine, UI, WARP, whisper.cpp, etc.)
- **Invidious team** — API shapes and YouTube reverse-engineering
- **shaka-project** — Shaka Player (DASH/HLS playback)
- **ggml-org/whisper.cpp** — Live captions
- **Cloudflare WARP** — Residential IP egress
- **CEC-utils / libcec** — HDMI-CEC communication