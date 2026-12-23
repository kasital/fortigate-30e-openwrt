# Harden OpenWrt as a home firewall

Assumes a fresh install from [install.md](install.md), SSH key login working, and
OpenWrt 25.12+ (`apk`). Run the `uci` blocks on the router over SSH.

**Before every step take a config snapshot**, so any step can be undone:

```sh
sysupgrade -b /root/pre-<step>.tar.gz          # undo: sysupgrade -r /root/pre-<step>.tar.gz && reboot
```

Placeholders used below: `LAN_IP` (e.g. `192.168.1.1`), `WG_PORT` (a random high port),
`UPLOAD_KBIT` (about 90% of your upload speed).

> **Restarting the network over SSH:** commit first, then restart in a separate command.
> If you background a `uci set ... && uci commit && restart &` chain, the SSH hang-up
> kills it before the commit and you lose the change.
> ```sh
> uci commit network
> (sleep 2; /etc/init.d/network restart) </dev/null >/dev/null 2>&1 &
> ```

## 1. WAN and LAN

**PPPoE:** set the username and password in LuCI (Network → Interfaces → wan → Protocol
PPPoE). Typing them in the browser keeps them out of shell history and scripts. If your
ISP needs a VLAN tag, create an 802.1q device on `wan` first.

**LAN subnet:** if you're replacing an existing router, give OpenWrt the old gateway's
address so clients with static settings keep working:

```sh
uci set network.lan.ipaddr='LAN_IP/24'
uci commit network
```

**IPv6:** run `wan6` over the PPPoE session. If your ISP gives no IPv6 at all, turn it off:

```sh
uci set network.wan6.device='@wan'
uci set network.wan6.auto='0'        # only if the ISP has no IPv6
uci commit network
```

Restart the network (see the note above) and reconnect to the new LAN address.

## 2. Performance

```sh
uci set firewall.@defaults[0].flow_offloading='1'
uci commit firewall && /etc/init.d/firewall restart
```

## 3. SQM (bufferbloat)

The Armada 385 can't run `cake` anywhere near a gigabit, so shape **upload only** on a
fast line. On a slow line (under about 300 Mbit down) you can shape both directions.

```sh
apk add sqm-scripts luci-app-sqm
uci rename sqm.eth1=wan
uci set sqm.wan.interface='wan'
uci set sqm.wan.download='0'               # 0 = don't shape download
uci set sqm.wan.upload='UPLOAD_KBIT'       # e.g. 225000 for a 250 Mbit upload
uci set sqm.wan.linklayer='ethernet'
uci set sqm.wan.overhead='44'
uci set sqm.wan.enabled='1'
uci commit sqm && /etc/init.d/sqm enable && /etc/init.d/sqm restart
tc qdisc show dev wan | head -1            # expect: qdisc cake ... bandwidth ...
```

Test at https://www.waveform.com/tools/bufferbloat from a LAN client.

## 4. Adblock

```sh
apk add adblock luci-app-adblock
# defaults: adguard, adguard_tracking, certpl. Add security lists:
uci add_list adblock.global.adb_feed='phishing_army'
uci add_list adblock.global.adb_feed='hagezi'
uci add_list adblock.global.adb_hag_feed='threat-intelligence.medium'
uci commit adblock && /etc/init.d/adblock enable && /etc/init.d/adblock restart
/etc/init.d/adblock status
```

Hagezi variants are listed in `/etc/adblock/adblock.categories`. Skip big overlapping
general lists (oisd_big, stevenblack); they mostly add false positives.

## 5. Management lockdown

Only after you've confirmed key login works (the console is your fallback):

```sh
uci set dropbear.@dropbear[0].PasswordAuth='off'
uci set dropbear.@dropbear[0].RootPasswordAuth='off'
uci set dropbear.@dropbear[0].Interface='lan'
uci commit dropbear && /etc/init.d/dropbear restart

apk add luci-ssl
uci set uhttpd.main.redirect_https='1'
uci -q delete uhttpd.main.listen_http; uci -q delete uhttpd.main.listen_https
uci add_list uhttpd.main.listen_http='LAN_IP:80'
uci add_list uhttpd.main.listen_https='LAN_IP:443'
uci commit uhttpd && /etc/init.d/uhttpd restart
```

Binding to the LAN address still works over WireGuard, because WireGuard clients are
routed into the LAN.

## 6. Encrypted DNS + forced DNS

```sh
apk add https-dns-proxy luci-app-https-dns-proxy
while uci -q delete https-dns-proxy.@https-dns-proxy[0]; do :; done
s=$(uci add https-dns-proxy https-dns-proxy)
uci set https-dns-proxy.$s.resolver_url='https://dns.quad9.net/dns-query'
uci set https-dns-proxy.$s.bootstrap_dns='9.9.9.9,149.112.112.112'
uci set https-dns-proxy.$s.listen_addr='127.0.0.1'; uci set https-dns-proxy.$s.listen_port='5053'
s=$(uci add https-dns-proxy https-dns-proxy)
uci set https-dns-proxy.$s.resolver_url='https://cloudflare-dns.com/dns-query'
uci set https-dns-proxy.$s.bootstrap_dns='1.1.1.1,1.0.0.1'
uci set https-dns-proxy.$s.listen_addr='127.0.0.1'; uci set https-dns-proxy.$s.listen_port='5054'
uci commit https-dns-proxy

# Every LAN DNS query goes to the router, whatever the client has configured
uci set firewall.dns_redir=redirect
uci set firewall.dns_redir.name='Force-DNS-to-router'
uci set firewall.dns_redir.src='lan'
uci set firewall.dns_redir.src_dport='53'
uci set firewall.dns_redir.proto='tcp udp'
uci set firewall.dns_redir.target='DNAT'
uci set firewall.dns_redir.family='ipv4'
# Block DNS-over-TLS so devices can't bypass it
uci set firewall.dot_block=rule
uci set firewall.dot_block.name='Block-DoT'
uci set firewall.dot_block.src='lan'; uci set firewall.dot_block.dest='wan'
uci set firewall.dot_block.dest_port='853'; uci set firewall.dot_block.proto='tcp udp'
uci set firewall.dot_block.target='REJECT'
uci commit firewall

/etc/init.d/https-dns-proxy enable; /etc/init.d/https-dns-proxy restart
/etc/init.d/dnsmasq restart; /etc/init.d/firewall restart
```

https-dns-proxy points dnsmasq at itself and adds canary domains that tell Firefox to
stop using its own DoH and turn off iCloud Private Relay. That's intended (both bypass
your DNS filtering), but tell the people in your house.

## 7. banIP

```sh
apk add banip luci-app-banip
uci -q delete banip.global.ban_feed
for f in firehol1 cinsscore dshield debl spamhaus feodo doh; do uci add_list banip.global.ban_feed=$f; done
uci set banip.global.ban_enabled='1'
uci commit banip && /etc/init.d/banip enable && /etc/init.d/banip restart
/etc/init.d/banip status
```

`threatfox` and `urlhaus` need a free abuse.ch auth key; without one banIP skips them.
The `doh` feed blocks public DoH servers for LAN clients only; the router's own
https-dns-proxy keeps working.

## 8. WireGuard

```sh
apk add wireguard-tools luci-proto-wireguard qrencode
/etc/init.d/network restart      # needed once, or wg0 stays "proto none / NO_DEVICE"

umask 077; mkdir -p /etc/wireguard/peers; cd /etc/wireguard
wg genkey | tee server.key | wg pubkey > server.pub
uci set network.wg0=interface
uci set network.wg0.proto='wireguard'
uci set network.wg0.private_key="$(cat server.key)"
uci set network.wg0.listen_port='WG_PORT'       # e.g. from: shuf -i 40000-60000 -n1
uci add_list network.wg0.addresses='10.66.66.1/24'

n=2
for p in phone laptop; do
  wg genkey | tee peers/$p.key | wg pubkey > peers/$p.pub; wg genpsk > peers/$p.psk
  uci set network.wgpeer_$p=wireguard_wg0
  uci set network.wgpeer_$p.description="$p"
  uci set network.wgpeer_$p.public_key="$(cat peers/$p.pub)"
  uci set network.wgpeer_$p.preshared_key="$(cat peers/$p.psk)"
  uci add_list network.wgpeer_$p.allowed_ips="10.66.66.$n/32"
  uci set network.wgpeer_$p.persistent_keepalive='25'
  n=$((n+1))
done
uci commit network

# wg0 in the lan zone = full home access for your own devices
lanzone=$(uci show firewall | grep "name='lan'" | cut -d. -f2)
uci add_list firewall.$lanzone.network='wg0'
uci set firewall.wg_in=rule
uci set firewall.wg_in.name='Allow-WireGuard'
uci set firewall.wg_in.src='wan'
uci set firewall.wg_in.proto='udp'
uci set firewall.wg_in.dest_port='WG_PORT'
uci set firewall.wg_in.target='ACCEPT'
uci commit firewall
```

Restart the network, then build client configs from
[examples/wg-client.conf.example](../examples/wg-client.conf.example) using the keys in
`/etc/wireguard/peers/`. For a phone: `qrencode -t ansiutf8 < phone.conf`.

Test from the phone on **mobile data with Wi-Fi off**, then check on the router:
`wg show wg0 latest-handshakes`.

If you have no static IP, add DDNS (`luci-app-ddns`) and use the hostname as the endpoint.
Behind CGNAT, inbound WireGuard won't work at all; ask the ISP for a public IP.

## 9. Geo-allowlist for WireGuard

Accept the WireGuard port only from your own country. It cuts nearly all scanning, at
the cost of not working from abroad until you toggle it off.

```sh
# on the router
wget -O /usr/bin/geo-allowlist-update https://raw.githubusercontent.com/kasital/fortigate-30e-openwrt/main/scripts/router/geo-allowlist-update
chmod +x /usr/bin/geo-allowlist-update
geo-allowlist-update il --no-reload       # ISO country code; writes /etc/geo/il.v4
wc -l /etc/geo/il.v4
```

**Before applying, check your devices' current addresses are inside the list**
(`wg show wg0 endpoints`), or you'll lock yourself out of the VPN.

```sh
uci set firewall.geo_allow=ipset
uci set firewall.geo_allow.name='geo_allow'
uci set firewall.geo_allow.family='ipv4'
uci add_list firewall.geo_allow.match='src_net'
uci set firewall.geo_allow.loadfile='/etc/geo/il.v4'
uci set firewall.wg_in.ipset='geo_allow'
uci set firewall.wg_in.family='ipv4'
uci commit firewall && /etc/init.d/firewall restart

echo "30 4 * * 0 /usr/bin/geo-allowlist-update il" >> /etc/crontabs/root
/etc/init.d/cron enable && /etc/init.d/cron restart
printf '%s\n' /usr/bin/geo-allowlist-update /etc/geo/ >> /etc/sysupgrade.conf
```

Travelling:

```sh
uci del_list firewall.wg_in.ipset=geo_allow; uci commit firewall; fw4 reload   # open to all
uci set firewall.wg_in.ipset=geo_allow; uci commit firewall; fw4 reload        # back to allowlist
```

## 10. Close the WAN

OpenWrt ships nine `src=wan` accept rules for generic ISPs: DHCP renew, ping, IGMP,
DHCPv6, MLD, two ICMPv6 rules and IPsec ESP/ISAKMP. On PPPoE without IPv6 you need none
of them. Disable them rather than deleting them, so you can switch them back on:

```sh
for n in Allow-DHCP-Renew Allow-Ping Allow-IGMP Allow-DHCPv6 Allow-MLD \
         Allow-ICMPv6-Input Allow-ICMPv6-Forward Allow-IPSec-ESP Allow-ISAKMP; do
  for s in $(uci show firewall | grep -E "\.name='$n'$" | cut -d. -f1-2); do uci set $s.enabled='0'; done
done
uci commit firewall
# Don't let dnsmasq listen on the public address at all
uci add_list dhcp.@dnsmasq[0].notinterface='pppoe-wan'
uci add_list dhcp.@dnsmasq[0].notinterface='wan'
uci commit dhcp
/etc/init.d/firewall restart; /etc/init.d/dnsmasq restart
```

If your ISP later enables IPv6, turn `wan6` back on and re-enable the DHCPv6, ICMPv6 and
MLD rules, or IPv6 won't work. If you're on DHCP WAN (not PPPoE), keep Allow-DHCP-Renew.

## Verify everything

On the router:

```sh
nft list chain inet fw4 input_wan      # only the WireGuard accept + "jump reject_from_wan"
nft list chain inet fw4 forward_wan    # "jump drop_to_wan"
netstat -tuln | grep -v 127.0.0.1      # nothing bound to the public IP except the WG port
```

From a LAN client:

```bash
dig @8.8.8.8 doubleclick.net           # NXDOMAIN: the redirect and adblock both work
timeout 5 bash -c '</dev/tcp/1.1.1.1/853' || echo "DoT blocked"
timeout 5 bash -c '</dev/tcp/9.9.9.9/443' || echo "public DoH blocked (banIP doh feed)"
```

From outside (phone on mobile data): the WireGuard tunnel connects and LuCI loads
through it. A port scan of your public IP should show nothing open.

Next: [monitoring.md](monitoring.md).
