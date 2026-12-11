#!/bin/bash
# CEC Key Map Discovery Tool for TubeHaus.
#
# Runs cec-client and captures every TRAFFIC line so you can see which CEC
# operands your TV remote sends. Use this to build a CEC_KEY_MAP for
# cec_volume.py with universal remotes whose codes differ from the defaults.
#
# Usage:
#   sudo bash deploy/config/cec-discover-keymap.sh [seconds]
#   # Press each remote button while it runs; it prints operand + suggested mapping
#
# Example output:
#   TRAFFIC: [..] >> 05:44:41   -> operand 0x41 = volume_up (already mapped)
#   TRAFFIC: [..] >> 05:44:5a   -> operand 0x5a = UNMAPPED (suggest: "0x5a":"volume_up")
set -euo pipefail

DURATION="${1:-30}"
CEC_ADAPTER="${CEC_ADAPTER:-/dev/cec}"
CEC_NAME="${CEC_NAME:-TubeHaus}"

log() { echo "[cec-discover] $*"; }

# Ensure cec-utils is installed
if ! command -v cec-client >/dev/null 2>&1; then
    log "cec-client not found. Installing cec-utils..."
    if command -v apt-get >/dev/null 2>&1; then
        apt-get update -qq && apt-get install -y -qq cec-utils
    else
        log "ERROR: Please install cec-utils manually (apt-get install cec-utils)"
        exit 1
    fi
fi

# Check adapter exists
if [ ! -e "$CEC_ADAPTER" ]; then
    log "Scanning for CEC adapters..."
    FOUND=""
    for cand in /dev/cec /dev/cec0 /dev/ttyACM0 /dev/ttyUSB0; do
        if [ -e "$cand" ]; then
            FOUND="$cand"
            log "Found CEC adapter at $cand"
            break
        fi
    done
    if [ -z "$FOUND" ]; then
        log "ERROR: No CEC adapter found at $CEC_ADAPTER or common paths."
        log "  Plug in a CEC-capable HDMI adapter (Pulse-Eight, etc.) and re-run."
        exit 1
    fi
    CEC_ADAPTER="$FOUND"
fi

log "Listening for CEC traffic on $CEC_ADAPTER for $DURATION seconds..."
log "Press every button on your TV remote (volume, channel, play, pause, etc.)"
log "Ctrl+C to stop early."
echo ""

# Known default mappings (from cec_volume.py DEFAULT_KEY_MAP)
declare -A KNOWN_MAP
KNOWN_MAP["0x41"]="volume_up"
KNOWN_MAP["0x42"]="volume_down"
KNOWN_MAP["0x43"]="mute_toggle"
KNOWN_MAP["0x46"]="track_next"
KNOWN_MAP["0x47"]="track_prev"
KNOWN_MAP["0x44"]="play_pause"
KNOWN_MAP["0x36"]="power_off"
KNOWN_MAP["0x00"]="select"
KNOWN_MAP["0x01"]="up"
KNOWN_MAP["0x02"]="down"
KNOWN_MAP["0x03"]="left"
KNOWN_MAP["0x04"]="right"
KNOWN_MAP["0x05"]="back"
KNOWN_MAP["0x06"]="home"
KNOWN_MAP["0x07"]="info"

declare -A SEEN
UNMAPPED=""

# Run cec-client, capture output, kill after DURATION. Process substitution
# (not a pipeline) so SEEN/UNMAPPED updates survive in the current shell.
while IFS= read -r line; do
    if echo "$line" | grep -q "TRAFFIC"; then
        payload=$(echo "$line" | sed 's/.*>> *//')
        parts=($(echo "$payload" | tr ':' ' '))
        if [ ${#parts[@]} -ge 3 ]; then
            addr="${parts[0]}"
            opcode="${parts[1]}"
            operand="${parts[2]}"
            case "$addr$opcode$operand" in *[!0-9a-fA-F]*) continue ;; esac
            dest=$(( 16#${addr: -1} ))
            # Only show messages to audio system (5) or broadcast (15/0xf)
            if [ "$dest" -eq 5 ] || [ "$dest" -eq 15 ]; then
                op_hex="0x$opcode"
                op_dec=$(( 16#$opcode ))
                op_hex_operand="0x$operand"
                op_dec_operand=$(( 16#$operand ))
                # Only care about User Control Pressed (0x44)
                if [ "$op_dec" -eq 68 ]; then
                    if [ -z "${SEEN[$op_hex_operand]:-}" ]; then
                        SEEN[$op_hex_operand]=1
                        if [ -n "${KNOWN_MAP[$op_hex_operand]:-}" ]; then
                            echo "  $op_hex_operand ($op_dec_operand) = ${KNOWN_MAP[$op_hex_operand]} (already mapped)"
                        else
                            echo "  $op_hex_operand ($op_dec_operand) = UNMAPPED (suggest CEC_KEY_MAP entry: \"$op_hex_operand\":\"<action>\")"
                            UNMAPPED="$UNMAPPED $op_hex_operand"
                        fi
                    fi
                fi
            fi
        fi
    fi
done < <(timeout "$DURATION" cec-client -s -t a -o "$CEC_NAME" </dev/null 2>/dev/null)

echo ""
log "Discovery complete."
if [ -z "$UNMAPPED" ]; then
    log "All observed operands are already mapped in cec_volume.py defaults."
else
    log "Unmapped operands found: $UNMAPPED"
    log "Add them to /etc/systemd/system/tubehaus-cec-volume.service.d/override.conf:"
    log '  Environment="CEC_KEY_MAP={"0x5a":"volume_up","0x5b":"volume_down"}"'
fi
log "Restart the bridge after editing: sudo systemctl restart tubehaus-cec-volume"
