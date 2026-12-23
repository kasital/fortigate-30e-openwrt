# Install OpenWrt on a FortiGate 30E

Time: about an hour the first time. You need physical access, a console cable and a
Linux PC with a free Ethernet port (a USB NIC is fine).

The Fortinet boot loader is never modified, so its TFTP recovery stays available
afterwards. That is your way back to FortiOS (see [faq.md](faq.md#rollback-to-fortios)).

## 0. What you need

- Cisco-style RJ45 console cable + USB serial adapter (FTDI works well)
- `picocom` (or minicom/screen), `dnsmasq`, OpenSSH on the PC
- Two images from `https://downloads.openwrt.org/releases/<version>/targets/mvebu/cortexa9/`:
  - `openwrt-<version>-mvebu-cortexa9-fortinet_fg-30e-initramfs-kernel.bin`
  - `openwrt-<version>-mvebu-cortexa9-fortinet_fg-30e-squashfs-sysupgrade.bin`
  - plus `sha256sums`
- Optional: your FortiOS config export, and a FortiOS image for the 30E from
  support.fortinet.com if you have an account

Work inside a clone of this repo so the scripts are at hand:

```bash
git clone https://github.com/kasital/fortigate-30e-openwrt.git && cd fortigate-30e-openwrt
mkdir -p tftp
V=25.12.6; B=https://downloads.openwrt.org/releases/$V/targets/mvebu/cortexa9
curl -fLO $B/sha256sums
curl -fLO $B/openwrt-$V-mvebu-cortexa9-fortinet_fg-30e-initramfs-kernel.bin
curl -fLO $B/openwrt-$V-mvebu-cortexa9-fortinet_fg-30e-squashfs-sysupgrade.bin
sha256sum -c sha256sums --ignore-missing      # both must say OK
cp openwrt-$V-*-initramfs-kernel.bin tftp/image.out
```

## 1. Console and boot menu

```bash
sudo picocom -b 9600 /dev/ttyUSB0      # Ctrl+A Ctrl+X to quit
```

Power on and press any key at `Please wait for OS to boot, or press any key to display
configuration menu`. If the output is garbage, try `-b 115200`, then set 9600 via
**[I] → [S]** as the OpenWrt commit suggests.

Press **[R] Review TFTP parameters** and write down the values. Factory defaults:

| Parameter | Default |
|---|---|
| Image download port | WAN |
| Local (FortiGate) IP | 192.168.1.188 |
| TFTP server IP | 192.168.1.168 |
| File name | image.out |

A previous owner may have changed them; use whatever [R] shows.

> **Never press [F]** (format boot device).
> **The menu times out after 60 seconds** and boots FortiOS. Get the cable and TFTP
> server ready first, then reboot into the menu and go straight to [T].

## 2. TFTP server on the PC

Cable the PC to the **image download port** (WAN by default), then:

```bash
cd fortigate-30e-openwrt      # repo root
./scripts/bench/tftp-up.sh -i <your-nic>          # dry run: shows what it will do
./scripts/bench/tftp-up.sh -i <your-nic> --run    # asks for sudo, stays in the foreground
```

It adds a temporary NetworkManager profile with 192.168.1.168/24 (never the default
route), opens UDP 69 on that NIC only if ufw is active, and runs a TFTP-only dnsmasq.

## 3. Boot OpenWrt from RAM

In the boot menu press **[T]**. Expect `Image Received. Checking image... OK`, then:

```
Save as Default firmware/Backup firmware/Run image without saving:[D/B/R]?
```

Press **R**. That boots OpenWrt from RAM and writes nothing to flash.

When it settles, move the cable from WAN to **port 1**. OpenWrt's LAN is
`192.168.1.1/24` with no root password yet. Stop the TFTP server with Ctrl+C (don't
run `--down` yet; you still need the PC's address on that NIC).

## 4. Back up the whole flash

This is the only copy of the original FortiOS you'll ever have. Do not skip it.

```bash
./scripts/bench/mtd-backup.sh -h 192.168.1.1 -o ./backup
```

It pulls all 12 MTD partitions (u-boot, firmware-info, dtb, u-boot-env, board-info,
kernel, rootfs, kn2, rfs2, part1, part2, config) and compares a sha256 computed on the
device with the local copy. Then copy `./backup` somewhere other than this PC.

The dump includes `board-info` (MAC addresses) and FortiOS `config`, which may hold old
secrets. Keep it private.

## 5. Flash

```bash
F=openwrt-25.12.6-mvebu-cortexa9-fortinet_fg-30e-squashfs-sysupgrade.bin
scp -O $F root@192.168.1.1:/tmp/          # -O: dropbear has no sftp
ssh root@192.168.1.1 "sha256sum /tmp/$F; sysupgrade -T /tmp/$F && echo TEST_OK"
ssh root@192.168.1.1 "sysupgrade -n /tmp/$F"
```

The last command ends with `Command failed: ubus call system sysupgrade ... (Connection
failed)`. That is normal: stage 2 kills all sessions. Watch the console, wait about
200 seconds, and **do not cut power**.

### If it boots FortiOS afterwards

The 30E has two firmware slots. OpenWrt may land in one slot while the boot loader
defaults to the other (it happened on my unit: `Image Index: 0` written, FortiOS booted).
Power-cycle, open the boot menu and press **[B] Boot with backup firmware and set as
default**.

## 6. First boot

Check you're running from flash, not RAM:

```bash
ssh root@192.168.1.1 'cat /etc/openwrt_release; mount | grep -E "squashfs|jffs2"; df -h /overlay'
```

You should see squashfs on `/rom`, jffs2 on `/overlay` and about 21 MB free.

Then, on the console:

```sh
passwd
```

And from the PC, install your SSH key (dropbear reads `/etc/dropbear/authorized_keys`,
so `ssh-copy-id` puts it in the wrong place):

```bash
ssh root@192.168.1.1 "cat >> /etc/dropbear/authorized_keys && chmod 600 /etc/dropbear/authorized_keys" < ~/.ssh/id_ed25519.pub
```

Clean up the bench: `./scripts/bench/tftp-up.sh -i <your-nic> --down`.

## 7. Optional: Argon theme

Argon needs packages from the OpenWrt repo, so give the router internet first (WAN to
an upstream router is enough). OpenWrt 25.12 uses `apk`, not `opkg`.

```sh
apk update
cd /tmp
wget https://github.com/jerrykuku/luci-theme-argon/releases/download/v3.2.3/luci-theme-argon-3.2.3-r1.apk
wget https://github.com/jerrykuku/luci-theme-argon/releases/download/v3.2.3/luci-app-argon-config-3.2.3-r1.apk
apk add --allow-untrusted ./luci-theme-argon-3.2.3-r1.apk ./luci-app-argon-config-3.2.3-r1.apk
uci set luci.main.mediaurlbase=/luci-static/argon && uci commit luci
```

Argon is unsigned third-party code; take it from the GitHub releases page only. If a
LuCI upgrade breaks it, switch back to Bootstrap under System → System → Language and Style.

Next: [hardening.md](hardening.md).
