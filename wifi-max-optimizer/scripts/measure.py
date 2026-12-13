#!/usr/bin/env python3
"""Take a bounded Wi-Fi baseline on the affected Mac. Emits allowlisted JSON only."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import ipaddress
import json
import math
import os
import platform
import re
import statistics
import subprocess
import sys
import time

CHANNEL = re.compile(r"(\d+)\s*\(([\d.]+)\s*GHz(?:,\s*(\d+)\s*MHz)?\)", re.I)
PATH_CHECK = """
import Foundation
import Network
for monitor in [NWPathMonitor(), NWPathMonitor(requiredInterfaceType: .wifi)] {
    let done = DispatchSemaphore(value: 0)
    monitor.pathUpdateHandler = { path in
        print(path.status == .satisfied, path.isExpensive, path.isConstrained)
        done.signal()
    }
    monitor.start(queue: DispatchQueue(label: "wifi-cost"))
    guard done.wait(timeout: .now() + 3) == .success else { exit(1) }
    monitor.cancel()
}
"""


def command(args, timeout=8, stdin=None):
    try:
        result = subprocess.run(args, input=stdin, capture_output=True, text=True,
                                timeout=timeout, errors="replace",
                                env={**os.environ, "LC_ALL": "C", "LANG": "C"})
    except subprocess.TimeoutExpired as exc:
        partial = exc.stdout or ""
        if isinstance(partial, bytes):
            partial = partial.decode(errors="replace")
        return "timeout", partial
    except OSError:
        return "unavailable", ""
    return ("ok" if result.returncode == 0 else "failed"), result.stdout


def numeric(value):
    return isinstance(value, (float, int)) and not isinstance(value, bool) and math.isfinite(value)


def number_field(raw, key):
    value = raw.get(key)
    return value if numeric(value) else None


def extract(pattern, value):
    match = re.search(pattern, value, re.M)
    return match[1] if match else None


def wifi_interfaces():
    _, output = command(["/usr/sbin/networksetup", "-listallhardwareports"])
    return re.findall(r"Hardware Port: (?:Wi-Fi|AirPort)\s*\nDevice: (en\d+)", output)


def radio(ports):
    state, output = command(["/usr/sbin/system_profiler", "-json", "SPAirPortDataType"], 25)
    try:
        groups = json.loads(output)["SPAirPortDataType"]
    except (ValueError, KeyError, TypeError):
        return None, {"status": "telemetry_unavailable"}, None
    eligible = [row for group in groups for row in group.get("spairport_airport_interfaces", [])
                if row.get("_name") in ports]
    for row in eligible:
        link = row.get("spairport_current_network_information", {})
        if not link and row.get("spairport_status_information") != "spairport_status_connected":
            continue
        info = {"status": "associated"}
        ch = CHANNEL.fullmatch(str(link.get("spairport_network_channel", "")))
        if ch:
            info.update(channel=int(ch[1]), band_ghz=float(ch[2]),
                        width_mhz=int(ch[3]) if ch[3] else None)
            neighbors = row.get("spairport_airport_other_local_wireless_networks")
            if isinstance(neighbors, list):
                counts = Counter()
                for neighbor in neighbors:
                    near = CHANNEL.fullmatch(str(neighbor.get("spairport_network_channel", "")))
                    if near and near[2] == ch[2]:
                        counts[int(near[1])] += 1
                info["visible_other_same_band_by_primary_channel"] = dict(sorted(counts.items()))
        sn = re.fullmatch(r"(-?\d+)\s*dBm\s*/\s*(-?\d+)\s*dBm", str(link.get("spairport_signal_noise", "")))
        if sn:
            info.update(rssi_dbm=int(sn[1]), noise_dbm=int(sn[2]), snr_db=int(sn[1])-int(sn[2]))
        phy = link.get("spairport_network_phymode", "")
        if isinstance(phy, str) and re.fullmatch(r"802\.11[a-z0-9/]+", phy):
            info["phy"] = phy
        info.update(tx_link_mbps=number_field(link, "spairport_network_rate"),
                    mcs=number_field(link, "spairport_network_mcs"))
        return row["_name"], info, row.get("spairport_wireless_country_code")
    status = "not_associated" if eligible and state == "ok" else "interface_unknown"
    return None, {"status": status}, None


def route(target, scope=None):
    args = ["/sbin/route", "-n", "get"]
    if scope:
        args += ["-ifscope", scope]
    _, row = command(args + [target])
    return extract(r"^\s*interface:\s*(\S+)", row), extract(r"^\s*gateway:\s*(\S+)", row)


def route_type(interface, wifi):
    if not interface:
        return "unknown"
    if interface == "lo0":
        return "loopback"
    if interface == wifi:
        return "wifi"
    if interface.startswith(("utun", "ppp", "ipsec", "tun", "tap")):
        return "tunnel"
    return "other" if re.fullmatch(r"[a-z]+[0-9]+", interface) else "unknown"


def gateway(wifi):
    _, dhcp = command(["/usr/sbin/ipconfig", "getoption", wifi, "router"])
    _, default = route("default", wifi)
    for value in (dhcp.strip().split(), [default]):
        if not value:
            continue
        try:
            address = ipaddress.IPv4Address(value[0])
        except (ipaddress.AddressValueError, TypeError):
            continue
        if address.is_loopback or address.is_unspecified or address.is_multicast:
            continue
        if route(str(address), wifi)[0] == wifi:
            return str(address)
    return None


def ping_stats(output, requested, outcome):
    summary = re.search(r"(\d+) packets transmitted, (\d+) packets received", output)
    # Replies are sampled by sequence; duplicate replies do not inflate coverage.
    values = {}
    for seq, rtt in re.findall(r"icmp_seq=(\d+).*?time=([\d.]+)\s*ms", output):
        values[int(seq)] = float(rtt)
    sent, received = (map(int, summary.groups()) if summary else (None, len(values)))
    completed = sent == requested
    report = {"status": "complete" if completed else outcome if outcome != "ok" else "incomplete",
              "requested": requested, "sent": sent, "received": received}
    if summary and sent:
        report["loss_pct"] = round(100 * (sent-received)/sent, 2)
    sample = sorted(values.values())
    if sample:
        report.update(avg_ms=round(statistics.mean(sample), 3), median_ms=statistics.median(sample),
                      p95_ms=sample[math.ceil(.95*len(sample))-1], max_ms=sample[-1],
                      rtt_stddev_ms=round(statistics.pstdev(sample), 3))
    return report


def ping(target, count, wifi=None):
    args = ["/sbin/ping", "-n", "-c", str(count), "-i", "0.25", "-W", "1000"]
    if wifi:
        args += ["-b", wifi]
    state, response = command(args + [target], timeout=count*.25 + 6)
    return ping_stats(response, count, state)


def resolver_and_proxy():
    # Query the system API; local caches, synthetic DNS and tunnel policy can affect it.
    code = """import socket,sys,time
t=time.monotonic()
socket.getaddrinfo(sys.argv[1],443,type=socket.SOCK_STREAM)
print(round(1000*(time.monotonic()-t),2))"""
    timings = {}
    for host in ("www.apple.com", "www.microsoft.com"):
        state, out = command([sys.executable, "-c", code, host])
        timings[host] = {"status": state}
        if state == "ok":
            timings[host]["system_lookup_ms"] = float(out.strip())
    proxy_state, proxies = command(["/usr/sbin/scutil", "--proxy"])
    modes = re.findall(r"^\s*(HTTP|HTTPS|SOCKS|ProxyAutoConfig|ProxyAutoDiscovery)Enable\s*:\s*1\s*$", proxies, re.M)
    return timings, {"status": proxy_state, "enabled_system_proxy_modes": sorted(modes)}


def https_checks(region):
    # nscurl uses Apple's URL Loading System and its normal proxy policy.
    # An HTTP response is observable, even when it is an HTTP error.
    sites = ["www.apple.com.cn" if region == "CN" else "www.apple.com", "www.microsoft.com"]
    checks = []
    for site in sites:
        begin = time.monotonic()
        state, headers = command(["/usr/bin/nscurl", "--head", "--ignore-location", "-m", "8",
                                  "-D", "-", "-o", "/dev/null", "https://" + site + "/"], 10)
        codes = re.findall(r"^HTTP/\S+\s+(\d{3})", headers, re.M)
        checks.append({"host": site, "status": "http_response" if codes else
                       state if state != "ok" else "no_status_code",
                       "http_code": int(codes[-1]) if codes else None,
                       "wall_ms": round(1000 * (time.monotonic()-begin))})
    return checks


def cost_status():
    # The macOS Swift shim can prompt to install developer tools on first use.
    developer_tools, _ = command(["/usr/bin/xcode-select", "-p"])
    if developer_tools != "ok":
        return "unverified"
    state, out = command(["/usr/bin/swift", "-"], timeout=24, stdin=PATH_CHECK)
    rows = [line.split() for line in out.strip().splitlines()]
    if state != "ok" or len(rows) != 2 or any(len(row) != 3 or row[0] != "true" for row in rows):
        return "unverified"
    if any(value == "true" for row in rows for value in row[1:]):
        return "costly_or_constrained"
    if all(row[1:] == ["false", "false"] for row in rows):
        return "no_system_cost_flag"
    return "unverified"


def load_test(wifi):
    cost = cost_status()
    if cost != "no_system_cost_flag":
        return {"status": "skipped", "reason": cost}
    state, output = command(["/usr/bin/networkQuality", "-s", "-M", "15", "-c"], 42)
    try:
        raw = json.loads(output)
    except ValueError:
        return {"status": state if state != "ok" else "unreadable", "cost": cost}
    if not isinstance(raw, dict):
        return {"status": "unreadable", "cost": cost}
    report = {"cost": cost, "interface_type": route_type(raw.get("interface_name"), wifi)}
    keys = [("dl_throughput", "download_mbps", 1e6), ("ul_throughput", "upload_mbps", 1e6),
            ("base_rtt", "idle_ms", 1), ("dl_responsiveness", "download_rpm", 1),
            ("ul_responsiveness", "upload_rpm", 1)]
    for source, key, scale in keys:
        value = number_field(raw, source)
        if value is not None and value > 0:
            report[key] = round(value / scale, 3)
    required = [key for _, key, _ in keys]
    if all(key in report for key in required) and state == "ok" and not raw.get("error_code"):
        report["status"] = "complete"
    elif any(key in report for key in required):
        report["status"] = "partial"
    else:
        report["status"] = state if state != "ok" else "no_measurements"
    if numeric(raw.get("error_code")):
        report["error_code"] = raw["error_code"]
    return report


def snapshot(samples, load, load_only):
    result = {"schema": 1, "started_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    if platform.system() != "Darwin":
        return dict(result, status="unsupported_platform")
    wifi, rf, region = radio(wifi_interfaces())
    result["wifi"] = rf
    result["default_ipv4_route"] = route_type(route("default")[0], wifi)
    if not wifi:
        return dict(result, status="wifi_unverified")
    if not load_only:
        # Complete any RF enumeration before timing the wireless hop.
        router = gateway(wifi)
        result["gateway"] = ping(router, samples, wifi) if router else {"status": "no_verified_ipv4_gateway"}
        targets = [("AliDNS" if region == "CN" else "Google Public DNS", "223.5.5.5" if region == "CN" else "8.8.8.8"),
                   ("Cloudflare", "1.1.1.1")]
        result["internet_icmp"] = []
        for label, target in targets:
            path = route_type(route(target)[0], wifi)
            result["internet_icmp"].append(dict(ping(target, samples), target=label, route=path))
        result["system_resolver"], result["system_proxy"] = resolver_and_proxy()
    result["https_head"] = https_checks(region)
    if load or load_only:
        if result["default_ipv4_route"] in ("wifi", "tunnel"):
            begin = time.monotonic()
            result["apple_network_quality"] = load_test(wifi)
            result["apple_network_quality"]["elapsed_with_cost_check_s"] = round(time.monotonic() - begin, 2)
        else:
            result["apple_network_quality"] = {"status": "skipped", "reason": "default_route_not_wifi_or_tunnel"}
    result["status"] = "collected"
    result["finished_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=40, help="ICMP requests per target (8–60; default 40)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--load", action="store_true", help="also run a time-limited Apple throughput test; may use substantial data")
    mode.add_argument("--load-only", action="store_true", help="run link, HTTPS and Apple throughput checks without repeating ICMP or resolver timing")
    args = parser.parse_args()
    if not 8 <= args.samples <= 60:
        parser.error("--samples must be between 8 and 60")
    result = snapshot(args.samples, args.load, args.load_only)
    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "collected" else 2


if __name__ == "__main__":
    sys.exit(main())
