#!/bin/bash
# TubeHaus Kiosk - One-Command Deploy Script
# Installs all systemd services, copies config files, and enables everything.
#
# Usage (as root or with sudo):
#   sudo bash deploy/install-services.sh
#
# What it does:
#   1. Installs cec-utils if missing
#   2. Copies cec_volume.py to /home/user/cec_volume.py
#   3. Copies control-server.py + control-dashboard.html to /home/user/
#   4. Copies kiosk_watchdog.sh to /home/user/kiosk_watchdog.sh
#   5. Installs all three systemd service units
#   6. Enables and starts all services
#   7. Verifies endpoints respond
set -euo pipefail

USER_HOME="${USER_HOME:-/home/user}"
REPO_DIR="${REPO_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
CEC_VOLUME="$REPO_DIR/cec_volume.py"
CONTROL_SERVER="$REPO_DIR/deploy/config/control-server.py"
CONTROL_DASHBOARD="$REPO_DIR/deploy/config/control-dashboard.html"
WATCHDOG="$REPO_DIR/deploy/config/kiosk_watchdog.sh"
PI_DETECT="$REPO_DIR/deploy/config/pi-detect.sh"
XINITRC="$REPO_DIR/deploy/config/xinitrc"
ASOUNDRC="$REPO_DIR/deploy/config/asoundrc"
BASH_PROFILE="$REPO_DIR/deploy/config/bash_profile"
SETUP_HDMI_AUDIO="$REPO_DIR/setup-hdmi-audio.sh"
CEC_AUTO_CONNECT="$REPO_DIR/deploy/config/cec-auto-connect.sh"
CEC_DISCOVER_KEYMAP="$REPO_DIR/deploy/config/cec-discover-keymap.sh"
EXT_DIR="$REPO_DIR/tubehaus_ext"

log() { echo "[install] $*"; }

# Must run as root
if [ "$(id -u)" -ne 0 ]; then
    log "ERROR: This script must be run as root (use sudo)."
    exit 1
fi

TARGET_USER="${SUDO_USER:-user}"
log "Installing TubeHaus kiosk services for user: $TARGET_USER"

# 1. Ensure required packages are installed
log "Ensuring required packages..."
apt-get update -qq
apt-get install -y -qq --no-install-recommends \
    cec-utils python3 ffmpeg yt-dlp sudo xserver-xorg xinit openbox chromium \
    2>/dev/null || log "WARNING: Some packages may already be installed or unavailable"

if ! command -v cec-client >/dev/null 2>&1; then
    log "ERROR: cec-client not found. Install cec-utils manually (apt-get install cec-utils)."
    exit 1
fi

# 2. Copy runtime files
log "Copying runtime files to $USER_HOME..."
cp "$CEC_VOLUME" "$USER_HOME/cec_volume.py"
chown "$TARGET_USER:$TARGET_USER" "$USER_HOME/cec_volume.py"
chmod 644 "$USER_HOME/cec_volume.py"

cp "$CONTROL_SERVER" "$USER_HOME/control-server.py"
chown "$TARGET_USER:$TARGET_USER" "$USER_HOME/control-server.py"
chmod 644 "$USER_HOME/control-server.py"

cp "$CONTROL_DASHBOARD" "$USER_HOME/control-dashboard.html"
chown "$TARGET_USER:$TARGET_USER" "$USER_HOME/control-dashboard.html"
chmod 644 "$USER_HOME/control-dashboard.html"

cp "$WATCHDOG" "$USER_HOME/kiosk_watchdog.sh"
chown "$TARGET_USER:$TARGET_USER" "$USER_HOME/kiosk_watchdog.sh"
chmod 755 "$USER_HOME/kiosk_watchdog.sh"

# 3. Copy Pi detect + xinitrc + asoundrc + bash_profile
# pi-detect.sh is sourced by xinitrc from its repo location; no copy needed.
cp "$XINITRC" "$USER_HOME/.xinitrc" 2>/dev/null || true
chown "$TARGET_USER:$TARGET_USER" "$USER_HOME/.xinitrc" 2>/dev/null || true
chmod +x "$USER_HOME/.xinitrc" 2>/dev/null || true

cp "$ASOUNDRC" "$USER_HOME/.asoundrc" 2>/dev/null || true
chown "$TARGET_USER:$TARGET_USER" "$USER_HOME/.asoundrc" 2>/dev/null || true

cp "$BASH_PROFILE" "$USER_HOME/.bash_profile" 2>/dev/null || true
chown "$TARGET_USER:$TARGET_USER" "$USER_HOME/.bash_profile" 2>/dev/null || true

# Copy helper scripts
cp "$SETUP_HDMI_AUDIO" "$USER_HOME/setup-hdmi-audio.sh" 2>/dev/null || true
chown "$TARGET_USER:$TARGET_USER" "$USER_HOME/setup-hdmi-audio.sh" 2>/dev/null || true
chmod +x "$USER_HOME/setup-hdmi-audio.sh" 2>/dev/null || true

cp "$CEC_AUTO_CONNECT" "$USER_HOME/cec-auto-connect.sh" 2>/dev/null || true
chown "$TARGET_USER:$TARGET_USER" "$USER_HOME/cec-auto-connect.sh" 2>/dev/null || true
chmod +x "$USER_HOME/cec-auto-connect.sh" 2>/dev/null || true

cp "$CEC_DISCOVER_KEYMAP" "$USER_HOME/cec-discover-keymap.sh" 2>/dev/null || true
chown "$TARGET_USER:$TARGET_USER" "$USER_HOME/cec-discover-keymap.sh" 2>/dev/null || true
chmod +x "$USER_HOME/cec-discover-keymap.sh" 2>/dev/null || true

# Run HDMI audio setup once during install to create ~/.asoundrc for the detected card
log "Running HDMI audio setup..."
sudo -u "$TARGET_USER" bash "$USER_HOME/setup-hdmi-audio.sh" 2>/dev/null || true

# Copy Chromium extension files (required by xinitrc --load-extension)
log "Copying Chromium extension..."
mkdir -p "$USER_HOME/tubehaus_ext"
cp "$EXT_DIR/autoplay.js" "$EXT_DIR/manifest.json" "$USER_HOME/tubehaus_ext/" 2>/dev/null || true
chown -R "$TARGET_USER:$TARGET_USER" "$USER_HOME/tubehaus_ext" 2>/dev/null || true

# 4. Install systemd service units
log "Installing systemd service units..."
cp "$REPO_DIR/deploy/tubehaus-cec-volume.service" /etc/systemd/system/
cp "$REPO_DIR/deploy/control-dashboard.service" /etc/systemd/system/tubehaus-control-dashboard.service
cp "$REPO_DIR/deploy/kiosk-watchdog.service" /etc/systemd/system/tubehaus-kiosk-watchdog.service

# Fix service ExecStart paths to point to /home/user copies
sed -i "s|ExecStart=/usr/bin/python3 /home/user/cec_volume.py|ExecStart=/usr/bin/python3 $USER_HOME/cec_volume.py|" /etc/systemd/system/tubehaus-cec-volume.service
sed -i "s|ExecStart=/usr/bin/python3 /home/user/tubehaus-cec-tweaks/deploy/config/control-server.py|ExecStart=/usr/bin/python3 $USER_HOME/control-server.py|" /etc/systemd/system/tubehaus-control-dashboard.service
sed -i "s|ExecStart=/bin/bash /home/user/tubehaus-cec-tweaks/deploy/config/kiosk_watchdog.sh|ExecStart=/bin/bash $USER_HOME/kiosk_watchdog.sh|" /etc/systemd/system/tubehaus-kiosk-watchdog.service

# Remove old non-prefixed service files if they exist from a previous install
rm -f /etc/systemd/system/control-dashboard.service /etc/systemd/system/kiosk-watchdog.service

# 5. Ensure user is in video/render groups for CEC + GPU access
usermod -aG video "$TARGET_USER" 2>/dev/null || true
usermod -aG render "$TARGET_USER" 2>/dev/null || true
usermod -aG audio "$TARGET_USER" 2>/dev/null || true

# Allow the TubeHaus user to power off the Pi (used by /action/shutdown_pi)
echo "$TARGET_USER ALL=(ALL) NOPASSWD: /sbin/poweroff" > /etc/sudoers.d/tubehaus-shutdown
chmod 440 /etc/sudoers.d/tubehaus-shutdown

# 6. Reload systemd, enable and start services
log "Reloading systemd and enabling services..."
systemctl daemon-reload

systemctl enable tubehaus-cec-volume.service 2>/dev/null || true
systemctl enable tubehaus-control-dashboard.service 2>/dev/null || true
systemctl enable tubehaus-kiosk-watchdog.service 2>/dev/null || true

log "Starting services..."
systemctl start tubehaus-cec-volume.service 2>/dev/null || true
systemctl start tubehaus-control-dashboard.service 2>/dev/null || true
systemctl start tubehaus-kiosk-watchdog.service 2>/dev/null || true

# 6b. Configure autologin on tty1 so X11 kiosk starts on boot
log "Configuring autologin on tty1..."
mkdir -p /etc/systemd/system/getty@tty1.service.d
cat > /etc/systemd/system/getty@tty1.service.d/autologin.conf << EOF
[Service]
ExecStart=
ExecStart=-/sbin/agetty --autologin $TARGET_USER --noclear %I $TERM
Type=idle
EOF
systemctl daemon-reload
systemctl enable getty@tty1.service 2>/dev/null || true

# 7. Verify
sleep 3
log "Verifying endpoints..."
echo ""
echo "=== CEC Bridge (:8765) ==="
curl -s -f http://localhost:8765/health 2>/dev/null && echo "  -> OK" || echo "  -> FAIL (not responding)"
echo ""
echo "=== Control Dashboard (:8766) ==="
curl -s -f http://localhost:8766/health 2>/dev/null && echo "  -> OK" || echo "  -> FAIL (not responding)"
echo ""

log "Install complete."
log ""
log "Next steps:"
log "  1. Copy .xinitrc / .asoundrc / .bash_profile to $USER_HOME if not already done"
log "  2. Run 'sudo bash deploy/config/cec-auto-connect.sh' to configure CEC adapter"
log "  3. Reboot or start X11 to launch the kiosk session"
log "  4. Open http://<pi-ip>:8766 for the control dashboard"
log ""
log "Service status: systemctl status tubehaus-cec-volume tubehaus-control-dashboard"
