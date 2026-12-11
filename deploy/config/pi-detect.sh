#!/bin/sh
# Pi model detection for multi-Pi support.
# Detects the Raspberry Pi model, HDMI output name, and ALSA card number
# so the same xinitrc / watchdog works on Pi 4, Pi 5, Zero 2 W, etc.
# Outputs shell-evaluable variables: PI_MODEL, PI_FAMILY, HDMI_OUTPUT, ALSA_CARD, PI_MEM

pi_detect_log() { echo "[pi-detect] $*"; }

# 1. Read the Pi model from the device tree
PI_MODEL=$(cat /proc/device-tree/model 2>/dev/null | tr -d '\0' || echo "Unknown")
export PI_MODEL

# 2. Determine the Pi family (4, 5, 3B+, zero2w, cm4, etc.)
case "$PI_MODEL" in
    *Raspberry*Pi*5*)      PI_FAMILY="pi5" ;;
    *Raspberry*Pi*4*)      PI_FAMILY="pi4" ;;
    *Raspberry*Pi*3*Plus*Model*B*) PI_FAMILY="pi3bp" ;;
    *Raspberry*Pi*3*Plus*) PI_FAMILY="pi3bp" ;;
    *Raspberry*Pi*3*Model*B*) PI_FAMILY="pi3b" ;;
    *Raspberry*Pi*3*)      PI_FAMILY="pi3" ;;
    *Raspberry*Pi*Zero*2*W*) PI_FAMILY="zero2w" ;;
    *Raspberry*Pi*Zero*2*) PI_FAMILY="zero2w" ;;
    *Raspberry*Pi*Zero*W*) PI_FAMILY="zerow" ;;
    *Raspberry*Pi*Zero*)   PI_FAMILY="zero" ;;
    *Raspberry*Pi*3*Model*A+*) PI_FAMILY="pi3ap" ;;
    *Raspberry*Pi*Model*A+*) PI_FAMILY="piap" ;;
    *Compute*Module*5*)    PI_FAMILY="cm5" ;;
    *Compute*Module*4*)    PI_FAMILY="cm4" ;;
    *Compute*Module*3*Plus*) PI_FAMILY="cm3p" ;;
    *Compute*Module*3*)    PI_FAMILY="cm3" ;;
    *)                     PI_FAMILY="unknown" ;;
esac
export PI_FAMILY

# 3. Memory (MB) from /proc/meminfo MemTotal
PI_MEM=$(awk '/MemTotal/ {print int($2/1024)}' /proc/meminfo 2>/dev/null || echo 0)
export PI_MEM

# 4. Detect the active HDMI output (HDMI-1 on Pi 4, HDMI-A-1 on Pi 5, etc.)
HDMI_OUTPUT=""
if command -v xrandr >/dev/null 2>&1; then
    # Prefer a connected output; fall back to the first connected HDMI/DP port
    HDMI_OUTPUT=$(xrandr --query 2>/dev/null | grep " connected" | head -1 | awk '{print $1}' || true)
    if [ -z "$HDMI_OUTPUT" ]; then
        # Fall back to common names
        for name in HDMI-1 HDMI-A-1 HDMI-A-2 DP-1 DVI-1; do
            if xrandr --query 2>/dev/null | grep -q "$name connected"; then
                HDMI_OUTPUT="$name"
                break
            fi
        done
    fi
fi
[ -z "$HDMI_OUTPUT" ] && HDMI_OUTPUT="HDMI-1"
export HDMI_OUTPUT

# 5. Detect the default ALSA PCM card
# On Pi 4 with FKMS: vc4hdmi (card 1) or bcm2835 HDMI (card 0)
# On Pi 5 with KMS: vc4hdmi (card 1)
# On older Pi: bcm2835 HDMI (card 0)
ALSA_CARD=""
# First try to find a RUNNING card
for card in /proc/asound/card*/pcm0p/sub0/status; do
    [ -f "$card" ] || continue
    grep -q "^state: RUNNING" "$card" 2>/dev/null && ALSA_CARD="${card#/proc/asound/card}" && ALSA_CARD="${ALSA_CARD%%/*}" && break
done
# If no RUNNING card, check for any card with state (not closed)
if [ -z "$ALSA_CARD" ]; then
    for card in /proc/asound/card*/pcm0p/sub0/status; do
        [ -f "$card" ] || continue
        state=$(grep "^state:" "$card" 2>/dev/null | head -1 || true)
        if [ -n "$state" ] && [ "$state" != "state: CLOSED" ]; then
            ALSA_CARD="${card#/proc/asound/card}"
            ALSA_CARD="${ALSA_CARD%%/*}"
            break
        fi
    done
fi
# Fallback: Pi 4/5 with FKMS/KMS often uses card 1 (vc4hdmi), older uses card 0
if [ -z "$ALSA_CARD" ]; then
    case "$PI_FAMILY" in
        pi4|pi5|cm4|cm5) ALSA_CARD="1" ;;
        *) ALSA_CARD="0" ;;
    esac
fi
export ALSA_CARD

# 6. CPU info for additional optimization hints
PI_CPU=$(grep -m1 "^model name" /proc/cpuinfo 2>/dev/null | cut -d: -f2 | sed 's/^ *//' || echo "Unknown")
export PI_CPU

# 7. GPU memory split (if available)
PI_GPU_MEM=0
if [ -f /proc/device-tree/memory ] && command -v vcgencmd >/dev/null 2>&1; then
    PI_GPU_MEM=$(vcgencmd get_mem gpu 2>/dev/null | cut -d= -f2 | sed 's/M//' || echo 0)
fi
export PI_GPU_MEM

pi_detect_log "Pi model: $PI_MODEL (family=$PI_FAMILY, mem=${PI_MEM}MB, gpu_mem=${PI_GPU_MEM}MB)"
pi_detect_log "HDMI output: $HDMI_OUTPUT, ALSA card: $ALSA_CARD"