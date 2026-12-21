#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ -f "$SCRIPT_DIR/.env" ]; then
    set -a
    # shellcheck disable=SC1091
    source "$SCRIPT_DIR/.env"
    set +a
fi

send_alert() {
    local msg="$1"
    echo "[ALERT] $msg" >&2
    if [ -n "${NTFY_TOPIC:-}" ]; then
        local topic_clean="${NTFY_TOPIC#https://ntfy.sh/}"
        curl -s --max-time 10 -d "$msg" "https://ntfy.sh/${topic_clean}" >/dev/null || true
    fi
}

# 1. Check NVMe mount & disk usage (>85%)
if ! mountpoint -q /mnt/nvme; then
    send_alert "🚨 PiCloud: /mnt/nvme is NOT mounted!"
    exit 1
fi

DISK_PCT=$(df /mnt/nvme | awk 'NR==2 {gsub("%",""); print $5}')
if [ "${DISK_PCT:-0}" -ge 85 ]; then
    send_alert "⚠️ PiCloud: NVMe storage is ${DISK_PCT}% full!"
fi

# 2. Check CPU temperature (>80°C)
if [ -f /sys/class/thermal/thermal_zone0/temp ]; then
    TEMP_C=$(awk '{printf "%d", $1/1000}' /sys/class/thermal/thermal_zone0/temp)
    if [ "$TEMP_C" -ge 80 ]; then
        send_alert "🔥 PiCloud: CPU temperature is ${TEMP_C}°C (throttling risk)!"
    fi
fi

# 3. Check critical containers
for cname in immich_server immich_postgres immich_redis immich_tailscale; do
    if ! docker ps --format '{{.Names}}' | grep -q "^${cname}$"; then
        send_alert "🛑 PiCloud: Container ${cname} is DOWN!"
    fi
done
