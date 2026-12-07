#!/bin/bash
# =====================================================================
# TubeHaus Pi 4 Kiosk Installer
# Sets up TubeHaus + CEC tweaks on a Raspberry Pi 4 TV kiosk.
#
# Run as the pi user (not root - uses sudo when needed):
#   curl -L https://raw.githubusercontent.com/ZeroXSHDW/tubehaus-pi/main/deploy/config/install-kiosk.sh | bash
# =====================================================================
set -euo pipefail

USERNAME="${USER:-pi}"
HOME_DIR="/home/$USERNAME"
REPO_DIR="$HOME_DIR/tubehaus"
CHANNEL_ID="${TUBEHAUS_CHANNEL:-UCtqJjb-miZrlCYrQq4iXfgQ}"  # DJ ICEK

log() { echo "[install-kiosk] $*"; }

# ---------------------------------------------------------------- 0. Prerequisites
log "Checking prerequisites..."
command -v docker >/dev/null 2>&1 || { echo "ERROR: docker not installed. Install first: https://docs.docker.com/engine/install/"; exit 1; }
command -v docker compose >/dev/null 2>&1 || { echo "ERROR: docker compose not installed."; exit 1; }
command -v cec-client >/dev/null 2>&1 || { echo "WARNING: cec-client not found. Install: sudo apt-get install cec-utils"; }

# ---------------------------------------------------------------- 1. Clone repo
if [ ! -d "$REPO_DIR" ]; then
    log "Cloning TubeHaus repo to $REPO_DIR..."
    git clone https://github.com/ZeroXSHDW/tubehaus-pi.git "$REPO_DIR"
else
    log "Repo already exists at $REPO_DIR, pulling latest..."
    git -C "$REPO_DIR" pull
fi

cd "$REPO_DIR"

# ---------------------------------------------------------------- 2. Environment
if [ ! -f .env ]; then
    log "Creating .env from .env.example (Pi 4 kiosk settings)..."
    cp .env.example .env
    log "Edit .env if needed (TUBEHAUS_SITE, TUBEHAUS_NAME, etc.)"
else
    log ".env already exists, leaving as-is"
fi

# ---------------------------------------------------------------- 3. Start TubeHaus
log "Starting TubeHaus (docker compose up -d)..."
docker compose up -d

log "Waiting for TubeHaus to be ready..."
for i in $(seq 1 60); do
    if curl -s -f -o /dev/null "http://localhost/channel/$CHANNEL_ID" --max-time 5 2>/dev/null; then
        log "TubeHaus is ready"
        break
    fi
    sleep 2
done

# ---------------------------------------------------------------- 4. CEC auto-connect
log "Running CEC auto-connect (detects adapter, udev rules, systemd override)..."
sudo bash deploy/config/cec-auto-connect.sh

# ---------------------------------------------------------------- 5. Systemd services
log "Installing systemd services..."
sudo cp deploy/tubehaus-cec-volume.service /etc/systemd/system/
sudo cp deploy/control-dashboard.service /etc/systemd/system/
sudo cp deploy/kiosk-watchdog.service /etc/systemd/system/

# Fix service files: replace 'user' with actual username and fix paths
for svc in /etc/systemd/system/tubehaus-cec-volume.service /etc/systemd/system/tubehaus-control-dashboard.service /etc/systemd/system/tubehaus-kiosk-watchdog.service; do
    sudo sed -i "s|^User=user$|User=$USERNAME|" "$svc"
    sudo sed -i "s|WorkingDirectory=/home/user|WorkingDirectory=$HOME_DIR|" "$svc"
done
# Fix specific ExecStart paths
sudo sed -i "s|ExecStart=/usr/bin/python3 /home/user/cec_volume.py|ExecStart=/usr/bin/python3 $HOME_DIR/cec_volume.py|" /etc/systemd/system/tubehaus-cec-volume.service
sudo sed -i "s|ExecStart=/usr/bin/python3 /home/user/tubehaus/deploy/config/control-server.py|ExecStart=/usr/bin/python3 $HOME_DIR/control-server.py|" /etc/systemd/system/tubehaus-control-dashboard.service
sudo sed -i "s|ExecStart=/bin/bash /home/user/tubehaus/deploy/config/kiosk_watchdog.sh|ExecStart=/bin/bash $HOME_DIR/kiosk_watchdog.sh|" /etc/systemd/system/tubehaus-kiosk-watchdog.service

# Copy CEC volume bridge script to expected location
cp cec_volume.py "$HOME_DIR/cec_volume.py"
chmod +x "$HOME_DIR/cec_volume.py"

# Copy control dashboard files
cp deploy/config/control-server.py "$HOME_DIR/control-server.py"
cp deploy/config/control-dashboard.html "$HOME_DIR/control-dashboard.html"
chmod 644 "$HOME_DIR/control-server.py" "$HOME_DIR/control-dashboard.html"

# Copy watchdog script
cp deploy/config/kiosk_watchdog.sh "$HOME_DIR/kiosk_watchdog.sh"
chmod +x "$HOME_DIR/kiosk_watchdog.sh"

# Copy control dashboard files
cp deploy/config/control-server.py "$HOME_DIR/control-server.py"
cp deploy/config/control-dashboard.html "$HOME_DIR/control-dashboard.html"
chmod 644 "$HOME_DIR/control-server.py" "$HOME_DIR/control-dashboard.html"

# Copy watchdog script
cp deploy/config/kiosk_watchdog.sh "$HOME_DIR/kiosk_watchdog.sh"
chmod +x "$HOME_DIR/kiosk_watchdog.sh"

sudo systemctl daemon-reload
sudo systemctl enable --now tubehaus-cec-volume.service
sudo systemctl enable --now tubehaus-control-dashboard.service
sudo systemctl enable --now tubehaus-kiosk-watchdog.service

# ---------------------------------------------------------------- 6. Kiosk session (X11 + Chromium)
log "Installing kiosk session config..."
cp deploy/config/xinitrc "$HOME_DIR/.xinitrc"
cp deploy/config/bash_profile "$HOME_DIR/.bash_profile"
cp deploy/config/asoundrc "$HOME_DIR/.asoundrc"
chmod +x "$HOME_DIR/.xinitrc"

# Set the channel in xinitrc
sed -i "s|UChazRwIaQ9lKrNhBhbTQQ9Q|$CHANNEL_ID|g" "$HOME_DIR/.xinitrc"

# Copy pi-detect.sh for dynamic model detection
cp deploy/config/pi-detect.sh "$HOME_DIR/pi-detect.sh"
chmod +x "$HOME_DIR/pi-detect.sh"

# Copy CEC discover keymap tool
cp deploy/config/cec-discover-keymap.sh "$HOME_DIR/cec-discover-keymap.sh"
chmod +x "$HOME_DIR/cec-discover-keymap.sh"

# Copy Chromium extension
mkdir -p "$HOME_DIR/tubehaus_ext"
cp deploy/config/../tubehaus_ext/autoplay.js deploy/config/../tubehaus_ext/manifest.json "$HOME_DIR/tubehaus_ext/" 2>/dev/null || true
chown -R "$USERNAME:$USERNAME" "$HOME_DIR/tubehaus_ext" 2>/dev/null || true

# Copy logrotate config
sudo cp deploy/config/logrotate.conf /etc/logrotate.d/tubehaus

# ---------------------------------------------------------------- 7. HDMI audio
log "Setting up HDMI audio..."
bash deploy/config/setup-hdmi-audio.sh

# ---------------------------------------------------------------- 8. Optional: HDMI firmware config (requires reboot)
if [ -f /boot/firmware/config.txt ] || [ -f /boot/config.txt ]; then
    BOOT_CONFIG="/boot/firmware/config.txt"
    [ -f /boot/config.txt ] && [ ! -f /boot/firmware/config.txt ] && BOOT_CONFIG="/boot/config.txt"
    log "Found boot config at $BOOT_CONFIG"
    echo ""
    echo "For best HDMI reliability (no stuttering, correct refresh rate),"
    echo "add these lines to $BOOT_CONFIG (requires sudo + reboot):"
    echo "  hdmi_force_hotplug=1"
    echo "  hdmi_drive=2"
    echo "  disable_overscan=1"
    echo "  hdmi_group=1"
    echo "  hdmi_mode=16          # 1080p60Hz (use 4 for 720p60Hz)"
    echo "  max_framebuffer_width=1920"
    echo "  max_framebuffer_height=1080"
    echo "  gpu_mem=128"
    echo ""
    read -p "Apply these HDMI settings to $BOOT_CONFIG now? [y/N] " -n 1 -r
    echo
    if [[ $REPLY =~ ^[Yy]$ ]]; then
        sudo cp "$BOOT_CONFIG" "$BOOT_CONFIG.bak.$(date +%s)"
        grep -q "hdmi_force_hotplug=1" "$BOOT_CONFIG" || echo "hdmi_force_hotplug=1" | sudo tee -a "$BOOT_CONFIG" >/dev/null
        grep -q "hdmi_drive=2" "$BOOT_CONFIG" || echo "hdmi_drive=2" | sudo tee -a "$BOOT_CONFIG" >/dev/null
        grep -q "disable_overscan=1" "$BOOT_CONFIG" || echo "disable_overscan=1" | sudo tee -a "$BOOT_CONFIG" >/dev/null
        grep -q "hdmi_group=1" "$BOOT_CONFIG" || echo "hdmi_group=1" | sudo tee -a "$BOOT_CONFIG" >/dev/null
        grep -q "hdmi_mode=16" "$BOOT_CONFIG" || echo "hdmi_mode=16" | sudo tee -a "$BOOT_CONFIG" >/dev/null
        grep -q "max_framebuffer_width=1920" "$BOOT_CONFIG" || echo "max_framebuffer_width=1920" | sudo tee -a "$BOOT_CONFIG" >/dev/null
        grep -q "max_framebuffer_height=1080" "$BOOT_CONFIG" || echo "max_framebuffer_height=1080" | sudo tee -a "$BOOT_CONFIG" >/dev/null
        grep -q "gpu_mem=128" "$BOOT_CONFIG" || echo "gpu_mem=128" | sudo tee -a "$BOOT_CONFIG" >/dev/null
        log "HDMI settings applied to $BOOT_CONFIG. REBOOT REQUIRED."
    fi
fi

# ---------------------------------------------------------------- 9. Done
log "============================================="
log "TubeHaus Pi 4 Kiosk install complete!"
log ""
log "TubeHaus:        http://<pi-ip>:80"
log "Control dashboard: http://<pi-ip>:8766"
log "CEC bridge:      http://localhost:8765 (volume, navigation, power)"
log ""
log "Pi 4 specific tools installed:"
log "  $HOME_DIR/pi-detect.sh          - Detects Pi model, HDMI output, ALSA card"
log "  $HOME_DIR/cec-discover-keymap.sh - Maps TV remote CEC codes"
log ""
log "Next steps:"
log "  1. Reboot to start X11 + Chromium kiosk automatically"
log "  2. Or start manually: startx"
log "  3. Edit personal preferences: ~/.config/tubehaus/preferences.env (private repo)"
log "  4. Run cec-discover-keymap.sh to map your remote: sudo bash ~/cec-discover-keymap.sh 30"
log "============================================="