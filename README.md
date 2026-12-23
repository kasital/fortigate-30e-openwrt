# FortiGate 30E → OpenWrt home firewall

Turn a retired **FortiGate 30E** (no FortiCare, stuck on old FortiOS) into a hardened
**OpenWrt** home router/firewall: PPPoE, SQM, DNS adblock, encrypted DNS, banIP threat
feeds, WireGuard with a geo-allowlist, a closed WAN, nightly config backups and
outage/VPN alerts.

Everything here was done on a real unit and is written down with the commands that
actually worked, including the ones that didn't work the first time.

> **Disclaimer:** reflashing replaces the vendor firmware. You do this at your own risk.
> Read the whole install guide before you start, and back up the flash (the guide shows how).

## Can I run pfSense / OPNsense on it instead?

No. The FG-30E is ARM (Marvell Armada 385), and pfSense CE / OPNsense only ship for
amd64. OpenWrt has official support for the FG-30E since release 24.10, which is why
this repo uses it. See [docs/faq.md](docs/faq.md) for other models (50E, 600E, ...).

## Hardware

| | FortiGate 30E |
|---|---|
| SoC | Marvell Armada 385 (88F6820), 2× Cortex-A9 @ 1.33 GHz |
| RAM | 1 GiB |
| Flash | 128 MiB SPI-NOR (~21 MB writable overlay after install) |
| Ports | 5× GbE on a Marvell 88E6176 switch (DSA: `wan`, `lan1`-`lan4`) |
| Console | RJ45, Cisco pinout, 9600 8N1 |
| OpenWrt target | `mvebu/cortexa9`, profile `fortinet_fg-30e` |

## What you end up with

| Area | Setup |
|---|---|
| WAN | PPPoE (or DHCP). Inbound: **only** the WireGuard port, from allowed countries. Everything else rejected, ping included |
| Throughput | Software flow offloading; NAT close to 1 Gbit |
| Bufferbloat | SQM `cake` on upload (download left unshaped: this CPU can't run cake at gigabit) |
| DNS | DoH upstream (Quad9 + Cloudflare), all LAN port-53 traffic redirected to the router, DoT blocked |
| Adblock | AdGuard + tracking + phishing lists + Hagezi Threat Intelligence (~350K domains) |
| banIP | Inbound threat lists (FireHOL, DShield, CINS, Spamhaus...) + outbound C2/DoH blocking |
| VPN | WireGuard on a random high port, split tunnel, geo-allowlisted |
| Management | SSH key-only, LuCI over HTTPS, both bound to the LAN only. Argon theme |
| Ops | Nightly config backup to a LAN host, WAN-outage / reboot / new-VPN-session alerts, weekly update check |

## Guides

1. [docs/install.md](docs/install.md): serial console, TFTP, boot from RAM, full flash backup, flash, first boot
2. [docs/hardening.md](docs/hardening.md): PPPoE cutover, SQM, DNS, adblock, banIP, WireGuard, geo-allowlist, WAN lockdown
3. [docs/monitoring.md](docs/monitoring.md): config backups, alerts, bandwidth stats, upgrades
4. [docs/faq.md](docs/faq.md): other models, IPS, pitfalls, rollback to FortiOS

## Repo layout

```
scripts/bench/tftp-up.sh            temporary TFTP server for the boot loader (dry-run by default)
scripts/bench/mtd-backup.sh         dump + verify every flash partition before flashing
scripts/router/geo-allowlist-update country prefix list for the WireGuard allowlist (runs on the router)
scripts/router/99-wan-events        hotplug hook that logs WAN up/down (runs on the router)
scripts/host/openwrt-config-backup  nightly config backup with retention (runs on a LAN host)
scripts/host/router-monitor.py      outage / reboot / VPN-session alerts, prints only on events
scripts/host/openwrt-update-check.py weekly "new OpenWrt release" notice
scripts/host/systemd/               user units for the backup timer
examples/wg-client.conf.example     WireGuard client template
```

## Tested with

- FortiGate 30E, OpenWrt 25.12.6 (`apk` package manager), Israeli fiber with PPPoE
- Host side: Linux with NetworkManager, `dnsmasq`, `picocom`, OpenSSH

The 50E/51E/52E and FortiWiFi 30E are supported by OpenWrt with the same boot-loader
procedure, but port names and image file names differ. Check the OpenWrt Table of
Hardware for your model.

## Credits

OpenWrt support for the FortiGate 30E/50E was written by INAGAKI Hiroshi; the install
procedure follows the OpenWrt commit and wiki. Argon theme by jerrykuku. banIP, adblock
and https-dns-proxy by their OpenWrt package maintainers.

## License

MIT, see [LICENSE](LICENSE).
