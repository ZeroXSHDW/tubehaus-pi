#!/bin/bash
# Backup/Restore script for TubeHaus Pi 4 Kiosk configuration
# Usage: sudo bash deploy/config/backup-kiosk.sh backup|restore [backup_dir]

set -euo pipefail

BACKUP_DIR="${2:-/home/user/tubehaus-backup-$(date +%Y%m%d-%H%M%S)}"
USER_HOME="/home/user"

log() { echo "[backup-kiosk] $*"; }

backup() {
    log "Creating backup at $BACKUP_DIR"
    mkdir -p "$BACKUP_DIR"
    
    # Config files
    cp -v "$USER_HOME/.env" "$BACKUP_DIR/" 2>/dev/null || true
    cp -v "$USER_HOME/.xinitrc" "$BACKUP_DIR/" 2>/dev/null || true
    cp -v "$USER_HOME/.bash_profile" "$BACKUP_DIR/" 2>/dev/null || true
    cp -v "$USER_HOME/.asoundrc" "$BACKUP_DIR/" 2>/dev/null || true
    cp -v "$USER_HOME/cec_volume.py" "$BACKUP_DIR/" 2>/dev/null || true
    cp -v "$USER_HOME/control-server.py" "$BACKUP_DIR/" 2>/dev/null || true
    cp -v "$USER_HOME/control-dashboard.html" "$BACKUP_DIR/" 2>/dev/null || true
    cp -v "$USER_HOME/kiosk_watchdog.sh" "$BACKUP_DIR/" 2>/dev/null || true
    cp -v "$USER_HOME/pi-detect.sh" "$BACKUP_DIR/" 2>/dev/null || true
    cp -v "$USER_HOME/cec-discover-keymap.sh" "$BACKUP_DIR/" 2>/dev/null || true
    cp -v "$USER_HOME/setup-hdmi-audio.sh" "$BACKUP_DIR/" 2>/dev/null || true
    
    # Private prefs
    mkdir -p "$BACKUP_DIR/.config/tubehaus"
    cp -v "$USER_HOME/.config/tubehaus/preferences.env" "$BACKUP_DIR/.config/tubehaus/" 2>/dev/null || true
    
    # Extension
    cp -rv "$USER_HOME/tubehaus_ext" "$BACKUP_DIR/" 2>/dev/null || true
    
    # Systemd overrides
    mkdir -p "$BACKUP_DIR/systemd"
    cp -v /etc/systemd/system/tubehaus-cec-volume.service.d/override.conf "$BACKUP_DIR/systemd/" 2>/dev/null || true
    
    # Docker volumes (library)
    log "Backing up Docker volumes..."
    docker run --rm -v tubehaus_data:/data -v "$BACKUP_DIR":/backup alpine \
        cp /data/ytlib.json /backup/ytlib-backup.json 2>/dev/null || true
    
    # Create restore script
    cat > "$BACKUP_DIR/restore.sh" <<'RESTORE'
#!/bin/bash
# Auto-generated restore script
set -euo pipefail
BACKUP_DIR="$(dirname "$0")"
USER_HOME="/home/user"

log() { echo "[restore] $*"; }

# Restore config files
for f in .env .xinitrc .bash_profile .asoundrc cec_volume.py control-server.py control-dashboard.html kiosk_watchdog.sh pi-detect.sh cec-discover-keymap.sh setup-hdmi-audio.sh; do
    [ -f "$BACKUP_DIR/$f" ] && cp -v "$BACKUP_DIR/$f" "$USER_HOME/$f" && chown user:user "$USER_HOME/$f" 2>/dev/null || true
done

# Restore extension
[ -d "$BACKUP_DIR/tubehaus_ext" ] && cp -rv "$BACKUP_DIR/tubehaus_ext" "$USER_HOME/" && chown -R user:user "$USER_HOME/tubehaus_ext"

# Restore private prefs
mkdir -p "$USER_HOME/.config/tubehaus"
[ -f "$BACKUP_DIR/.config/tubehaus/preferences.env" ] && cp -v "$BACKUP_DIR/.config/tubehaus/preferences.env" "$USER_HOME/.config/tubehaus/" && chown -R user:user "$USER_HOME/.config/tubehaus"

# Restore systemd override
mkdir -p /etc/systemd/system/tubehaus-cec-volume.service.d
[ -f "$BACKUP_DIR/systemd/override.conf" ] && cp -v "$BACKUP_DIR/systemd/override.conf" /etc/systemd/system/tubehaus-cec-volume.service.d/

# Restore Docker volume
log "Restoring ytlib.json..."
docker run --rm -v tubehaus_data:/data -v "$BACKUP_DIR":/backup alpine \
    cp /backup/ytlib-backup.json /data/ytlib.json 2>/dev/null || true

log "Restore complete. Run: sudo systemctl daemon-reload && sudo systemctl restart tubehaus-cec-volume tubehaus-control-dashboard tubehaus-kiosk-watchdog"
RESTORE
    chmod +x "$BACKUP_DIR/restore.sh"
    
    log "Backup complete at $BACKUP_DIR"
    log "To restore: sudo bash $BACKUP_DIR/restore.sh"
}

restore() {
    if [ ! -d "$BACKUP_DIR" ]; then
        log "ERROR: Backup directory $BACKUP_DIR not found"
        exit 1
    fi
    if [ ! -f "$BACKUP_DIR/restore.sh" ]; then
        log "ERROR: No restore.sh found in $BACKUP_DIR"
        exit 1
    fi
    log "Restoring from $BACKUP_DIR"
    bash "$BACKUP_DIR/restore.sh"
}

case "${1:-}" in
    backup) backup ;;
    restore) restore ;;
    *) echo "Usage: $0 backup|restore [backup_dir]"; exit 1 ;;
esac
