#!/usr/bin/env bash
# Dump every MTD partition from an OpenWrt initramfs (booted from RAM) to the PC,
# and verify each dump against a sha256 computed on the device.
# Run this BEFORE sysupgrade - it is your only copy of the original FortiOS flash.
#
# Usage: ./mtd-backup.sh [-h HOST] [-o OUTDIR]     (defaults: 192.168.1.1, ./backup)
set -euo pipefail

HOST="192.168.1.1"
OUT="./backup"
while [[ $# -gt 0 ]]; do
  case "$1" in
    -h) HOST="$2"; shift ;;
    -o) OUT="$2"; shift ;;
    --help) sed -n '2,6p' "$0"; exit 0 ;;
    *) echo "Unknown arg: $1" >&2; exit 2 ;;
  esac
  shift
done

# Throwaway host key: the initramfs generates a new one on every boot
SSH=(ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR "root@$HOST")

umask 077
mkdir -p "$OUT"
"${SSH[@]}" "cat /proc/mtd" > "$OUT/mtd-layout.txt"
cat "$OUT/mtd-layout.txt"

fail=0
while read -r dev size _ name; do
  d=${dev%:}; n=${name//\"/}
  f="$OUT/fgt-$d-$n.bin"
  "${SSH[@]}" "cat /dev/$d" < /dev/null > "$f"
  local_sum=$(sha256sum "$f" | cut -d' ' -f1)
  remote_sum=$("${SSH[@]}" "sha256sum /dev/$d" < /dev/null | cut -d' ' -f1)
  exp=$((16#$size)); got=$(stat -c%s "$f")
  if [[ "$local_sum" == "$remote_sum" && "$exp" == "$got" ]]; then
    echo "OK       $d $n ($got bytes)"
  else
    echo "MISMATCH $d $n (expected $exp, got $got)"; fail=1
  fi
done < <(grep '^mtd' "$OUT/mtd-layout.txt")

(cd "$OUT" && sha256sum ./*.bin > SHA256SUMS)
[[ $fail -eq 0 ]] && echo "All partitions verified. Copy $OUT somewhere other than this PC." \
                  || { echo "Some partitions failed - do NOT flash yet." >&2; exit 1; }
