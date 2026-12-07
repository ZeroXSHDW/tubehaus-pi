#!/bin/bash
# Setup HDMI audio for Raspberry Pi 4 kiosk
# Configures ALSA to use vc4hdmi (card 1) as default

set -euo pipefail

USERNAME="${USER:-user}"
HOME_DIR="/home/$USERNAME"

log() { echo "[setup-hdmi-audio] $*"; }

# Create .asoundrc to set HDMI (card 1) as default PCM
cat > "$HOME_DIR/.asoundrc" <<'EOF'
# TubeHaus kiosk: HDMI audio (vc4hdmi, card 1) as default
pcm.!default {
    type hw
    card 1
    device 0
}
ctl.!default {
    type hw
    card 1
}
EOF

chown "$USERNAME:$USERNAME" "$HOME_DIR/.asoundrc"

# Verify HDMI card exists
if [ -f /proc/asound/card1/id ] && grep -q "vc4hdmi" /proc/asound/card1/id 2>/dev/null; then
    log "HDMI audio card detected: $(cat /proc/asound/card1/id)"
else
    log "WARNING: vc4hdmi card not found at card 1"
    log "Available cards:"
    cat /proc/asound/cards 2>/dev/null || true
fi

# Unmute and set volume (vc4hdmi has no hardware mixer, this is a no-op but harmless)
amixer -c 1 sset 'PCM' 100% unmute 2>/dev/null || true

log "HDMI audio configured (default PCM -> hw:1,0)"