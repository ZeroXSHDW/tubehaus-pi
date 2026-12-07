#!/bin/bash
# Watchdog to ensure chromium kiosk, X11, audio, and CEC volume stay running

LOG_FILE="/home/user/kiosk_watchdog.log"

# Read channel ID from preferences.env if available
CHANNEL_ID="${TUBEHAUS_CHANNEL:-UCtqJjb-miZrlCYrQq4iXfgQ}"
PREFS_ENV="/home/user/tubehaus-cec-tweaks/user-config/preferences.env"
if [ -f "$PREFS_ENV" ]; then
    CHANNEL_ID=$(grep '^CHANNEL_IDS=' "$PREFS_ENV" 2>/dev/null | cut -d= -f2 | tr -d "'\"" | cut -d, -f1 || echo "$CHANNEL_ID")
fi

# Rotate log if it exceeds 5MB
if [ -f "$LOG_FILE" ] && [ "$(stat -c%s "$LOG_FILE" 2>/dev/null || echo 0)" -gt 5242880 ]; then
    mv "$LOG_FILE" "$LOG_FILE.old"
    touch "$LOG_FILE"
fi

log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $1" | tee -a "$LOG_FILE"
}

# Verify startx is available (needed to launch X11 + Chromium kiosk)
if ! command -v startx >/dev/null 2>&1; then
    log "ERROR: startx not found. Install x11-xserver-utils / xinit package."
    log "  Run: apt-get install xinit xserver-xorg x11-xserver-utils"
    exit 1
fi

# Verify chromium binary exists
if [ ! -x /usr/lib/chromium/chromium ] && ! command -v chromium >/dev/null 2>&1 && ! command -v chromium-browser >/dev/null 2>&1; then
    log "ERROR: chromium binary not found. Install chromium package."
    log "  Run: apt-get install chromium"
    exit 1
fi

# Cached ALSA PCM card - detected once, re-detected only when audio breaks.
# Prevents card flapping (0 <-> 1) on every setup_audio() call.
CACHED_ALSA_CARD=""

# Function to find the default ALSA PCM card (dynamic, not hardcoded)
# Prefers cards in RUNNING state (active playback), falls back to any card,
# then to card 1 (vc4hdmi0 on Pi 4). Checks all PCM playback subdevices.
find_default_pcm_card() {
    local card state best=""
    # If we already have a cached card and its PCM is still usable, reuse it.
    if [ -n "$CACHED_ALSA_CARD" ]; then
        local cached_status="/proc/asound/card${CACHED_ALSA_CARD}/pcm0p/sub0/status"
        if [ -f "$cached_status" ]; then
            state=$(grep -o "^state: [A-Z]*" "$cached_status" 2>/dev/null)
            if [ "$state" = "state: RUNNING" ] || [ -n "$state" ]; then
                echo "$cached_status"
                return 0
            fi
        fi
    fi
    for card in /proc/asound/card*/pcm0p/sub0/status; do
        [ -f "$card" ] || continue
        state=$(grep -o "^state: [A-Z]*" "$card" 2>/dev/null)
        if [ "$state" = "state: RUNNING" ]; then
            CACHED_ALSA_CARD="${card#/proc/asound/card}"
            CACHED_ALSA_CARD="${CACHED_ALSA_CARD%%/*}"
            echo "$card"
            return 0
        fi
        if [ -z "$best" ]; then best="$card"; fi
    done
    # Also check other PCM playback subdevices (pcm1p, etc.)
    for card in /proc/asound/card*/pcm*[0-9]p/sub*/status; do
        [ -f "$card" ] || continue
        case "$card" in
            */pcm0p/sub0/status) continue ;; # already checked
        esac
        state=$(grep -o "^state: [A-Z]*" "$card" 2>/dev/null)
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

# Function to setup HDMI audio
setup_audio() {
    log "Setting up HDMI audio..."

    # No PulseAudio/PipeWire on this kiosk: the default ALSA device is HDMI
    # (card 1, vc4hdmi0) via ~/.asoundrc. vc4hdmi has no hardware mixer, so
    # amixer is a harmless no-op; audio volume is software-controlled.
    # Find the actual default PCM card instead of hardcoding card 1.
    local pcm
    pcm=$(find_default_pcm_card)
    local card="${pcm#/proc/asound/card}"
    card="${card%%/*}"
    amixer -c "$card" sset 'PCM' 100% unmute 2>/dev/null || true
    log "HDMI audio configured (ALSA card $card)"
}

# Function to check if X11 is running
check_x11() {
    pgrep -f "X.*:0" > /dev/null
}

# Function to check if chromium is running
check_chromium() {
    pgrep -f "chromium.*kiosk" > /dev/null
}

# Thermal throttling configuration
THERMAL_WARN=70000      # 70°C - warn
THERMAL_THROTTLE=75000  # 75°C - reduce quality
THERMAL_CRITICAL=80000  # 80°C - aggressive quality reduction

# Function to get CPU temperature (millidegrees Celsius)
get_cpu_temp() {
    cat /sys/class/thermal/thermal_zone0/temp 2>/dev/null || echo 0
}

# Function to reduce video quality via TubeHaus thermal API (best-effort)
reduce_quality() {
    local target_quality="$1"
    log "THERMAL: Would reduce quality to ${target_quality}p (TubeHaus thermal API not implemented on this build)"
}

# Function to check thermal state and throttle if needed
check_thermal() {
    local temp
    temp=$(get_cpu_temp)
    [ "$temp" -eq 0 ] && return 0  # No thermal zone, skip

    if [ "$temp" -ge $THERMAL_CRITICAL ]; then
        log "THERMAL CRITICAL: ${temp}°C"
        reduce_quality "480"
    elif [ "$temp" -ge $THERMAL_THROTTLE ]; then
        log "THERMAL THROTTLE: ${temp}°C"
        reduce_quality "720"
    elif [ "$temp" -ge $THERMAL_WARN ]; then
        log "THERMAL WARN: ${temp}°C - monitoring"
    fi
}

# Function to check Chromium memory usage (RSS in MB)
# Returns 0 if OK, 1 if over threshold
CHROMIUM_MEM_WARN_MB=800
CHROMIUM_MEM_CRITICAL_MB=1000
check_chromium_memory() {
    local pid rss_mb
    pid=$(pgrep -f "chromium.*kiosk" | head -1)
    [ -z "$pid" ] && return 0
    rss_mb=$(awk '/VmRSS/ {print int($2/1024)}' /proc/$pid/status 2>/dev/null)
    [ -z "$rss_mb" ] && return 0
    
    if [ "$rss_mb" -ge $CHROMIUM_MEM_CRITICAL_MB ]; then
        log "CHROMIUM MEMORY CRITICAL: ${rss_mb}MB (threshold ${CHROMIUM_MEM_CRITICAL_MB}MB), restarting..."
        restart_session
        return 1
    elif [ "$rss_mb" -ge $CHROMIUM_MEM_WARN_MB ]; then
        log "CHROMIUM MEMORY WARN: ${rss_mb}MB (threshold ${CHROMIUM_MEM_WARN_MB}MB)"
    fi
    return 0
}

# Function to check if tubehaus is accessible
check_tubehaus() {
    curl -s -f -o /dev/null -H "Accept: text/html" "http://localhost/channel/${CHANNEL_ID}" --max-time 5
}

# Function to check if HDMI audio is playing (PCM state RUNNING)
# Checks ALL PCM playback subdevices across ALL cards, not just pcm0p/sub0.
check_audio_playing() {
    local pcm st
    for pcm in /proc/asound/card*/pcm*/sub*/status; do
        [ -f "$pcm" ] || continue
        st=$(grep -o "^state: [A-Z]*" "$pcm" 2>/dev/null)
        [ "$st" = "state: RUNNING" ] && return 0
    done
    return 1
}

# Function to check CEC volume bridge
check_cec_bridge() {
    # Use /health endpoint for lighter check, fall back to /volume
    curl -s -f http://localhost:8765/health --max-time 3 >/dev/null 2>&1 && return 0
    local vol_data
    vol_data=$(curl -s -f http://localhost:8765/volume --max-time 3 2>/dev/null) || return 1
    echo "$vol_data" | grep -q '"vol"' || return 1
    return 0
}

# Function to get CEC volume state
get_cec_volume() {
    curl -s http://localhost:8765/volume --max-time 3 2>/dev/null | python3 -c "
import sys, json
try:
    d = json.load(sys.stdin)
    print(d.get('vol', 0), d.get('mute', False))
except:
    print('0', 'False')
"
}

# Function to check network connectivity (YouTube reachable = playback works)
check_network() {
    # Quick DNS + TCP check to YouTube (port 443)
    timeout 5 bash -c '</dev/tcp/www.youtube.com/443' 2>/dev/null || return 1
    return 0
}

# Function to check if Chromium is frozen (stuck in uninterruptible sleep state D)
check_chromium_unresponsive() {
    local pid state
    pid=$(pgrep -f "chromium.*kiosk" | head -1)
    [ -z "$pid" ] && return 0  # Chromium not running, handled elsewhere
    state=$(awk '{print $3}' /proc/$pid/stat 2>/dev/null)
    # State D = uninterruptible sleep (frozen waiting on I/O)
    if [ "$state" = "D" ]; then
        if [ "$chromium_frozen_since" -eq 0 ]; then
            chromium_frozen_since=$now
        elif [ $((now - chromium_frozen_since)) -ge $CHROMIUM_FROZEN_THRESHOLD ]; then
            log "Chromium frozen (state D) for $CHROMIUM_FROZEN_THRESHOLD s, restarting kiosk..."
            restart_session
            chromium_frozen_since=0
            return 1
        fi
    else
        chromium_frozen_since=0
    fi
    return 0
}

# Function to check if CEC volume is sane (not muted/zero when playing)
check_cec_volume_sane() {
    local vol mute
    read vol mute < <(get_cec_volume)
    # If audio is playing but CEC volume is 0 or muted, something's wrong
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

# Function to check if the video is actually progressing (not frozen)
# Compares now_playing.id and currentTime over time; if the same video has
# been playing for VIDEO_FROZEN_THRESHOLD seconds without progress, restart.
check_video_progress() {
    local status np_id np_time np_paused
    status=$(curl -s -f http://localhost:8765/status --max-time 3 2>/dev/null) || return 0
    np_id=$(echo "$status" | python3 -c "import sys,json; d=json.load(sys.stdin); print((d.get('now_playing') or {}).get('id',''))" 2>/dev/null)
    np_time=$(echo "$status" | python3 -c "import sys,json; d=json.load(sys.stdin); print(int((d.get('now_playing') or {}).get('currentTime',0)))" 2>/dev/null)
    np_paused=$(echo "$status" | python3 -c "import sys,json; d=json.load(sys.stdin); print((d.get('now_playing') or {}).get('paused',True))" 2>/dev/null)
    np_duration=$(echo "$status" | python3 -c "import sys,json; d=json.load(sys.stdin); print(int((d.get('now_playing') or {}).get('duration',0)))" 2>/dev/null)

    [ -z "$np_id" ] && return 0  # no now-playing data, skip

    # Check if video is at end (within 1 second) but not advancing to next
    if [ -n "$np_duration" ] && [ "$np_duration" -gt 0 ] && [ "$np_time" -ge $((np_duration - 1)) ] && [ "$np_paused" != "True" ]; then
        if [ "$video_at_end_since" -eq 0 ]; then
            video_at_end_since=$now
        elif [ $((now - video_at_end_since)) -ge 30 ]; then
            log "VIDEO AT END: video ${np_id:0:11} at ${np_time}s/${np_duration}s for 30s without advancing, restarting..."
            restart_session
            video_at_end_since=0
            sleep 8
            return 1
        fi
    else
        video_at_end_since=0
    fi

    if [ "$np_id" = "$last_np_id" ] && [ "$np_paused" != "True" ]; then
        if [ "$np_time" -gt "$last_np_time" ] 2>/dev/null; then
            # Video is progressing, reset frozen timer
            video_frozen_since=0
            last_np_time="$np_time"
        elif [ "$video_frozen_since" -eq 0 ]; then
            video_frozen_since=$now
        elif [ $((now - video_frozen_since)) -ge $VIDEO_FROZEN_THRESHOLD ]; then
            log "VIDEO FROZEN: same video ${np_id:0:11} at ${np_time}s for $VIDEO_FROZEN_THRESHOLD s, restarting kiosk..."
            restart_session
            video_frozen_since=0
            last_np_id=""
            last_np_time=0
            sleep 8
            return 1  # signal restart happened
        fi
    else
        # Different video or paused, reset
        video_frozen_since=0
        last_np_id="$np_id"
        last_np_time="$np_time"
    fi
    return 0
}

# Function to check comprehensive playback health (audio + video + buffering)
# Returns 0 if healthy, 1 if playback appears stuck (triggers restart)
check_playback_health() {
    local status np_id np_time np_paused np_duration np_ready_state
    status=$(curl -s -f http://localhost:8765/status --max-time 3 2>/dev/null) || return 0
    np_id=$(echo "$status" | python3 -c "import sys,json; d=json.load(sys.stdin); print((d.get('now_playing') or {}).get('id',''))" 2>/dev/null)
    np_time=$(echo "$status" | python3 -c "import sys,json; d=json.load(sys.stdin); print(int((d.get('now_playing') or {}).get('currentTime',0)))" 2>/dev/null)
    np_paused=$(echo "$status" | python3 -c "import sys,json; d=json.load(sys.stdin); print((d.get('now_playing') or {}).get('paused',True))" 2>/dev/null)
    np_duration=$(echo "$status" | python3 -c "import sys,json; d=json.load(sys.stdin); print(int((d.get('now_playing') or {}).get('duration',0)))" 2>/dev/null)
    # readyState: 0=HAVE_NOTHING, 1=HAVE_METADATA, 2=HAVE_CURRENT_DATA, 3=HAVE_FUTURE_DATA, 4=HAVE_ENOUGH_DATA
    np_ready_state=$(echo "$status" | python3 -c "import sys,json; d=json.load(sys.stdin); print((d.get('now_playing') or {}).get('readyState',0))" 2>/dev/null)

    [ -z "$np_id" ] && return 0  # no now-playing data, skip

    # Check if video element is in a buffering/stalled state (readyState < 3)
    if [ -n "$np_ready_state" ] && [ "$np_ready_state" -lt 3 ] && [ "$np_paused" != "True" ]; then
        if [ "$buffering_since" -eq 0 ]; then
            buffering_since=$now
        elif [ $((now - buffering_since)) -ge 30 ]; then
            log "BUFFERING STALLED: video ${np_id:0:11} readyState=$np_ready_state for 30s, restarting..."
            restart_session
            buffering_since=0
            sleep 8
            return 1
        fi
    else
        buffering_since=0
    fi

    # Check if paused when it shouldn't be (video should be playing)
    if [ "$np_paused" = "True" ] && [ -n "$np_duration" ] && [ "$np_duration" -gt 0 ]; then
        if [ "$paused_since" -eq 0 ]; then
            paused_since=$now
        elif [ $((now - paused_since)) -ge 30 ]; then
            log "PAUSED STUCK: video ${np_id:0:11} paused for 30s, restarting..."
            restart_session
            paused_since=0
            sleep 8
            return 1
        fi
    else
        paused_since=0
    fi

    # Verify audio is actually playing when video claims to play
    if [ "$np_paused" != "True" ] && [ -n "$np_duration" ] && [ "$np_duration" -gt 0 ]; then
        if ! check_audio_playing; then
            if [ "$audio_mismatch_since" -eq 0 ]; then
                audio_mismatch_since=$now
            elif [ $((now - audio_mismatch_since)) -ge 30 ]; then
                log "AUDIO/VIDEO MISMATCH: video playing but no audio for 30s, restarting..."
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

# Function to restart CEC volume bridge
restart_cec_bridge() {
    log "Restarting CEC volume bridge..."
    systemctl restart tubehaus-cec-volume 2>/dev/null || true
    # Fallback: kill and restart directly if systemd is not available
    if ! curl -s -f http://localhost:8765/health --max-time 3 >/dev/null 2>&1; then
        pkill -f "cec_volume.py" 2>/dev/null || true
        sleep 1
        nohup /usr/bin/python3 /home/user/cec_volume.py > /dev/null 2>&1 &
        sleep 3
    fi
}

# Function to restart the whole kiosk session (X11 + Chromium)
restart_session() {
    log "RESTARTING kiosk session (frozen or dead)..."
    pkill -f "chromium.*kiosk" 2>/dev/null
    pkill -f "X.*:0" 2>/dev/null
    sleep 2
    # Reset cached ALSA card so it re-detects after restart
    CACHED_ALSA_CARD=""
    start_kiosk
    sleep 8
    setup_audio
}

# Function to start X11 + Chromium
start_kiosk() {
    log "Starting kiosk (X11 + Chromium)..."
    export DISPLAY=:0
    export XAUTHORITY=/home/user/.Xauthority
    
    # Kill any existing X on :0 and chromium processes
    pkill -f "X.*:0" 2>/dev/null
    pkill -f "chromium.*kiosk" 2>/dev/null
    pkill -f "openbox" 2>/dev/null
    sleep 2
    
    # Source Pi detection for correct flags
    PI_DETECT="/home/user/tubehaus-cec-tweaks/deploy/config/pi-detect.sh"
    [ -f "$PI_DETECT" ] && . "$PI_DETECT"
    
    # Load preferences for channel
    PREFS_ENV="/home/user/tubehaus-cec-tweaks/user-config/preferences.env"
    [ -f "$PREFS_ENV" ] && . "$PREFS_ENV"
    KIOSK_CHANNEL="${CHANNEL_IDS:-UChazRwIaQ9lKrNhBhbTQQ9Q}"
    KIOSK_CHANNEL="${KIOSK_CHANNEL%%,*}"
    
    # Pi-specific Chromium flags (same as .xinitrc)
    CHROMIUM_EXTRA_FLAGS="--js-flags=--max-old-space-size=256"
    case "$PI_FAMILY" in
        pi5)
            CHROMIUM_EXTRA_FLAGS="--js-flags=--max-old-space-size=512"
            ;;
        pi4)
            CHROMIUM_EXTRA_FLAGS="--js-flags=--max-old-space-size=128 --disable-renderer-accessibility"
            ;;
        pi3bp|pi3)
            CHROMIUM_EXTRA_FLAGS="--js-flags=--max-old-space-size=64 --disable-renderer-accessibility --disable-gpu-compositing --disable-software-rasterizer"
            ;;
        zero2w|cm4)
            CHROMIUM_EXTRA_FLAGS="--js-flags=--max-old-space-size=96 --disable-renderer-accessibility --disable-gpu-compositing"
            ;;
    esac
    
    # Start X11 with openbox + chromium via .xinitrc approach
    # Use exec to replace shell, ensuring clean process tree
    startx /home/user/.xinitrc -- :0 -auth /home/user/.Xauthority &
}

# Initial setup
log "=== Kiosk Watchdog Started ==="
setup_audio

# Wait for tubehaus to be ready
log "Waiting for TubeHaus to be ready..."
for i in {1..60}; do
    if check_tubehaus; then
        log "TubeHaus is ready"
        break
    fi
    sleep 2
done

# Wait for CEC bridge to be ready
log "Waiting for CEC volume bridge..."
for i in {1..30}; do
    if check_cec_bridge; then
        vol=$(get_cec_volume | awk '{print $1}')
        mute=$(get_cec_volume | awk '{print $2}')
        log "CEC bridge ready: vol=$vol mute=$mute"
        break
    fi
    sleep 2
done

# Start kiosk if not running
if ! check_x11 || ! check_chromium; then
    start_kiosk
    sleep 5
    setup_audio
fi

# Function to check disk space (warn if free space below threshold GB)
check_disk_space() {
    local avail
    avail=$(df --output=avail /home 2>/dev/null | tail -1 | tr -d '[:space:]')
    [ -z "$avail" ] && return 0
    local avail_gb=$((avail / 1024 / 1024))
    if [ "$avail_gb" -lt "$DISK_WARN_GB" ]; then
        log "WARNING: Only ${avail_gb}GB free on /home (< ${DISK_WARN_GB}GB threshold)"
    fi
}

# Main loop
CHECK_INTERVAL=5
AUDIO_FROZEN_THRESHOLD=60    # 60 s of silent audio while Chromium up = frozen
VIDEO_FROZEN_THRESHOLD=60    # 60 s of same video without progress = frozen
CEC_CHECK_INTERVAL=30        # Check CEC bridge every 30s
audio_silent_since=0
video_frozen_since=0
video_at_end_since=0
last_np_id=""
last_np_time=0
chromium_frozen_since=0
CHROMIUM_FROZEN_THRESHOLD=60   # 1 min of Chromium stuck in D state = frozen
last_check=0
last_cec_check=0
last_thermal_check=0
last_disk_check=0
last_network_check=0
last_memory_check=0
cec_failures=0
network_failures=0
DISK_WARN_GB=1
# Track when CEC bridge last restarted, to avoid volume=0 stale loop.
# Initialize to now so the grace period applies on the first check too.
cec_bridge_restarted_at=$(date +%s)
CEC_VOLUME_GRACE_SECONDS=15   # grace period after bridge restart before stale-volume check

# Playback health check timers
buffering_since=0
paused_since=0
audio_mismatch_since=0

while true; do
    now=$(date +%s)
    
    # Check X11
    if ! check_x11; then
        log "X11 not running, restarting..."
        restart_session
        sleep 8
        continue
    fi
    
    # Check Chromium
    if ! check_chromium; then
        log "Chromium not running, restarting..."
        restart_session
        sleep 8
        continue
    fi
    
    # Check audio: if Chromium up but audio silent too long, the kiosk is frozen
    if check_audio_playing; then
        audio_silent_since=0
    else
        if [ "$audio_silent_since" -eq 0 ]; then
            audio_silent_since=$now
        elif [ $((now - audio_silent_since)) -ge $AUDIO_FROZEN_THRESHOLD ]; then
            log "Audio silent for $AUDIO_FROZEN_THRESHOLD s with Chromium up: kiosk appears frozen, restarting..."
            restart_session
            audio_silent_since=0
            sleep 8
            continue
        fi
    fi

    # Check video progress: if same video not advancing for too long, frozen
    if check_video_progress; then
        :
    else
        continue  # restart_session was already called inside check_video_progress
    fi

    # Comprehensive playback health check: buffering, paused, audio/video sync
    if check_playback_health; then
        :
    else
        continue  # restart_session was already called inside check_playback_health
    fi

    # Check CEC volume bridge periodically
    if [ $((now - last_cec_check)) -ge $CEC_CHECK_INTERVAL ]; then
        if ! check_cec_bridge; then
            cec_failures=$((cec_failures + 1))
            log "CEC bridge check failed ($cec_failures/3)"
            if [ $cec_failures -ge 3 ]; then
                restart_cec_bridge
                cec_failures=0
                cec_bridge_restarted_at=$now
                log "CEC bridge restarted at $now; volume sanity check gated for ${CEC_VOLUME_GRACE_SECONDS}s"
            fi
        else
            cec_failures=0
            # Verify volume is sane when audio playing, but only after grace period
            # following a bridge restart (extension needs time to sync volume back)
            if ! check_cec_volume_sane; then
                local grace_elapsed=$((now - cec_bridge_restarted_at))
                if [ $cec_bridge_restarted_at -eq 0 ] || [ $grace_elapsed -ge $CEC_VOLUME_GRACE_SECONDS ]; then
                    log "CEC volume appears stale, restarting bridge..."
                    restart_cec_bridge
                    cec_bridge_restarted_at=$now
                else
                    log "CEC volume stale but within grace period (${grace_elapsed}s/${CEC_VOLUME_GRACE_SECONDS}s), skipping restart"
                fi
            else
                vol=$(get_cec_volume | awk '{print $1}')
                mute=$(get_cec_volume | awk '{print $2}')
                log "CEC OK: vol=$vol mute=$mute"
            fi
        fi
        last_cec_check=$now
    fi
    
    # Check thermal state every 30 seconds
    if [ $((now - last_thermal_check)) -ge 30 ]; then
        check_thermal
        last_thermal_check=$now
    fi

    # Check Chromium memory every 60 seconds
    if [ $((now - last_memory_check)) -ge 60 ]; then
        check_chromium_memory
        last_memory_check=$now
    fi

    # Check disk space every 5 minutes
    if [ $((now - last_disk_check)) -ge 300 ]; then
        check_disk_space
        last_disk_check=$now
    fi

    # Check network connectivity every 30 seconds (YouTube reachable = playback works)
    if [ $((now - last_network_check)) -ge 30 ]; then
        if ! check_network; then
            network_failures=$((network_failures + 1))
            log "Network check failed ($network_failures/3)"
            if [ $network_failures -ge 3 ]; then
                log "Network down for $((30 * 3))s, restarting kiosk session..."
                restart_session
                network_failures=0
            fi
        else
            network_failures=0
        fi
        last_network_check=$now
    fi

    # Check Chromium is not frozen (stuck in D state)
    check_chromium_unresponsive

    # Check TubeHaus (log only) and re-apply audio only if audio is not playing
    # (setup_audio every 30s caused ALSA card flapping; only re-apply on actual failure)
    if [ $((now - last_check)) -ge 30 ]; then
        check_tubehaus || log "TubeHaus not accessible (will recover on its own)"
        if ! check_audio_playing; then
            setup_audio
        fi
        last_check=$now
    fi
    
    sleep $CHECK_INTERVAL
done