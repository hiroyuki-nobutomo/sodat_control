#!/bin/bash
# Sodat WLAN keepalive watchdog.
#
# Two problems this script is here to solve:
#
#   (a) Power save on Pi's wlan0 is ON by default. Our upload cadence
#       leaves the link mostly idle, which lets the radio drop into
#       PSM. Some APs we've deployed against (notably AOI) don't
#       wake the station quickly, so the first packet after idle
#       times out and the upload is delayed by ~30 s. Worse, after
#       certain firmware updates the radio sometimes loses the
#       association entirely after a long idle.
#
#   (b) cloud-init / NetworkManager normally recovers a dropped link
#       on their own — but only if they notice. We've observed cases
#       where the link is administratively up but the default route
#       times out for tens of minutes before the OS kicks in.
#
# Strategy:
#   - Disable wlan0 power_save on every boot (it resets on every
#     interface up event, so a static config in
#     /etc/NetworkManager/conf.d/ alone doesn't always stick).
#   - Every INTERVAL seconds, ping the default gateway. After
#     MISS_THRESHOLD consecutive failures, nudge wlan0 to re-associate
#     (nmcli on Bookworm, wpa_cli on older releases as a fallback).
#   - nudge() retries up to NUDGE_ATTEMPTS times within a single
#     trigger, waiting NUDGE_SETTLE seconds between tries and
#     verifying association via `iw link` — AOI's hidden-SSID AP
#     loses the first nudge often enough that a single retry is
#     not enough.
#
#   - Escalation when nudges do not bring the link back (S01, 2026-11-15:
#     wlan0 stayed down all day; only a reboot recovered it):
#       stage 2 — after 2 failed nudges in a row, restart NetworkManager
#                 (or bounce the interface) and reload the driver state;
#       stage 3 — after REBOOT_AFTER seconds offline in a row, reboot.
#     Reboot guards: never within REBOOT_AFTER of boot, and at most
#     MAX_REBOOTS per 24 h (counted in $STATE_DIR) so a dead AP cannot
#     cause a reboot loop; past the cap the watchdog keeps nudging.
#
# Logs go to /var/log/sodat-wlan-keepalive.log. Service runs forever
# under systemd; restart loop is in the unit file, not here.

set -u

LOG="${SODAT_WLAN_LOG:-/var/log/sodat-wlan-keepalive.log}"
IFACE=wlan0
INTERVAL="${SODAT_WLAN_INTERVAL:-300}"        # seconds between gw pings
MISS_THRESHOLD="${SODAT_WLAN_MISS_THRESHOLD:-3}"
REBOOT_AFTER="${SODAT_WLAN_REBOOT_AFTER:-1800}"   # seconds offline before rebooting (0 = never)
MAX_REBOOTS="${SODAT_WLAN_MAX_REBOOTS:-3}"        # per 24 h
STATE_DIR="${SODAT_WLAN_STATE_DIR:-/var/lib/sodat-wlan}"
mkdir -p "$STATE_DIR"

exec >>"$LOG" 2>&1

log() { echo "$(date -Is) $*"; }

disable_power_save() {
    iw dev "$IFACE" set power_save off 2>/dev/null || true
}

NUDGE_ATTEMPTS="${SODAT_WLAN_NUDGE_ATTEMPTS:-3}"
NUDGE_SETTLE="${SODAT_WLAN_NUDGE_SETTLE:-15}"

nudge_once() {
    # NetworkManager (default on Pi OS Bookworm) preferred; fall back
    # to wpa_cli reconfigure on older releases.
    if command -v nmcli >/dev/null 2>&1; then
        nmcli device disconnect "$IFACE" 2>/dev/null || true
        sleep 3
        nmcli device connect "$IFACE" 2>/dev/null || true
    elif command -v wpa_cli >/dev/null 2>&1; then
        wpa_cli -i "$IFACE" reconfigure 2>/dev/null || true
    else
        ip link set "$IFACE" down 2>/dev/null || true
        sleep 2
        ip link set "$IFACE" up 2>/dev/null || true
    fi
}

nudge() {
    # Try several times before giving up. AOI's hidden-SSID + flaky-AP
    # combination regularly loses the first nudge to a probe-response
    # race or DHCP timeout; without an inner retry, the next attempt
    # is gated by another MISS_THRESHOLD * INTERVAL of silence.
    local attempt
    for attempt in $(seq 1 "$NUDGE_ATTEMPTS"); do
        log "nudging $IFACE (attempt $attempt/$NUDGE_ATTEMPTS)"
        nudge_once
        sleep "$NUDGE_SETTLE"
        if iw dev "$IFACE" link 2>/dev/null | grep -q '^Connected to'; then
            log "nudge succeeded on attempt $attempt"
            return 0
        fi
        log "still not associated after attempt $attempt"
    done
    log "nudge gave up after $NUDGE_ATTEMPTS attempts; will retry next cycle"
    return 1
}

restart_network() {
    log "stage 2: restarting network stack"
    if systemctl is-active --quiet NetworkManager 2>/dev/null; then
        systemctl restart NetworkManager 2>/dev/null || true
    elif systemctl is-active --quiet wpa_supplicant 2>/dev/null; then
        systemctl restart wpa_supplicant 2>/dev/null || true
    fi
    ip link set "$IFACE" down 2>/dev/null || true
    sleep 3
    ip link set "$IFACE" up 2>/dev/null || true
    sleep "$NUDGE_SETTLE"
    disable_power_save
}

uptime_s() { cut -d. -f1 "${SODAT_WLAN_UPTIME_FILE:-/proc/uptime}"; }

maybe_reboot() {
    local offline_s=$1 now recent
    [ "$REBOOT_AFTER" -gt 0 ] || return 0
    [ "$offline_s" -ge "$REBOOT_AFTER" ] || return 0
    if [ "$(uptime_s)" -lt "$REBOOT_AFTER" ]; then
        return 0                                   # just booted; give it time
    fi
    now=$(date +%s)
    touch "$STATE_DIR/reboots"
    # keep only reboots from the last 24 h
    awk -v cut=$((now - 86400)) '$1 >= cut' "$STATE_DIR/reboots" > "$STATE_DIR/reboots.tmp" \
        && mv "$STATE_DIR/reboots.tmp" "$STATE_DIR/reboots"
    recent=$(wc -l < "$STATE_DIR/reboots")
    if [ "$recent" -ge "$MAX_REBOOTS" ]; then
        log "stage 3: offline ${offline_s}s but already rebooted ${recent}x in 24h; not rebooting"
        return 0
    fi
    echo "$now" >> "$STATE_DIR/reboots"
    log "stage 3: offline ${offline_s}s (>= ${REBOOT_AFTER}s); rebooting ($((recent + 1))/${MAX_REBOOTS} in 24h)"
    sync
    systemctl reboot
}

disable_power_save
log "starting (interval=${INTERVAL}s threshold=${MISS_THRESHOLD} reboot_after=${REBOOT_AFTER}s max_reboots=${MAX_REBOOTS}/24h power_save=$(iw dev "$IFACE" get power_save 2>/dev/null | awk '{print $NF}'))"

miss=0
failed_nudges=0
offline_since=0
while true; do
    sleep "$INTERVAL"

    # Power save creeps back after each link-up event (DHCP renew, roam,
    # etc.), so re-disable every cycle. Idempotent + cheap.
    disable_power_save

    # Two-stage health check, L2 then L3. The radio losing association
    # is the failure mode we built this watchdog for; pinging the
    # gateway covers the remaining "associated but no traffic" case
    # without churning the link on transient route flaps.
    if ! iw dev "$IFACE" link 2>/dev/null | grep -q '^Connected to'; then
        miss=$((miss + 1))
        log "$IFACE not associated (miss=$miss)"
    else
        gw="$(ip route 2>/dev/null | awk '/default/ {print $3; exit}')"
        if [ -z "$gw" ]; then
            miss=$((miss + 1))
            log "associated but no default route (miss=$miss)"
        elif ping -c 2 -W 3 "$gw" >/dev/null 2>&1; then
            if [ "$offline_since" -ne 0 ]; then
                log "link back after $(( $(date +%s) - offline_since ))s"
            fi
            miss=0
            failed_nudges=0
            offline_since=0
        else
            miss=$((miss + 1))
            log "gw $gw unreachable (miss=$miss)"
        fi
    fi

    if [ "$miss" -gt 0 ] && [ "$offline_since" -eq 0 ]; then
        offline_since=$(( $(date +%s) - INTERVAL ))  # the check that missed covers the last interval
    fi

    if [ "$miss" -ge "$MISS_THRESHOLD" ]; then
        log "miss=$miss reached threshold; nudging $IFACE"
        if nudge; then
            failed_nudges=0
        else
            failed_nudges=$((failed_nudges + 1))
            if [ "$failed_nudges" -ge 2 ]; then
                restart_network
                failed_nudges=0
                miss=0
                continue          # judge stage 2 on the next check before considering a reboot
            fi
        fi
        miss=0
    fi

    if [ "$offline_since" -ne 0 ]; then
        maybe_reboot $(( $(date +%s) - offline_since ))
    fi
done
