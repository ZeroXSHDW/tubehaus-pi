# TubeHaus Pi 4 Kiosk — Quickstart (30 seconds)

## Prerequisites
- Raspberry Pi 4 (2GB/4GB/8GB)
- Raspberry Pi OS 64-bit (Bookworm or newer)
- HDMI-CEC capable TV
- Internet connection

## One-Line Install

```bash
curl -L https://raw.githubusercontent.com/ZeroXSHDW/tubehaus-pi/main/deploy/config/install-kiosk.sh | bash
```

**That's it.** Reboot and your TV will auto-play YouTube via your remote.

---

## What Happens During Install

| Step | Time | What It Does |
|------|------|--------------|
| 1. Docker | ~30s | Installs Docker + compose |
| 2. Clone | ~10s | Gets this repo to `~/tubehaus` |
| 3. Containers | ~60s | Starts TubeHaus + Caddy + bgutil |
| 4. CEC Setup | ~15s | Detects HDMI-CEC adapter, udev rules |
| 5. Services | ~5s | Installs systemd units (CEC, Dashboard, Watchdog) |
| 6. Kiosk Config | ~5s | X11 autologin + Chromium kiosk + extension |
| 7. HDMI Audio | ~5s | Sets vc4hdmi (card 1) as default |
| 8. Firmware (optional) | ~10s | Adds 1080p60 HDMI config (requires reboot) |

**Total: ~2-3 minutes**

---

## After Reboot

1. **TV shows** TubeHaus home page → auto-plays DJ ICEK channel
2. **Your TV remote works**: Volume ±, Mute, Next/Prev, Play/Pause, Arrows, OK, Back, Home
3. **Control dashboard**: `http://<pi-ip>:8766` (from phone/laptop)
4. **CEC bridge API**: `http://<pi-ip>:8765` (for custom integrations)

---

## Customize Your Channel

Edit the private prefs (not in this repo):

```bash
mkdir -p ~/.config/tubehaus
cat > ~/.config/tubehaus/preferences.env <<'EOF'
CHANNEL_IDS='UCtqJjb-miZrlCYrQq4iXfgQ,UCxxxxxxxxxxxxxxxxxxxx'
EOF
```

First ID in the list is the startup channel.

---

## Map Your Remote (If Buttons Don't Work)

```bash
sudo bash ~/cec-discover-keymap.sh 30
# Press every button on your remote during the 30 seconds
```

Add any unmapped codes to the systemd override:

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
sudo systemctl restart tubehaus-cec-volume
```

---

## Useful Commands

| Task | Command |
|------|---------|
| Check all services | `systemctl status tubehaus-cec-volume tubehaus-control-dashboard tubehaus-kiosk-watchdog` |
| View CEC logs | `journalctl -u tubehaus-cec-volume -f` |
| View watchdog logs | `tail -f ~/kiosk_watchdog.log` |
| Restart kiosk | `sudo systemctl restart tubehaus-kiosk-watchdog` |
| Update TubeHaus | `cd ~/tubehaus && git pull && docker compose pull && docker compose up -d` |
| Check TubeHaus health | `docker compose exec tubehaus python3 /app/server/tubehaus_server.py --doctor` |
| Shutdown Pi | `sudo poweroff` (or use dashboard button) |

---

## Troubleshooting Quick Reference

| Symptom | Fix |
|---------|-----|
| No video / black screen | `sudo systemctl restart tubehaus-kiosk-watchdog` |
| No audio | `speaker-test -c 2 -t wav -D hw:1,0` → check `cat /proc/asound/cards` |
| Remote not working | `cec-client -s -d 1 -t p -o TubeHaus` → run `cec-discover-keymap.sh` |
| CEC bridge offline | `systemctl status tubehaus-cec-volume` → check `/dev/cec*` exists |
| Video stutters | Set `TUBEHAUS_MAX_HEIGHT=720` in `.env`, ensure `gpu_mem=128` in `/boot/firmware/config.txt` |
| "Sign in to confirm" | YouTube flagged IP → wait, or enable WARP in `.env` (`TUBEHAUS_WARP=1`) |

---

## Files You'll Touch

| File | Purpose |
|------|---------|
| `~/tubehaus/.env` | Docker config (quality, auth, channel) |
| `~/.config/tubehaus/preferences.env` | **Private** — channel list, theme, quality |
| `~/tubehaus/deploy/config/xinitrc` | X11 + Chromium launch (sources `pi-detect.sh`) |
| `~/tubehaus/deploy/config/pi-detect.sh` | Auto-detects Pi model, HDMI output, ALSA card |
| `/etc/systemd/system/tubehaus-cec-volume.service.d/override.conf` | CEC adapter, key map, debug flags |
| `~/kiosk_watchdog.log` | Watchdog activity (rotated daily) |
| `~/cec_volume.log` | CEC bridge traffic (rotated daily) |

---

## Architecture at a Glance

```
TV (HDMI-CEC) ◄──► Pi 4 (vc4hdmi audio + CEC)
                      │
        ┌─────────────┼─────────────┐
        ▼             ▼             ▼
   Chromium       CEC Bridge      Dashboard
   (kiosk, ext)   (:8765)         (:8766)
        │             │             │
        └─────────────┼─────────────┘
                      ▼
              Docker Compose
         ┌──────────┬──────────┐
         ▼          ▼          ▼
      TubeHaus    Caddy      bgutil
      (server)    (web)    (PO tokens)
         │
         ▼
   Cloudflare WARP (optional)
         │
         ▼
      YouTube
```

---

## Backup & Restore

Backup your entire kiosk configuration:

```bash
# Create backup
sudo bash ~/tubehaus/deploy/config/backup-kiosk.sh backup

# Restore from backup (replace with your backup directory)
sudo bash ~/tubehaus/deploy/config/backup-kiosk.sh restore /home/user/tubehaus-backup-20241207-120000
```

Backups include:
- All config files (.env, .xinitrc, .bash_profile, .asoundrc)
- CEC bridge, dashboard, watchdog scripts
- Chromium extension (tubehaus_ext/)
- Private preferences (~/.config/tubehaus/preferences.env)
- Systemd override (/etc/systemd/system/tubehaus-cec-volume.service.d/override.conf)
- Docker volume (ytlib.json - your library)

---

## System Info Dashboard

Open `http://<pi-ip>:8766` → **System Info** card shows:
- Pi model, OS, kernel, uptime
- Temperature (color-coded: green <70°C, yellow 70-75°C, red >75°C)
- Memory usage, disk space
- CEC adapter status
- Docker container status
- Systemd service status
- Copy JSON button for debugging

---

- **Full guide**: [DEPLOY_PI4.md](DEPLOY_PI4.md)
- **Advanced CEC tools**: [tubehaus-cec-tweaks](https://github.com/ZeroXSHDW/tubehaus-cec-tweaks)
- **Original TubeHaus**: [biolend83/tubehaus](https://github.com/biolend83/tubehaus)

---

**Enjoy your Pi 4 YouTube kiosk!** 🎮📺