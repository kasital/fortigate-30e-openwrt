# FAQ and pitfalls

## Other FortiGate models

| Model | CPU | Verdict |
|---|---|---|
| 30E, FortiWiFi 30E | Armada 385 (ARM) | OpenWrt, official, this repo |
| 50E / 51E / 52E | Armada 385 (ARM) | OpenWrt, official, same boot-loader procedure; WAN1/WAN2 are separate PHYs, port names differ |
| 30D / 60D / 60E / 100E | Fortinet SoC (ARM) | Not supported by OpenWrt, no pfSense/OPNsense |
| 400E / 500E / 600E | Intel Core i5/i7 (x86) | x86, but every data port sits behind the NP6 ASIC, which has no FreeBSD/Linux driver. At best MGMT + HA work, i.e. a 2-port router-on-a-stick. Keep FortiOS |
| Old x86 units (100D, 200B, 300C class) | x86 | Community reports of pfSense/OPNsense; check storage and BIOS access per unit |

Don't infer the architecture from the model number. Check the OpenWrt Table of Hardware
and, on FortiOS, `get hardware status`.

## Why not pfSense or OPNsense on the 30E?

Both are amd64-only. Porting them would mean a FreeBSD port to a board with no device
tree, a boot loader that only loads Fortinet images, and drivers for the switch and
flash. Weeks of kernel work for a slow result. If you want OPNsense, a fanless N100 box
with Intel i226 NICs is cheap and much faster.

## Should I add an IPS (Snort/Suricata)?

Not on this box. `snort3` is packaged for it, but inline inspection on two Cortex-A9
cores would cut throughput to a fraction of a gigabit, and 1 GB of RAM can't hold a
full rule set. With the WAN closed, inbound there's nothing for it to protect; outbound,
banIP and the adblock threat lists already block known C2 and phishing destinations
cheaply. If you want a real IPS, run Suricata on an x86 OPNsense box.

## Pitfalls I hit

- **60-second boot menu timeout.** Have the TFTP server running before you reboot into the menu.
- **`sysupgrade -n` "fails"** with `Command failed: ubus call system sysupgrade ... (Connection failed)`. That's normal. Watch the console.
- **Booted FortiOS after flashing:** the dual-slot issue. Boot menu → [B].
- **Only ~21 MB writable.** The 128 MiB flash is split into fixed partitions. Plan packages accordingly.
- **LuCI answers HTTP 403 to `curl /cgi-bin/luci/`.** That's the login page, not an error.
- **Argon install fails offline.** It needs `flock`, `coreutils-timeout` and `wget-ssl` from the repo. Don't switch the theme until the install succeeds.
- **WireGuard interface stays down after install** (`NO_DEVICE`). Restart netifd once after installing `luci-proto-wireguard`.
- **No `stty` on OpenWrt.** Read secrets in scripts with BusyBox ash `read -rs`.
- **Backgrounded uci chains over SSH** get killed by the hang-up before `uci commit`. Commit first, restart separately.
- **Default WAN accept rules.** Easy to miss in a hardening pass. Always check `nft list chain inet fw4 input_wan`.
- **`owut` build fails right after a new release** (`luci version not as requested`). The build server is lagging; retry later.

## Rollback to FortiOS

The boot loader is never touched, so:

1. Get a FortiOS image for the 30E (`FGT_30E-v6-*.out`) from support.fortinet.com.
2. Rename it to `image.out`, put it in the TFTP root, run `scripts/bench/tftp-up.sh`.
3. Boot menu → [T] → **D** (save as default).

The MTD dump from the install guide is the last-resort reference if something goes
badly wrong (it contains the original u-boot, board-info and both FortiOS slots).

## Is it safe to put the dumps or backups on GitHub?

No. The MTD dump contains board-specific data and the old FortiOS config. OpenWrt config
backups contain your PPPoE credentials and WireGuard private keys. `.gitignore` in this
repo excludes the usual file names, but check before you push anything.
