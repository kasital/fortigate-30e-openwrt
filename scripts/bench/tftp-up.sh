#!/usr/bin/env bash
# Temporary TFTP server for the FortiGate boot loader (Linux + NetworkManager).
# Dry-run by default: prints every command. Use --run to execute, --down to clean up.
#
# Usage: ./tftp-up.sh -i IFACE [--run|--down] [-s SERVER_IP/CIDR] [-r TFTP_ROOT]
#   -i  NIC cabled to the FortiGate image-download port (required)
#   -s  must match "TFTP server IP" shown by [R] in the boot menu (default 192.168.1.168/24)
#   -r  directory containing image.out (default ./tftp)
set -euo pipefail

IFACE=""
SERVER="192.168.1.168/24"
ROOT="$(pwd)/tftp"
CON="fgt-tftp-bench"
MODE="dry"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --run) MODE="run" ;;
    --down) MODE="down" ;;
    -i) IFACE="$2"; shift ;;
    -s) SERVER="$2"; shift ;;
    -r) ROOT="$(realpath "$2")"; shift ;;
    -h|--help) sed -n '2,9p' "$0"; exit 0 ;;
    *) echo "Unknown arg: $1" >&2; exit 2 ;;
  esac
  shift
done

[[ -n "$IFACE" ]] || { echo "Missing -i IFACE (see --help)" >&2; exit 2; }

do_cmd() { echo "+ $*"; [[ "$MODE" == "dry" ]] || "$@"; }
have_ufw() { command -v ufw >/dev/null 2>&1 && sudo ufw status 2>/dev/null | grep -q "Status: active"; }

if [[ "$MODE" == "down" ]]; then
  nmcli con down "$CON" 2>/dev/null || true
  nmcli con delete "$CON" 2>/dev/null || true
  if have_ufw; then sudo ufw delete allow in on "$IFACE" to any port 69 proto udp || true; fi
  echo "Cleaned up."
  exit 0
fi

[[ -f "$ROOT/image.out" ]] || { echo "Missing $ROOT/image.out" >&2; exit 1; }
ip link show "$IFACE" >/dev/null 2>&1 || { echo "Interface $IFACE not found" >&2; exit 1; }

# Static IP on the bench NIC only; never-default so it can't hijack routing
if ! nmcli -t -f NAME con show | grep -qx "$CON"; then
  do_cmd nmcli con add type ethernet ifname "$IFACE" con-name "$CON" \
    ipv4.method manual ipv4.addresses "$SERVER" ipv4.never-default yes \
    ipv6.method disabled connection.autoconnect yes
fi
do_cmd nmcli con up "$CON" || echo "(no link yet - comes up once the cable has carrier)"

# Open TFTP only on the bench NIC (skipped if ufw isn't active)
if [[ "$MODE" == "dry" ]] || have_ufw; then
  do_cmd sudo ufw allow in on "$IFACE" to any port 69 proto udp
fi

# Foreground TFTP-only dnsmasq (DNS off, bound to this NIC only). Ctrl+C to stop.
# --user keeps file access working when the TFTP root is under a mode-700 home dir.
do_cmd sudo dnsmasq --no-daemon --port=0 --enable-tftp --tftp-root="$ROOT" \
  --interface="$IFACE" --bind-interfaces --user="$USER" --group="$(id -gn)" --log-facility=-
