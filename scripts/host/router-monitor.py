#!/usr/bin/env python3
"""OpenWrt home-router event monitor (run every 5 minutes from cron/systemd).

Prints a short message ONLY when something happened, so you can pipe it into
any notifier (ntfy, Telegram bot, mail, a chat bot) and stay silent otherwise:

    */5 * * * * /path/router-monitor.py | ifne curl -s -d @- ntfy.sh/<topic>

Events: WAN down/up with duration (needs scripts/router/99-wan-events on the
router), router reboot, router unreachable from this host, new WireGuard
session per peer (with source IP). Events during quiet hours are queued and
sent on the first run after quiet hours end. The first run only records a baseline.

Config via environment: ROUTER_HOST (192.168.1.1), MONITOR_TZ (UTC),
QUIET_HOURS ("0-7", empty to disable), MONITOR_STATE (~/.local/state/router-monitor.json).
Usage: router-monitor.py [--dry-run]
"""
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from zoneinfo import ZoneInfo

HOST = os.environ.get("ROUTER_HOST", "192.168.1.1")
STATE = os.path.expanduser(os.environ.get("MONITOR_STATE", "~/.local/state/router-monitor.json"))
TZ = ZoneInfo(os.environ.get("MONITOR_TZ", "UTC"))
_q = os.environ.get("QUIET_HOURS", "0-7")
QUIET = tuple(int(x) for x in _q.split("-")) if _q else None
WG_ACTIVE_S = 180      # handshake younger than this = session active (keepalive refreshes ~2 min)
UNREACH_MIN_S = 600    # only report outages longer than this
SSH = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
       "-o", "StrictHostKeyChecking=accept-new", "root@" + HOST]

REMOTE = r'''
echo "UPTIME $(cut -d. -f1 /proc/uptime)"
echo "NOW $(date +%s)"
[ -f /tmp/wan-events.log ] && sed 's/^/WAN /' /tmp/wan-events.log
for s in $(uci show network | grep "=wireguard_wg0" | cut -d= -f1); do
  echo "PEER $(uci -q get $s.public_key) $(uci -q get $s.description)"
done
wg show wg0 latest-handshakes 2>/dev/null | sed 's/^/HS /'
wg show wg0 endpoints 2>/dev/null | sed 's/^/EP /'
'''


def fmt_t(ts):
    return datetime.fromtimestamp(ts, TZ).strftime("%d/%m %H:%M")


def fmt_dur(s):
    s = int(s)
    if s < 60:
        return f"{s}s"
    if s < 3600:
        return f"{s // 60}m {s % 60}s"
    return f"{s // 3600}h {(s % 3600) // 60}m"


def load():
    try:
        with open(STATE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def save(st):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    tmp = STATE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(st, f, indent=1)
    os.replace(tmp, STATE)


def poll():
    r = subprocess.run(SSH + [REMOTE], capture_output=True, text=True, timeout=30)
    if r.returncode != 0:
        return None
    d = {"wan": [], "peers": {}, "hs": {}, "ep": {}}
    for line in r.stdout.splitlines():
        p = line.split()
        if not p:
            continue
        if p[0] == "UPTIME":
            d["uptime"] = int(p[1])
        elif p[0] == "NOW":
            d["now"] = int(p[1])
        elif p[0] == "WAN" and len(p) == 3:
            d["wan"].append((int(p[1]), p[2]))
        elif p[0] == "PEER" and len(p) >= 3:
            d["peers"][p[1]] = p[2]
        elif p[0] == "HS" and len(p) == 3:
            d["hs"][p[1]] = int(p[2])
        elif p[0] == "EP" and len(p) == 3:
            d["ep"][p[1]] = p[2]
    return d if "uptime" in d else None


def main():
    dry = "--dry-run" in sys.argv
    now = int(time.time())
    st = load()
    first = st is None
    st = st or {"queue": [], "wg_active": {}, "wan_seen": 0, "uptime": 0,
                "boot": 0, "unreach_since": None, "wan_down_at": None}
    events = []

    try:
        d = poll()
    except subprocess.TimeoutExpired:
        d = None

    if d is None:
        if st["unreach_since"] is None:
            st["unreach_since"] = now
    else:
        if st["unreach_since"] is not None:
            gap = now - st["unreach_since"]
            if gap >= UNREACH_MIN_S:
                events.append(f"Router was unreachable from {fmt_t(st['unreach_since'])} "
                              f"to {fmt_t(now)} ({fmt_dur(gap)}).")
            st["unreach_since"] = None

        boot = d["now"] - d["uptime"]
        if not first and d["uptime"] < st["uptime"]:
            events.append(f"Router rebooted at about {fmt_t(boot)}.")
            st["wan_seen"] = 0          # /tmp log is gone after a reboot
        st["uptime"], st["boot"] = d["uptime"], boot

        for ts, act in sorted(d["wan"]):
            if ts <= st["wan_seen"]:
                continue
            st["wan_seen"] = ts
            if first:
                continue
            if act == "ifdown":
                st["wan_down_at"] = ts
            elif act == "ifup":
                if st.get("wan_down_at"):
                    events.append(f"Internet was down from {fmt_t(st['wan_down_at'])} "
                                  f"to {fmt_t(ts)} ({fmt_dur(ts - st['wan_down_at'])}).")
                    st["wan_down_at"] = None
                elif ts - boot > 300:
                    events.append(f"Internet reconnected at {fmt_t(ts)}.")

        active = {}
        for pub, name in d["peers"].items():
            hs = d["hs"].get(pub, 0)
            is_active = hs > 0 and d["now"] - hs < WG_ACTIVE_S
            active[name] = is_active
            if is_active and not st["wg_active"].get(name, False) and not first:
                ep = d["ep"].get(pub, "?").rsplit(":", 1)[0]
                events.append(f"WireGuard: '{name}' connected at {fmt_t(hs)} from {ep}.")
        st["wg_active"] = active

    hour = datetime.now(TZ).hour
    quiet = QUIET is not None and QUIET[0] <= hour < QUIET[1]
    st["queue"].extend(events)
    out = ""
    if st["queue"] and not quiet:
        out = "Home router:\n" + "\n".join(st["queue"])
        st["queue"] = []

    if dry:
        print(out or f"(no output; queued={len(st['queue'])}, first={first}, reachable={d is not None})")
        return
    save(st)
    if out:
        print(out)


if __name__ == "__main__":
    main()
