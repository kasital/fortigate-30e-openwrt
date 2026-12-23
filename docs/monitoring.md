# Backups, alerts and upgrades

The router stays small and dumb; a Linux box on the LAN does the watching. Everything
here runs as an ordinary user with key-based SSH to the router.

## Nightly config backup

```bash
install -m 755 scripts/host/openwrt-config-backup ~/.local/bin/
openwrt-config-backup --dry-run -h LAN_IP                 # checks SSH
mkdir -p ~/.config/systemd/user
cp scripts/host/systemd/openwrt-config-backup.{service,timer} ~/.config/systemd/user/
# edit the service's ExecStart if your router isn't 192.168.1.1
systemctl --user daemon-reload
systemctl --user enable --now openwrt-config-backup.timer
loginctl enable-linger "$USER"      # run even when you're not logged in
systemctl --user start openwrt-config-backup.service && ls -l ~/openwrt-backups/
```

The script keeps the newest 14 archives and refuses to keep a broken or empty one.
Archives contain the PPPoE password and WireGuard private keys, so they're written
mode 600. Copy them off-site the same way you'd treat any secret.

Anything you add outside `/etc/config` (scripts, lists, hotplug hooks) must be listed in
`/etc/sysupgrade.conf`, or neither backups nor upgrades will keep it.

Restore:

```bash
scp -O openwrt-config-<date>.tar.gz root@LAN_IP:/tmp/
ssh root@LAN_IP 'sysupgrade -r /tmp/openwrt-config-<date>.tar.gz && reboot'
```

## Alerts

`scripts/host/router-monitor.py` polls the router over SSH and prints a line only when
something happened:

- the internet was down (start, end, duration)
- the router rebooted
- the router was unreachable from the monitoring host for more than 10 minutes
- a WireGuard peer started a new session, with its source IP (an unknown one means a leaked key)

A WAN-down alert can't go out while the WAN is down, so the router logs every up/down
with a timestamp and the monitor reports the outage once the line is back. Install the
hook on the router:

```bash
scp -O scripts/router/99-wan-events root@LAN_IP:/etc/hotplug.d/iface/99-wan-events
ssh root@LAN_IP 'chmod +x /etc/hotplug.d/iface/99-wan-events; echo /etc/hotplug.d/iface/99-wan-events >> /etc/sysupgrade.conf'
```

Run the monitor every 5 minutes and send whatever it prints to your notifier. Example
with cron and ntfy (`ifne` is in moreutils):

```cron
*/5 * * * * ROUTER_HOST=192.168.1.1 MONITOR_TZ=Asia/Jerusalem /path/router-monitor.py | ifne curl -s -d @- https://ntfy.sh/<your-topic>
```

Settings are environment variables: `ROUTER_HOST`, `MONITOR_TZ`, `QUIET_HOURS` (default
`0-7`; events are held and sent after quiet hours; empty disables), `MONITOR_STATE`.
The first run only records a baseline. `--dry-run` shows what would be sent without
saving state.

## Per-device traffic

```sh
apk add nlbwmon luci-app-nlbwmon
mkdir -p /etc/nlbwmon
uci set nlbwmon.@nlbwmon[0].database_directory='/etc/nlbwmon'   # default /var/lib is RAM
uci commit nlbwmon && /etc/init.d/nlbwmon enable && /etc/init.d/nlbwmon restart
echo /etc/nlbwmon/ >> /etc/sysupgrade.conf
```

LuCI → Services → Bandwidth Monitor. The default 24 h commit interval keeps flash writes low.

## Upgrades

- `scripts/host/openwrt-update-check.py`, run weekly, prints a notice once per new
  release on your branch.
- Upgrade the **whole image**, never individual packages with `apk upgrade`.
- Use `owut` (CLI) or LuCI → System → Attended Sysupgrade. Both build an image on the
  official server that includes your installed packages, which matters: without
  https-dns-proxy in the new image, dnsmasq would forward to a dead `127.0.0.1#5053`
  and DNS for the whole house would break.
- Third-party packages such as Argon aren't on the build server. Remove them from the
  build and add their dependencies, then reinstall them afterwards:

```sh
owut check
owut download -r luci-theme-argon,luci-app-argon-config -a flock,coreutils-timeout,wget-ssl
owut verify
owut install            # flashes and reboots, ~4-5 minutes offline
```

- Right after a release, the build server can lag behind the package repo and fail
  with `Impossible package selection: luci version not as requested`. Wait a day and retry.
- Take a config backup first and keep the console cable nearby in case the dual-slot
  boot issue shows up again ([B] in the boot menu).
