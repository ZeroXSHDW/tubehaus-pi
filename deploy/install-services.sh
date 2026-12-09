#!/bin/bash
# TubeHaus Kiosk - One-Command Deploy Script
# Installs all systemd services, copies config files, and enables everything.
#
# Usage (as root or with sudo):
#   sudo bash deploy/install-services.sh
#
# What it does:
#   1. Installs required packages (cec-utils, python3, ffmpeg, yt-dlp, xorg, chromium, etc.)
#   2. Copies runtime files to /home/user/
#   3. Installs and configures systemd service units
#   4. Enables and starts all services
#   5. Verifies endpoints respond
#   6. Configures autologin on tty1
set -euo pipefail

USER_HOME="${USER_HOME:-/home/user}"
REPO_DIR="${REPO_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
CEC_VOLUME="$REPO_DIR/cec_volume.py"
CONTROL_SERVER="$REPO_DIR/deploy/config/control-server.py"
CONTROL_DASHBOARD="$REPO_DIR/deploy/config/control-dashboard.html"
WATCHDOG="$REPO_DIR/kiosk_watchdog.sh"
PI_DETECT="$REPO_DIR/deploy/config/pi-detect.sh"
XINITRC="$REPO_DIR/deploy/config/xinitrc"
ASOUNDRC="$REPO_DIR/deploy/config/asoundrc"
BASH_PROFILE="$REPO_DIR/deploy/config/bash_profile"
SETUP_HDMI_AUDIO="$REPO_DIR/setup-hdmi-audio.sh"
CEC_AUTO_CONNECT="$REPO_DIR/deploy/config/cec-auto-connect.sh"
CEC_DISCOVER_KEYMAP="$REPO_DIR/deploy/config/cec-discover-keymap.sh"
EXT_DIR="$REPO_DIR/tubehaus_ext"

log() { echo "[install] $*"; }
warn() { echo "[install] WARNING: $*" >&2; }
err() { echo "[install] ERROR: $*" >&2; }

# Must run as root
if [ "$(id -u)" -ne 0 ]; then
    err "This script must be run as root (use sudo)."
    exit 1
fi

TARGET_USER="${SUDO_USER:-user}"
log "Installing TubeHaus kiosk services for user: $TARGET_USER"
log "Repo directory: $REPO_DIR"
log "User home: $USER_HOME"

# 1. Ensure required packages are installed
log "Updating package list..."
apt-get update -qq

log "Installing required packages..."
REQUIRED_PACKAGES=(
    cec-utils
    python3
    python3-venv
    ffmpeg
    yt-dlp
    sudo
    xserver-xorg
    xinit
    openbox
    chromium
    x11-xserver-utils
    dbus-user-session
    pipewire
    pipewire-pulse
    wireplumber
)
for pkg in "${REQUIRED_PACKAGES[@]}"; do
    if dpkg -l "$pkg" 2>/dev/null | grep -q "^ii"; then
        log "  $pkg already installed"
    else
        log "  Installing $pkg..."
        apt-get install -y -qq --no-install-recommends "$pkg" || warn "Failed to install $pkg (may not be available)"
    fi
done

if ! command -v cec-client >/dev/null 2>&1; then
    err "cec-client not found. Please install cec-utils manually."
    exit 1
fi

# 2. Copy runtime files
log "Copying runtime files to $USER_HOME..."

copy_file() {
    local src="$1" dst="$2" mode="${3:-644}"
    if [ -f "$src" ]; then
        cp "$src" "$dst"
        chown "$TARGET_USER:$TARGET_USER" "$dst"
        chmod "$mode" "$dst"
        log "  Copied $(basename "$src")"
    else
        warn "Source file not found: $src"
    fi
}

copy_file "$CEC_VOLUME" "$USER_HOME/cec_volume.py" 644
copy_file "$CONTROL_SERVER" "$USER_HOME/control-server.py" 644
copy_file "$CONTROL_DASHBOARD" "$USER_HOME/control-dashboard.html" 644
copy_file "$WATCHDOG" "$USER_HOME/kiosk_watchdog.sh" 755
copy_file "$SETUP_HDMI_AUDIO" "$USER_HOME/setup-hdmi-audio.sh" 755
copy_file "$CEC_AUTO_CONNECT" "$USER_HOME/cec-auto-connect.sh" 755
copy_file "$CEC_DISCOVER_KEYMAP" "$USER_HOME/cec-discover-keymap.sh" 755

# Copy Pi detect + xinitrc + asoundrc + bash_profile
copy_file "$XINITRC" "$USER_HOME/.xinitrc" 755
copy_file "$ASOUNDRC" "$USER_HOME/.asoundrc" 644
copy_file "$BASH_PROFILE" "$USER_HOME/.bash_profile" 644

# Copy pi-detect.sh (referenced by xinitrc)
copy_file "$PI_DETECT" "$USER_HOME/tubehaus/deploy/config/pi-detect.sh" 755

# Copy Chromium extension files (required by xinitrc --load-extension)
log "Copying Chromium extension..."
mkdir -p "$USER_HOME/tubehaus_ext"
copy_file "$EXT_DIR/autoplay.js" "$USER_HOME/tubehaus_ext/autoplay.js" 644
copy_file "$EXT_DIR/manifest.json" "$USER_HOME/tubehaus_ext/manifest.json" 644

# 3. Run HDMI audio setup once during install
log "Running HDMI audio setup..."
sudo -u "$TARGET_USER" bash "$USER_HOME/setup-hdmi-audio.sh" 2>/dev/null || warn "HDMI audio setup had issues (will retry on boot)"

# 4. Install systemd service units
log "Installing systemd service units..."
SERVICE_FILES=(
    "$REPO_DIR/deploy/tubehaus-cec-volume.service"
    "$REPO_DIR/deploy/control-dashboard.service"
    "$REPO_DIR/deploy/kiosk-watchdog.service"
)
for svc in "${SERVICE_FILES[@]}"; do
    if [ -f "$svc" ]; then
        cp "$svc" /etc/systemd/system/
        log "  Installed $(basename "$svc")"
    else
        warn "Service file not found: $svc"
    fi
done

# Fix service ExecStart paths to point to /home/user copies
sed -i "s|ExecStart=/usr/bin/python3 /home/user/cec_volume.py|ExecStart=/usr/bin/python3 $USER_HOME/cec_volume.py|" /etc/systemd/system/tubehaus-cec-volume.service
sed -i "s|ExecStart=/usr/bin/python3 /home/user/tubehaus-cec-tweaks/deploy/config/control-server.py|ExecStart=/usr/bin/python3 $USER_HOME/control-server.py|" /etc/systemd/system/tubehaus-control-dashboard.service
sed -i "s|ExecStart=/bin/bash /home/user/tubehaus-cec-tweaks/deploy/config/kiosk_watchdog.sh|ExecStart=/bin/bash $USER_HOME/kiosk_watchdog.sh|" /etc/systemd/system/tubehaus-kiosk-watchdog.service

# Remove old non-prefixed service files if they exist from a previous install
rm -f /etc/systemd/system/control-dashboard.service /etc/systemd/system/kiosk-watchdog.service

# 5. Ensure user is in required groups
log "Adding user to video/render/audio groups..."
for grp in video render audio; do
    usermod -aG "$grp" "$TARGET_USER" 2>/dev/null || warn "Failed to add to $grp group"
done

# Allow the TubeHaus user to power off the Pi (used by /action/shutdown_pi)
log "Configuring sudo for poweroff..."
echo "$TARGET_USER ALL=(ALL) NOPASSWD: /sbin/poweroff" > /etc/sudoers.d/tubehaus-shutdown
chmod 440 /etc/sudoers.d/tubehaus-shutdown

# 6. Reload systemd, enable and start services
log "Reloading systemd..."
systemctl daemon-reload

log "Enabling services..."
for svc in tubehaus-cec-volume.service tubehaus-control-dashboard.service tubehaus-kiosk-watchdog.service; do
    if systemctl enable "$svc" 2>/dev/null; then
        log "  Enabled $svc"
    else
        warn "Failed to enable $svc"
    fi
done

log "Starting services..."
for svc in tubehaus-cec-volume.service tubehaus-control-dashboard.service tubehaus-kiosk-watchdog.service; do
    if systemctl start "$svc" 2>/dev/null; then
        log "  Started $svc"
    else
        warn "Failed to start $svc (will be started on boot)"
    fi
done

# 7. Configure autologin on tty1
log "Configuring autologin on tty1..."
mkdir -p /etc/systemd/system/getty@tty1.service.d
cat > /etc/systemd/system/getty@tty1.service.d/autologin.conf << EOF
[Service]
ExecStart=
ExecStart=-/sbin/agetty --autologin $TARGET_USER --noclear %I \$TERM
Type=idle
EOF
systemctl daemon-reload
systemctl enable getty@tty1.service 2>/dev/null || warn "Failed to enable getty@tty1"

# 8. Verify endpoints
log "Waiting for services to stabilize..."
sleep 5

log "Verifying endpoints..."
verify_endpoint() {
    local name="$1" url="$2" timeout="${3:-3}"
    if curl -s -f --max-time "$timeout" "$url" >/dev/null 2>&1; then
        log "  ✓ $name ($url) - OK"
        return 0
    else
        warn "  ✗ $name ($url) - FAIL"
        return 1
    fi
}

ALL_OK=1
verify_endpoint "CEC Bridge" "http://localhost:8765/health" || ALL_OK=0
verify_endpoint "Control Dashboard" "http://localhost:8766/health" || ALL_OK=0

# 9. Summary
echo ""
if [ "$ALL_OK" -eq 1 ]; then
    log "=== INSTALLATION COMPLETE ==="
else
    warn "=== INSTALLATION COMPLETE WITH WARNINGS ==="
fi
log ""
log "Services installed:"
log "  - tubehaus-cec-volume.service   (CEC volume bridge on :8765)"
log "  - tubehaus-control-dashboard.service (Control dashboard on :8766)"
log "  - tubehaus-kiosk-watchdog.service  (Kiosk watchdog)"
log ""
log "Next steps:"
log "  1. Run 'sudo bash $USER_HOME/cec-auto-connect.sh' to configure CEC adapter"
log "  2. Reboot or start X11 to launch the kiosk session: sudo reboot"
log "  3. Open http://<pi-ip>:8766 for the control dashboard"
log ""
log "Service status: systemctl status tubehaus-cec-volume tubehaus-control-dashboard tubehaus-kiosk-watchdog"
log "View logs: journalctl -u tubehaus-cec-volume -f"

# Show service status
systemctl status tubehaus-cec-volume.service tubehaus-control-dashboard.service tubehaus-kiosk-watchdog.service --no-pager 2>/dev/null | head -40