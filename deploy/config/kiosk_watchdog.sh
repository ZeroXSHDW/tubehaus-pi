#!/bin/bash
# TubeHaus Kiosk Watchdog - Ensures Chromium kiosk, X11, audio, and CEC stay running
#
# Configuration via environment variables (with defaults):
#   TUBEHAUS_CHANNEL         - YouTube channel ID to monitor (default: from preferences.env)
#   CHECK_INTERVAL           - Main loop interval in seconds (default: 5)
#   AUDIO_FROZEN_THRESHOLD   - Seconds of silent audio before restart (default: 60)
#   VIDEO_FROZEN_THRESHOLD   - Seconds of same video without progress (default: 60)
#   CHROMIUM_MEM_WARN_MB     - Chromium RSS warning threshold (default: 800)
#   CHROMIUM_MEM_CRITICAL_MB - Chromium RSS critical threshold (default: 1000)
#   CHROMIUM_FROZEN_THRESHOLD- Seconds of Chromium in D state before restart (default: 60)
#   THERMAL_WARN             - CPU temp warning threshold (millidegrees, default: 70000)
#   THERMAL_THROTTLE         - CPU temp throttle threshold (millidegrees, default: 75000)
#   THERMAL_CRITICAL         - CPU temp critical threshold (millidegrees, default: 80000)
#   DISK_WARN_GB             - Disk space warning threshold GB (default: 1)
#   CEC_CHECK_INTERVAL       - CEC bridge check interval seconds (default: 30)
#   NETWORK_CHECK_INTERVAL   - Network check interval seconds (default: 30)
#   NETWORK_MAX_FAILURES     - Network failures before restart (default: 3)
#   CEC_MAX_FAILURES         - CEC failures before restart (default: 3)
#   BUFFERING_THRESHOLD      - Seconds of buffering before restart (default: 30)
#   PAUSED_THRESHOLD         - Seconds paused when should play (default: 30)
#   AUDIO_MISMATCH_THRESHOLD - Seconds audio/video mismatch (default: 30)
#   VIDEO_END_THRESHOLD      - Seconds at video end without advancing (default: 30)
#   LOG_FILE                 - Log file path (default: /home/user/kiosk_watchdog.log)
#   LOG_MAX_MB               - Log rotation size in MB (default: 5)
#   PI_DETECT_SCRIPT         - Path to pi-detect.sh (default: /home/user/tubehaus/deploy/config/pi-detect.sh)
#   PREFS_ENV                - Path to preferences.env (default: /home/user/tubehaus-cec-tweaks/user-config/preferences.env)
#   CEC_BRIDGE_URL           - CEC bridge health endpoint (default: http://localhost:8765)
#   TUBEHAUS_URL             - TubeHaus health endpoint (default: http://localhost)

set -euo pipefail

# ============================================================
# Configuration
# ============================================================
CHANNEL_ID="${TUBEHAUS_CHANNEL:-}"
CHECK_INTERVAL="${CHECK_INTERVAL:-5}"
AUDIO_FROZEN_THRESHOLD="${AUDIO_FROZEN_THRESHOLD:-60}"
VIDEO_FROZEN_THRESHOLD="${VIDEO_FROZEN_THRESHOLD:-60}"
CHROMIUM_MEM_WARN_MB="${CHROMIUM_MEM_WARN_MB:-800}"
CHROMIUM_MEM_CRITICAL_MB="${CHROMIUM_MEM_CRITICAL_MB:-1000}"
CHROMIUM_FROZEN_THRESHOLD="${CHROMIUM_FROZEN_THRESHOLD:-60}"
THERMAL_WARN="${THERMAL_WARN:-70000}"
THERMAL_THROTTLE="${THERMAL_THROTTLE:-75000}"
THERMAL_CRITICAL="${THERMAL_CRITICAL:-80000}"
DISK_WARN_GB="${DISK_WARN_GB:-1}"
CEC_CHECK_INTERVAL="${CEC_CHECK_INTERVAL:-30}"
NETWORK_CHECK_INTERVAL="${NETWORK_CHECK_INTERVAL:-30}"
NETWORK_MAX_FAILURES="${NETWORK_MAX_FAILURES:-3}"
CEC_MAX_FAILURES="${CEC_MAX_FAILURES:-3}"
BUFFERING_THRESHOLD="${BUFFERING_THRESHOLD:-30}"
PAUSED_THRESHOLD="${PAUSED_THRESHOLD:-30}"
AUDIO_MISMATCH_THRESHOLD="${AUDIO_MISMATCH_THRESHOLD:-30}"
VIDEO_END_THRESHOLD="${VIDEO_END_THRESHOLD:-30}"
LOG_FILE="${LOG_FILE:-/home/user/kiosk_watchdog.log}"
LOG_MAX_MB="${LOG_MAX_MB:-5}"
PI_DETECT_SCRIPT="${PI_DETECT_SCRIPT:-/home/user/tubehaus/deploy/config/pi-detect.sh}"
PREFS_ENV="${PREFS_ENV:-/home/user/tubehaus-cec-tweaks/user-config/preferences.env}"
CEC_BRIDGE_URL="${CEC_BRIDGE_URL:-http://localhost:8765}"
TUBEHAUS_URL="${TUBEHAUS_URL:-http://localhost}"

# ============================================================
# State
# ============================================================
CACHED_ALSA_CARD=""
audio_silent_since=0
video_frozen_since=0
video_at_end_since=0
last_np_id=""
last_np_time=0
chromium_frozen_since=0
last_check=0
last_cec_check=0
last_thermal_check=0
last_disk_check=0
last_network_check=0
last_memory_check=0
cec_failures=0
last_cec_ok_logged=""
network_failures=0
cec_bridge_restarted_at=$(date +%s)
CEC_VOLUME_GRACE_SECONDS=15
buffering_since=0
paused_since=0
audio_mismatch_since=0

# ============================================================
# Logging
# ============================================================
rotate_log() {
    local target size_mb stamp
    stamp=$(date +%Y%m%d-%H%M%S)
    for target in "$LOG_FILE" "$LOG_FILE.jsonl"; do
        if [ -f "$target" ]; then
            size_mb=$(stat -c%s "$target" 2>/dev/null | awk '{print int($1/1024/1024)}' || true)
            if [ "${size_mb:-0}" -gt "$LOG_MAX_MB" ]; then
                mv "$target" "$target.$stamp"
                touch "$target"
            fi
        fi
    done
}

log() {
    rotate_log
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $1" | tee -a "$LOG_FILE"
}

log_json() {
    local event="$1"; shift
    rotate_log
    local json=$(printf '{"time":"%s","event":"%s",%s}' "$(date -Iseconds)" "$event" "$*")
    echo "$json" >> "$LOG_FILE.jsonl"
}

# Tell systemd we are alive (deploy/kiosk-watchdog.service sets
# WatchdogSec=120; without this ping systemd kills us as hung).
notify_watchdog() {
    if [ -n "${NOTIFY_SOCKET:-}" ] && command -v systemd-notify >/dev/null 2>&1; then
        systemd-notify WATCHDOG=1 2>/dev/null || true
    fi
}

# ============================================================
# Helpers
# ============================================================
get_channel_id() {
    if [ -n "$CHANNEL_ID" ]; then
        echo "$CHANNEL_ID"
        return
    fi
    if [ -f "$PREFS_ENV" ]; then
        grep '^CHANNEL_IDS=' "$PREFS_ENV" 2>/dev/null | cut -d= -f2 | tr -d "'\"" | cut -d, -f1 || true
    else
        echo "UCtqJjb-miZrlCYrQq4iXfgQ"
    fi
}

# ============================================================
# Pi Detection & Audio Setup
# ============================================================
PI_FAMILY="unknown"
HDMI_OUTPUT="HDMI-1"
ALSA_CARD="0"

load_pi_detect() {
    if [ -f "$PI_DETECT_SCRIPT" ]; then
        # shellcheck source=/dev/null
        . "$PI_DETECT_SCRIPT"
        log "Pi detected: ${PI_MODEL:-unknown} (family=${PI_FAMILY:-unknown}, mem=${PI_MEM:-0}MB)"
    fi
}

find_default_pcm_card() {
    local card state best=""
    if [ -n "$CACHED_ALSA_CARD" ]; then
        local cached_status="/proc/asound/card${CACHED_ALSA_CARD}/pcm0p/sub0/status"
        if [ -f "$cached_status" ]; then
            state=$(grep -o "^state: [A-Z]*" "$cached_status" 2>/dev/null || true)
            if [ "$state" = "state: RUNNING" ] || [ -n "$state" ]; then
                echo "$cached_status"
                return 0
            fi
        fi
    fi
    for card in /proc/asound/card*/pcm0p/sub0/status; do
        [ -f "$card" ] || continue
        state=$(grep -o "^state: [A-Z]*" "$card" 2>/dev/null || true)
        if [ "$state" = "state: RUNNING" ]; then
            CACHED_ALSA_CARD="${card#/proc/asound/card}"
            CACHED_ALSA_CARD="${CACHED_ALSA_CARD%%/*}"
            echo "$card"
            return 0
        fi
        if [ -z "$best" ]; then best="$card"; fi
    done
    for card in /proc/asound/card*/pcm*[0-9]p/sub*/status; do
        [ -f "$card" ] || continue
        case "$card" in */pcm0p/sub0/status) continue ;; esac
        state=$(grep -o "^state: [A-Z]*" "$card" 2>/dev/null || true)
        if [ "$state" = "state: RUNNING" ]; then
            local cnum="${card#/proc/asound/card}"
            CACHED_ALSA_CARD="${cnum%%/*}"
            echo "$card"
            return 0
        fi
        if [ -z "$best" ]; then best="$card"; fi
    done
    if [ -n "$best" ]; then
        local cnum="${best#/proc/asound/card}"
        CACHED_ALSA_CARD="${cnum%%/*}"
        echo "$best"
        return 0
    fi
    echo "/proc/asound/card1/pcm0p/sub0/status"
}

setup_audio() {
    log "Setting up HDMI audio..."
    local pcm card
    pcm=$(find_default_pcm_card)
    card="${pcm#/proc/asound/card}"
    card="${card%%/*}"
    # Try multiple mixer controls
    for ctrl in 'PCM' 'Speaker' 'HDMI' 'Master' 'Playback' 'Digital'; do
        amixer -c "$card" sset "$ctrl" 100% unmute 2>/dev/null && break || true
    done
    amixer -c "$card" cset numid=1 100% 2>/dev/null || true
    amixer -c "$card" cset numid=2 100% 2>/dev/null || true
    amixer -c "$card" cset numid=3 100% 2>/dev/null || true
    log "HDMI audio configured (ALSA card $card)"
    log_json "audio_setup" "\"card\":$card"
}

# ============================================================
# Health Checks
# ============================================================
check_x11() {
    pgrep -f "X.*:0" > /dev/null
}

check_chromium() {
    pgrep -f "chromium.*kiosk" > /dev/null
}

get_cpu_temp() {
    cat /sys/class/thermal/thermal_zone0/temp 2>/dev/null || echo 0
}

check_thermal() {
    local temp
    temp=$(get_cpu_temp)
    [ "$temp" -eq 0 ] && return 0
    if [ "$temp" -ge "$THERMAL_CRITICAL" ]; then
        log "THERMAL CRITICAL: ${temp}°C - restarting kiosk"
        log_json "thermal_critical" "\"temp\":$temp"
        restart_session
        return 1
    elif [ "$temp" -ge "$THERMAL_THROTTLE" ]; then
        log "THERMAL THROTTLE: ${temp}°C - reducing quality via CEC"
        log_json "thermal_throttle" "\"temp\":$temp"
        # Signal CEC bridge to reduce quality (via /action/quality endpoint if available)
        curl -s -X POST "$CEC_BRIDGE_URL/action/quality" -d '{"quality":720}' --max-time 3 >/dev/null 2>&1 || true
    elif [ "$temp" -ge "$THERMAL_WARN" ]; then
        log "THERMAL WARN: ${temp}°C"
        log_json "thermal_warn" "\"temp\":$temp"
    fi
    return 0
}

check_chromium_memory() {
    local pid rss_mb
    pid=$(pgrep -f "chromium.*kiosk" | head -1 || true)
    [ -z "$pid" ] && return 0
    rss_mb=$(awk '/VmRSS/ {print int($2/1024)}' "/proc/$pid/status" 2>/dev/null || true)
    [ -z "$rss_mb" ] && return 0
    if [ "$rss_mb" -ge "$CHROMIUM_MEM_CRITICAL_MB" ]; then
        log "CHROMIUM MEMORY CRITICAL: ${rss_mb}MB (threshold ${CHROMIUM_MEM_CRITICAL_MB}MB)"
        log_json "chromium_memory_critical" "\"rss_mb\":$rss_mb"
        restart_session
        return 1
    elif [ "$rss_mb" -ge "$CHROMIUM_MEM_WARN_MB" ]; then
        log "CHROMIUM MEMORY WARN: ${rss_mb}MB"
        log_json "chromium_memory_warn" "\"rss_mb\":$rss_mb"
    fi
    return 0
}

check_tubehaus() {
    local channel_id
    channel_id=$(get_channel_id)
    curl -s -f -o /dev/null -H "Accept: text/html" "${TUBEHAUS_URL}/channel/${channel_id}" --max-time 5
}

check_network() {
    timeout 5 bash -c '</dev/tcp/www.youtube.com/443' 2>/dev/null
}

check_cec_bridge() {
    curl -s -f "${CEC_BRIDGE_URL}/health" --max-time 3 >/dev/null 2>&1
}

get_cec_volume() {
    curl -s "${CEC_BRIDGE_URL}/volume" --max-time 3 2>/dev/null | python3 -c "
import sys, json
try:
    d = json.load(sys.stdin)
    print(d.get('vol', 0), d.get('mute', False))
except:
    print('0', 'False')
"
}

get_cec_status() {
    curl -s "${CEC_BRIDGE_URL}/status" --max-time 3 2>/dev/null
}

check_audio_playing() {
    local pcm st
    for pcm in /proc/asound/card*/pcm*/sub*/status; do
        [ -f "$pcm" ] || continue
        st=$(grep -o "^state: [A-Z]*" "$pcm" 2>/dev/null || true)
        [ "$st" = "state: RUNNING" ] && return 0
    done
    return 1
}

check_chromium_unresponsive() {
    local pid state now
    now=$(date +%s)
    pid=$(pgrep -f "chromium.*kiosk" | head -1 || true)
    [ -z "$pid" ] && { chromium_frozen_since=0; return 0; }
    state=$(awk '{print $3}' "/proc/$pid/stat" 2>/dev/null || true)
    if [ "$state" = "D" ]; then
        if [ "$chromium_frozen_since" -eq 0 ]; then
            chromium_frozen_since=$now
        elif [ $((now - chromium_frozen_since)) -ge "$CHROMIUM_FROZEN_THRESHOLD" ]; then
            log "Chromium frozen (state D) for ${CHROMIUM_FROZEN_THRESHOLD}s"
            log_json "chromium_frozen" "\"threshold\":$CHROMIUM_FROZEN_THRESHOLD"
            restart_session
            chromium_frozen_since=0
            return 1
        fi
    else
        chromium_frozen_since=0
    fi
    return 0
}

check_video_progress() {
    local status np_id np_time np_paused np_duration now
    now=$(date +%s)
    status=$(get_cec_status) || return 0
    np_id=$(echo "$status" | python3 -c "import sys,json; d=json.load(sys.stdin); print((d.get('now_playing') or {}).get('id',''))" 2>/dev/null)
    np_time=$(echo "$status" | python3 -c "import sys,json; d=json.load(sys.stdin); print(int((d.get('now_playing') or {}).get('currentTime',0)))" 2>/dev/null)
    np_paused=$(echo "$status" | python3 -c "import sys,json; d=json.load(sys.stdin); print((d.get('now_playing') or {}).get('paused',True))" 2>/dev/null)
    np_duration=$(echo "$status" | python3 -c "import sys,json; d=json.load(sys.stdin); print(int((d.get('now_playing') or {}).get('duration',0)))" 2>/dev/null)
    [ -z "$np_id" ] && return 0

    # Video at end without advancing
    if [ -n "$np_duration" ] && [ "$np_duration" -gt 0 ] && [ "$np_time" -ge $((np_duration - 1)) ] && [ "$np_paused" != "True" ]; then
        if [ "$video_at_end_since" -eq 0 ]; then
            video_at_end_since=$now
        elif [ $((now - video_at_end_since)) -ge "$VIDEO_END_THRESHOLD" ]; then
            log "VIDEO AT END: ${np_id:0:11} at ${np_time}s/${np_duration}s for ${VIDEO_END_THRESHOLD}s"
            log_json "video_at_end" "\"id\":\"$np_id\",\"time\":$np_time,\"duration\":$np_duration"
            restart_session
            video_at_end_since=0
            sleep 8
            return 1
        fi
    else
        video_at_end_since=0
    fi

    # Video frozen (same video, same time)
    if [ "$np_id" = "$last_np_id" ] && [ "$np_paused" != "True" ]; then
        if [ "$np_time" -gt "$last_np_time" ] 2>/dev/null; then
            video_frozen_since=0
            last_np_time="$np_time"
        elif [ "$video_frozen_since" -eq 0 ]; then
            video_frozen_since=$now
        elif [ $((now - video_frozen_since)) -ge "$VIDEO_FROZEN_THRESHOLD" ]; then
            log "VIDEO FROZEN: ${np_id:0:11} at ${np_time}s for ${VIDEO_FROZEN_THRESHOLD}s"
            log_json "video_frozen" "\"id\":\"$np_id\",\"time\":$np_time"
            restart_session
            video_frozen_since=0
            last_np_id=""
            last_np_time=0
            sleep 8
            return 1
        fi
    else
        video_frozen_since=0
        last_np_id="$np_id"
        last_np_time="$np_time"
    fi
    return 0
}

check_playback_health() {
    local status np_id np_time np_paused np_duration np_ready_state now
    now=$(date +%s)
    status=$(get_cec_status) || return 0
    np_id=$(echo "$status" | python3 -c "import sys,json; d=json.load(sys.stdin); print((d.get('now_playing') or {}).get('id',''))" 2>/dev/null)
    np_time=$(echo "$status" | python3 -c "import sys,json; d=json.load(sys.stdin); print(int((d.get('now_playing') or {}).get('currentTime',0)))" 2>/dev/null)
    np_paused=$(echo "$status" | python3 -c "import sys,json; d=json.load(sys.stdin); print((d.get('now_playing') or {}).get('paused',True))" 2>/dev/null)
    np_duration=$(echo "$status" | python3 -c "import sys,json; d=json.load(sys.stdin); print(int((d.get('now_playing') or {}).get('duration',0)))" 2>/dev/null)
    np_ready_state=$(echo "$status" | python3 -c "import sys,json; d=json.load(sys.stdin); print((d.get('now_playing') or {}).get('readyState',0))" 2>/dev/null)
    [ -z "$np_id" ] && return 0

    # Buffering stalled
    if [ -n "$np_ready_state" ] && [ "$np_ready_state" -lt 3 ] && [ "$np_paused" != "True" ]; then
        if [ "$buffering_since" -eq 0 ]; then buffering_since=$now; fi
        if [ $((now - buffering_since)) -ge "$BUFFERING_THRESHOLD" ]; then
            log "BUFFERING STALLED: ${np_id:0:11} readyState=$np_ready_state for ${BUFFERING_THRESHOLD}s"
            log_json "buffering_stalled" "\"id\":\"$np_id\",\"readyState\":$np_ready_state"
            restart_session
            buffering_since=0
            sleep 8
            return 1
        fi
    else
        buffering_since=0
    fi

    # Paused when should play
    if [ "$np_paused" = "True" ] && [ -n "$np_duration" ] && [ "$np_duration" -gt 0 ]; then
        if [ "$paused_since" -eq 0 ]; then paused_since=$now; fi
        if [ $((now - paused_since)) -ge "$PAUSED_THRESHOLD" ]; then
            log "PAUSED STUCK: ${np_id:0:11} paused for ${PAUSED_THRESHOLD}s"
            log_json "paused_stuck" "\"id\":\"$np_id\""
            restart_session
            paused_since=0
            sleep 8
            return 1
        fi
    else
        paused_since=0
    fi

    # Audio/Video mismatch
    if [ "$np_paused" != "True" ] && [ -n "$np_duration" ] && [ "$np_duration" -gt 0 ]; then
        if ! check_audio_playing; then
            if [ "$audio_mismatch_since" -eq 0 ]; then audio_mismatch_since=$now; fi
            if [ $((now - audio_mismatch_since)) -ge "$AUDIO_MISMATCH_THRESHOLD" ]; then
                log "AUDIO/VIDEO MISMATCH: video playing but no audio for ${AUDIO_MISMATCH_THRESHOLD}s"
                log_json "av_mismatch" "\"id\":\"$np_id\""
                restart_session
                audio_mismatch_since=0
                sleep 8
                return 1
            fi
        else
            audio_mismatch_since=0
        fi
    else
        audio_mismatch_since=0
    fi

    return 0
}

check_disk_space() {
    local avail avail_gb
    avail=$(df --output=avail /home 2>/dev/null | tail -1 | tr -d '[:space:]')
    [ -z "$avail" ] && return 0
    avail_gb=$((avail / 1024 / 1024))
    if [ "$avail_gb" -lt "$DISK_WARN_GB" ]; then
        log "WARNING: Only ${avail_gb}GB free on /home (< ${DISK_WARN_GB}GB)"
        log_json "disk_warn" "\"avail_gb\":$avail_gb"
    fi
}

check_cec_volume_sane() {
    local vol mute
    read vol mute < <(get_cec_volume)
    if check_audio_playing; then
        if [ -n "$vol" ] && [ "$vol" -eq 0 ] 2>/dev/null; then
            log "WARNING: Audio playing but CEC volume=$vol mute=$mute"
            return 1
        fi
        if [ "$mute" = "True" ]; then
            log "WARNING: Audio playing but CEC volume=$vol mute=$mute"
            return 1
        fi
    fi
    return 0
}

# ============================================================
# Service Management
# ============================================================
restart_cec_bridge() {
    log "Restarting CEC volume bridge..."
    log_json "cec_restart" "{}"
    systemctl restart tubehaus-cec-volume 2>/dev/null || true
    sleep 2
    if ! check_cec_bridge; then
        pkill -f "cec_volume.py" 2>/dev/null || true
        sleep 1
        nohup /usr/bin/python3 /home/user/cec_volume.py > /dev/null 2>&1 &
        sleep 3
    fi
}

restart_session() {
    log "RESTARTING kiosk session..."
    log_json "session_restart" "{}"
    pkill -f "chromium.*kiosk" 2>/dev/null || true
    pkill -f "X.*:0" 2>/dev/null || true
    pkill -f "openbox" 2>/dev/null || true
    sleep 2
    CACHED_ALSA_CARD=""
    # Fresh session, fresh timers: stale "since" timestamps from the old
    # session would otherwise re-trigger a second restart seconds later.
    audio_silent_since=0
    video_frozen_since=0
    video_at_end_since=0
    buffering_since=0
    paused_since=0
    audio_mismatch_since=0
    chromium_frozen_since=0
    last_np_id=""
    last_np_time=0
    start_kiosk
    sleep 8
    setup_audio
}

start_kiosk() {
    log "Starting kiosk (X11 + Chromium)..."
    log_json "kiosk_start" "{}"
    export DISPLAY=:0
    export XAUTHORITY=/home/user/.Xauthority

    pkill -f "X.*:0" 2>/dev/null || true
    pkill -f "chromium.*kiosk" 2>/dev/null || true
    pkill -f "openbox" 2>/dev/null || true
    sleep 2

    # Source Pi detection
    if [ -f "$PI_DETECT_SCRIPT" ]; then
        . "$PI_DETECT_SCRIPT"
    fi

    # Load preferences for channel
    if [ -f "$PREFS_ENV" ]; then
        . "$PREFS_ENV"
    fi
    KIOSK_CHANNEL="${CHANNEL_IDS:-UChazRwIaQ9lKrNhBhbTQQ9Q}"
    KIOSK_CHANNEL="${KIOSK_CHANNEL%%,*}"

    # Pi-specific Chromium flags
    CHROMIUM_EXTRA_FLAGS="--js-flags=--max-old-space-size=256"
    case "$PI_FAMILY" in
        pi5) CHROMIUM_EXTRA_FLAGS="--js-flags=--max-old-space-size=512" ;;
        pi4) CHROMIUM_EXTRA_FLAGS="--js-flags=--max-old-space-size=128 --disable-renderer-accessibility" ;;
        pi3bp|pi3b|pi3) CHROMIUM_EXTRA_FLAGS="--js-flags=--max-old-space-size=64 --disable-renderer-accessibility --disable-gpu-compositing --disable-software-rasterizer" ;;
        pi3ap|piap) CHROMIUM_EXTRA_FLAGS="--js-flags=--max-old-space-size=48 --disable-renderer-accessibility --disable-gpu-compositing --disable-software-rasterizer" ;;
        zero2w) CHROMIUM_EXTRA_FLAGS="--js-flags=--max-old-space-size=96 --disable-renderer-accessibility --disable-gpu-compositing" ;;
        zerow|zero) CHROMIUM_EXTRA_FLAGS="--js-flags=--max-old-space-size=32 --disable-renderer-accessibility --disable-gpu-compositing --disable-software-rasterizer" ;;
        cm4) CHROMIUM_EXTRA_FLAGS="--js-flags=--max-old-space-size=128 --disable-renderer-accessibility" ;;
        cm5) CHROMIUM_EXTRA_FLAGS="--js-flags=--max-old-space-size=512" ;;
        cm3p|cm3) CHROMIUM_EXTRA_FLAGS="--js-flags=--max-old-space-size=64 --disable-renderer-accessibility --disable-gpu-compositing --disable-software-rasterizer" ;;
    esac

    # Override with prefs if set
    if [ -n "${CHROMIUM_HEAP:-}" ]; then
        CHROMIUM_EXTRA_FLAGS="--js-flags=--max-old-space-size=${CHROMIUM_HEAP}"
    fi

    startx /home/user/.xinitrc -- :0 -auth /home/user/.Xauthority &
}

# ============================================================
# Initialization
# ============================================================
log "=== Kiosk Watchdog Started (config: CHECK_INTERVAL=${CHECK_INTERVAL}s) ==="
log_json "watchdog_start" "\"check_interval\":$CHECK_INTERVAL"

load_pi_detect
setup_audio

# Wait for TubeHaus
log "Waiting for TubeHaus..."
for i in {1..60}; do
    notify_watchdog
    if check_tubehaus; then
        log "TubeHaus is ready"
        break
    fi
    sleep 2
done

# Wait for CEC bridge
log "Waiting for CEC volume bridge..."
for i in {1..30}; do
    notify_watchdog
    if check_cec_bridge; then
        vol=$(get_cec_volume | awk '{print $1}')
        mute=$(get_cec_volume | awk '{print $2}')
        log "CEC bridge ready: vol=$vol mute=$mute"
        break
    fi
    sleep 2
done

# Start kiosk if needed
if ! check_x11 || ! check_chromium; then
    start_kiosk
    sleep 5
    setup_audio
fi

# ============================================================
# Main Loop
# ============================================================
while true; do
    notify_watchdog
    now=$(date +%s)

    # X11 check
    if ! check_x11; then
        log "X11 not running, restarting..."
        restart_session
        sleep 8
        continue
    fi

    # Chromium check
    if ! check_chromium; then
        log "Chromium not running, restarting..."
        restart_session
        sleep 8
        continue
    fi

    # Audio silence check
    if check_audio_playing; then
        audio_silent_since=0
    else
        if [ "$audio_silent_since" -eq 0 ]; then audio_silent_since=$now; fi
        if [ $((now - audio_silent_since)) -ge "$AUDIO_FROZEN_THRESHOLD" ]; then
            log "Audio silent for ${AUDIO_FROZEN_THRESHOLD}s with Chromium up"
            log_json "audio_silent" "\"threshold\":$AUDIO_FROZEN_THRESHOLD"
            restart_session
            audio_silent_since=0
            sleep 8
            continue
        fi
    fi

    # Video progress check
    if ! check_video_progress; then
        continue
    fi

    # Playback health check
    if ! check_playback_health; then
        continue
    fi

    # CEC bridge check
    if [ $((now - last_cec_check)) -ge "$CEC_CHECK_INTERVAL" ]; then
        if ! check_cec_bridge; then
            cec_failures=$((cec_failures + 1))
            last_cec_ok_logged=""
            log "CEC bridge check failed ($cec_failures/$CEC_MAX_FAILURES)"
            if [ "$cec_failures" -ge "$CEC_MAX_FAILURES" ]; then
                restart_cec_bridge
                cec_failures=0
                cec_bridge_restarted_at=$now
            fi
        else
            cec_failures=0
            if ! check_cec_volume_sane; then
                grace_elapsed=$((now - cec_bridge_restarted_at))
                if [ $grace_elapsed -ge "$CEC_VOLUME_GRACE_SECONDS" ]; then
                    log "CEC volume stale, restarting bridge..."
                    restart_cec_bridge
                    cec_bridge_restarted_at=$now
                else
                    log "CEC volume stale but within grace period (${grace_elapsed}s/${CEC_VOLUME_GRACE_SECONDS}s)"
                fi
            else
                vol=$(get_cec_volume | awk '{print $1}')
                mute=$(get_cec_volume | awk '{print $2}')
                if [ "v$vol/$mute" != "${last_cec_ok_logged:-}" ]; then
                    last_cec_ok_logged="v$vol/$mute"
                    log "CEC OK: vol=$vol mute=$mute"
                    log_json "cec_ok" "\"vol\":$vol,\"mute\":\"$mute\""
                fi
            fi
        fi
        last_cec_check=$now
    fi

    # Thermal check
    if [ $((now - last_thermal_check)) -ge 30 ]; then
        check_thermal || true
        last_thermal_check=$now
    fi

    # Memory check
    if [ $((now - last_memory_check)) -ge 60 ]; then
        check_chromium_memory || true
        last_memory_check=$now
    fi

    # Disk check
    if [ $((now - last_disk_check)) -ge 300 ]; then
        check_disk_space || true
        last_disk_check=$now
    fi

    # Network check
    if [ $((now - last_network_check)) -ge "$NETWORK_CHECK_INTERVAL" ]; then
        if ! check_network; then
            network_failures=$((network_failures + 1))
            log "Network check failed ($network_failures/$NETWORK_MAX_FAILURES)"
            if [ "$network_failures" -ge "$NETWORK_MAX_FAILURES" ]; then
                log "Network down, restarting session..."
                restart_session
                network_failures=0
            fi
        else
            network_failures=0
        fi
        last_network_check=$now
    fi

    # Chromium frozen check
    check_chromium_unresponsive || true

    # Periodic TubeHaus check & audio re-apply only on failure
    if [ $((now - last_check)) -ge 30 ]; then
        check_tubehaus || log "TubeHaus not accessible (will recover)"
        if ! check_audio_playing; then
            setup_audio
        fi
        last_check=$now
    fi

    sleep "$CHECK_INTERVAL"
done