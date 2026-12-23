#!/usr/bin/env python3
"""Weekly OpenWrt release check. Prints a notice when a newer release exists on
the router's branch (or a new stable branch appears); silent otherwise.
Each version is reported once.

Config via environment: ROUTER_HOST (192.168.1.1),
UPDATE_STATE (~/.local/state/openwrt-update-check.json).
Usage: openwrt-update-check.py [--dry-run]
"""
import json
import os
import subprocess
import sys
import urllib.request

HOST = os.environ.get("ROUTER_HOST", "192.168.1.1")
STATE = os.path.expanduser(os.environ.get("UPDATE_STATE", "~/.local/state/openwrt-update-check.json"))
SSH = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
       "-o", "StrictHostKeyChecking=accept-new", "root@" + HOST]


def vkey(v):
    """'25.12.7' -> (25, 12, 7, inf); release candidates sort before the final."""
    base, _, rc = v.partition("-rc")
    return tuple(int(x) for x in base.split(".")) + ((int(rc),) if rc else (10**6,))


def main():
    dry = "--dry-run" in sys.argv
    r = subprocess.run(SSH + [". /etc/openwrt_release; echo $DISTRIB_RELEASE"],
                       capture_output=True, text=True, timeout=30)
    cur = r.stdout.strip()
    if r.returncode != 0 or not cur:
        print("OpenWrt update check: couldn't read the router's version over SSH.")
        return
    with urllib.request.urlopen("https://downloads.openwrt.org/.versions.json", timeout=30) as f:
        vj = json.load(f)
    finals = [v for v in vj["versions_list"] if "-rc" not in v]
    branch = cur.rsplit(".", 1)[0]
    latest = max((v for v in finals if v.startswith(branch + ".")), key=vkey, default=cur)
    stable = vj.get("stable_version", cur)

    try:
        with open(STATE) as f:
            st = json.load(f)
    except (OSError, ValueError):
        st = {"reported": []}

    msgs = []
    if vkey(latest) > vkey(cur) and latest not in st["reported"]:
        msgs.append(f"OpenWrt {latest} is out (router runs {cur}). Upgrade the whole image "
                    f"(owut / LuCI Attended Sysupgrade), not `apk upgrade`. Back up the config first.")
        st["reported"].append(latest)
    if stable.rsplit(".", 1)[0] != branch and vkey(stable) > vkey(cur) and stable not in st["reported"]:
        msgs.append(f"New OpenWrt stable branch {stable}. Read the release notes before a major upgrade.")
        st["reported"].append(stable)

    if dry:
        print("\n".join(msgs) or f"(nothing new; router {cur}, branch latest {latest}, stable {stable})")
        return
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE, "w") as f:
        json.dump(st, f)
    if msgs:
        print("\n".join(msgs))


if __name__ == "__main__":
    main()
