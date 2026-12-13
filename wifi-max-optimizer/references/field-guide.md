# Home Wi-Fi field guide

Work at the affected computer, in the spot where the symptom occurs. Record the room, time, symptom, power state, active VPN/proxy, Wi-Fi band, channel and connected access point. Keep raw command output on the device. Use labels such as “office”, “AP A” and “gateway” in the report. Keep the mapping of BSSIDs to AP labels private and consistent across runs. If the OS masks an identifier, record “unavailable”. A nearby-network scan can interrupt radio traffic. Finish any scan before measuring idle latency.

## Windows

Use PowerShell on the affected Windows client. Run the first line, then set the alias to the connected Wi-Fi interface name shown there. SSID, BSSID and IP information may be visible locally.

```powershell
netsh wlan show interfaces
$wifiAlias = 'Wi-Fi'
$wifiConfig = Get-NetIPConfiguration -InterfaceAlias $wifiAlias
$wifiConfig | Select-Object InterfaceAlias, InterfaceIndex
$gateways = @($wifiConfig.IPv4DefaultGateway | Select-Object -ExpandProperty NextHop)
$target = '1.1.1.1'
Find-NetRoute -RemoteIPAddress $target | Select-Object InterfaceAlias, InterfaceIndex
```

Replace the public target with a known reachable, locally relevant endpoint when appropriate. Confirm exactly one Wi-Fi gateway was found and the route to it uses the associated adapter. Then collect local and public samples in sequence.

```powershell
if ($gateways.Count -eq 1) {
    $gateway = $gateways[0]
    Find-NetRoute -RemoteIPAddress $gateway | Select-Object InterfaceAlias, InterfaceIndex
}
```

With the gateway and route verified, run `ping.exe -4 -n 30 -w 1000 $gateway` and then `ping.exe -4 -n 30 -w 1000 $target`. For zero or multiple candidate gateways, use the Wi-Fi adapter's connection details to identify the correct next hop, or mark that leg unavailable. To check the resolver for a public service affected by the symptom, use `Resolve-DnsName example.com -Type A -DnsOnly -ErrorAction Stop` with the service's public hostname. Repeat with `-Type AAAA` when IPv6 is relevant. Qualify DNS timings as cache-affected unless cache behavior was controlled. [Wireless interface](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/netsh-wlan) · [IP configuration](https://learn.microsoft.com/en-us/powershell/module/nettcpip/get-netipconfiguration) · [Route selection](https://learn.microsoft.com/en-us/powershell/module/nettcpip/find-netroute) · [DNS queries](https://learn.microsoft.com/en-us/powershell/module/dnsclient/resolve-dnsname)

## Linux

Use the connected wireless interface reported by `iw dev`. The following example uses `wlan0`. Substitute its actual name. Use an existing desktop network settings panel if a command is unavailable.

```sh
wifi_if=wlan0
target=1.1.1.1
iw dev "$wifi_if" link
ip -4 route show default dev "$wifi_if"
ip -4 route get "$target"
```

Record frequency, signal and link rate when the driver exposes them. Identify the Wi-Fi router from the physical interface's `default via` entry. Set `gateway` to the verified address and check `ip -4 route get "$gateway"`. If the gateway route uses the wireless device, run `ping -n -c 30 -W 1 "$gateway"`, then `ping -n -c 30 -W 1 "$target"`. A tunnel route for the public target is valid evidence about that path. If the physical route has no explicit gateway, retain the public-path and RF observations and mark gateway latency unavailable. For system DNS on a host using systemd-resolved, try `resolvectl query example.com`. On other systems, `getent ahosts example.com` checks the application's system lookup path. A successful hosts-file or cached lookup has limited value for assessing upstream DNS latency. [Wireless link](https://wireless.docs.kernel.org/en/latest/en/users/documentation/iw.html) · [Route queries](https://man7.org/linux/man-pages/man8/ip-route.8.html) · [System resolver](https://www.freedesktop.org/software/systemd/man/latest/resolvectl.html)

## macOS manual fallback

Find the Wi-Fi device in `networksetup -listallhardwareports`. For a Wi-Fi device named `en0`, try `ipconfig getoption en0 router` for its DHCP router and `route -n get -ifscope en0 default` for its scoped route. Check the actual route to that gateway and each public target using `route -n get ADDRESS`. Record the interface on each route. Option-click the Wi-Fi menu to inspect the link when available. The local Wireless Diagnostics utility can help when the radio fields are restricted. Keep its archive on the device. Run `ping -n -c 30 GATEWAY` and then `ping -n -c 30 PUBLIC_TARGET`, replacing the uppercase placeholders. For a system lookup try `dscacheutil -q host -a name example.com`. [Apple Wireless Diagnostics](https://support.apple.com/en-us/guide/mac-help/mchlf4de377f/mac)

## Read the measurements

- **Path.** Label which observations traverse physical Wi-Fi, VPN, Ethernet or an unknown interface. A browser or app can also have its own proxy or encrypted DNS. When IPv6 appears relevant, compare A and AAAA resolution, route and reachability to the same service over both families. A DNS answer alone does not establish usable IPv6. Keep the user's VPN and proxy in their current state for the baseline.
- **Idle latency.** For each leg record attempts, replies, loss, median, p95 and maximum when sample-level data is available. Specify how timeouts and rounded values such as Windows `<1ms` were handled. A short run can miss the freeze. Repeat during the reported symptom. ICMP filtering or low priority can produce timeouts even when the service works. Verify with a normal HTTPS request to its public homepage.
- **Load.** After the idle run, use an approved throughput test with a fixed server or a consistent provider. Record download and upload separately, server or service, route and run time. Use its built-in loaded latency when offered. Otherwise explicitly label a separate run in which latency is sampled *during* upload and download. Keep idle samples out of the loaded distribution. A Mac with an unmetered connection can use `networkQuality -s` to measure the two directions sequentially. Preserve the reported units and test endpoint where available. A busy link, metered connection or ongoing call is a reason to defer the load test.
- **Coverage and topology.** Sketch the known path from client to AP or Mesh node, main router, ONT/modem and ISP. Mark unknown links and wired or wireless backhaul. A default gateway can sit beyond a wireless Mesh hop. The ping to that gateway measures the whole local segment. A private WAN address can arise from upstream NAT, including ISP NAT. Confirm each device's mode from owner-provided details before diagnosing double NAT. Its presence alone does not explain low throughput.

| Observed pattern | Smallest useful comparison |
|---|---|
| Local spikes repeat in one room | Repeat near the same AP, comparing signal, band and latency. If the BSSID changes, label the new AP and treat roaming as a second variable. |
| Near-AP performance is good, satellite performance is poor | Compare a stationary client near the main and satellite nodes. Record backhaul type, then check whether wired backhaul or repositioning is feasible. |
| Gateway is steady, external targets are slow | Compare a second suitable public endpoint and the affected app. If available, compare a wired client on the same router under the same VPN and load conditions. |
| Only calls stall during uploads | Compare idle and upload-loaded latency to the same endpoint. Reproduce with the normal app before proposing traffic shaping. |
| Periodic spikes coincide with peer sharing or roaming | Match event times with spikes, then propose one temporary, reversible comparison. Mere presence of an interface or utility cannot establish causation. |
| Websites start slowly but transfers run well | Time the system lookup and the connection to the affected public service separately. Account for cache, proxy and IPv4/IPv6 differences. |

## When the first pass leaves two explanations

**Radio interference or coverage.** Observe RSSI and noise at the affected position, band, negotiated channel width and link rate. If local spikes repeat, a brief passive survey in the OS wireless UI can show which nearby APs overlap the current channel. Summarize by channel and width, without retaining neighbor names or identifiers. Seeing several APs is evidence of possible overlap. Airtime utilization, retries, signal strength and a repeatable symptom make the case stronger. If the OS hides scan results or the AP does not report airtime, mark that gap.

**Internet speed below the plan.** Confirm the subscribed download and upload rates and units where known. Compare a wired client on the same router, server and application path, then a near-AP wireless test. Check the negotiated Ethernet speed on the router uplink or mesh backhaul if the owner can see it. Check aggregate sent/received rates in Activity Monitor, Resource Monitor or the user's existing Linux monitor before blaming the ISP. Record whether backups or transfers were active. Keep process lists and filenames local. An evening-only slowdown warrants a repeat at the reported hour.

**Slow site opening.** Compare the normal application's DNS lookup and HTTPS connection phases. A system lookup may succeed from cache, a split-DNS VPN may select a resolver per domain, and an HTTP proxy may do the actual origin lookup. On macOS, if proxy use is uncertain, an ephemeral URLSession HEAD request can report the HTTP status or URL error and the transaction’s isProxyConnection flag. Repeat a slow site beside a healthy control with the same client and timeout. A 403 establishes that an HTTP response arrived; a proxy or the service may have supplied it. Retain the distinction between HEAD and the normal browser interaction. Keep corporate or private hostnames on their configured resolver. If the user needs a resolver comparison, use a benign public name and a relevant, permitted alternate resolver for an individual query. A faster DNS response affects name lookup and does not establish faster sustained downloads.

## Validate a change

Prefer a comparison that leaves settings intact. For an owner-authorized adjustment, record the original value locally, which devices share the setting, predicted improvement, recovery steps and a way to reconnect. Have the owner enter credentials directly in the trusted local UI. Change one setting, repeat the same device, AP, spot, target, route and test order, then retry the actual call, download or game. Record confounders and restore the previous setting if the result worsens. Leave an inconclusive result open.

Select a channel or channel width using local conditions, regulatory region, client support and repeatable measurements. One home's winning channel or widest supported width is weak evidence for another home. Before suggesting bridge mode, disabling an ONT radio or changing Mesh mode, verify IPTV, voice, IoT, ISP provisioning and recovery access. Firmware upgrades, reboots and provider-side changes deserve a separate maintenance decision. [Router configuration guidance](https://support.apple.com/en-us/102766)
