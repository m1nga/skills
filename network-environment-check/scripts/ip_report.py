"""Read a single public IP report or import saved source material offline."""
import argparse
import concurrent.futures
import datetime as dt
import ipaddress
import json
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

from page_details import collect_details
from report_page import read_page, same_ip


ORIGIN = "https://ip.net.coffee"
RIPE = "https://stat.ripe.net/data/network-info/data.json?resource="
LIMIT = 2 * 1024 * 1024


def address(value):
    value = value.strip()
    if "://" in value:
        page = urlsplit(value)
        if page.scheme != "https" or page.netloc.lower() != "ip.net.coffee":
            raise ValueError("Expected an HTTPS ip.net.coffee IP report URL")
        path = re.fullmatch(r"/ip/([^/]+)/?", page.path)
        if not path:
            raise ValueError("Expected /ip/<one address>")
        value = unquote(path[1])
    if "%" in value:
        raise ValueError("Scoped addresses are local to an interface")
    return ipaddress.ip_address(value)


def public(ip):
    mapped = getattr(ip, "ipv4_mapped", None)
    return bool(ip.is_global and not ip.is_multicast and not ip.is_reserved
                and not ip.is_loopback and not ip.is_link_local
                and (mapped is None or public(mapped)))


def fetch(url):
    # Disable personal curl configuration, redirects and URL globbing.
    command = ["curl", "-q", "--globoff", "--proto", "=https", "--silent", "--show-error",
               "--max-time", "20", "--max-filesize", str(LIMIT), "--write-out", "\n%{http_code}", url]
    try:
        proc = subprocess.run(command, capture_output=True, timeout=24)
    except subprocess.TimeoutExpired as exc:
        raise OSError("HTTPS read timed out") from exc
    if proc.returncode:
        raise OSError(f"curl exited {proc.returncode}")
    body, status = proc.stdout.rsplit(b"\n", 1)
    if status != b"200":
        raise ValueError("HTTP " + status.decode("ascii", "replace"))
    if len(body) > LIMIT:
        raise ValueError("Response exceeds 2 MiB")
    return body.decode("utf-8")


def as_object(contents):
    data = json.loads(contents)
    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object")
    return data


def get_json(url):
    return as_object(fetch(url))


def from_file(path):
    with path.open("rb") as stream:
        data = stream.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ValueError("File exceeds 2 MiB")
    return data.decode("utf-8-sig")


def registry(contents, ip):
    obj = as_object(contents)
    data = obj.get("data")
    if obj.get("status") != "ok" or not isinstance(data, dict) or not data.get("prefix"):
        raise ValueError("RIPEstat returned no route")
    if ip not in ipaddress.ip_network(data["prefix"]) or not isinstance(data.get("asns"), list):
        raise ValueError("RIPEstat data does not describe this IP")
    return {"prefix": data["prefix"], "origin_asns": data["asns"],
            "source_time": obj.get("time")}


def lookup(contents, ip):
    obj = as_object(contents)
    if not same_ip(obj.get("ip"), ip) or obj.get("error"):
        raise ValueError("Lookup does not contain a profile for the requested IP")
    if not any(obj.get(k) is not None for k in ("cidr", "country", "asn", "trust_score", "is_bogon")):
        raise ValueError("Lookup identifies the IP but contains no profile fields")
    # Keep observed fields only. A missing flag and a false flag have different meanings.
    groups = {
        "network": "ip cidr is_bogon isp range asn asname asOrganization asn_kind asn_tbps asn_ipv4_count asn_allocated company_type company_name datacenter_name rpki_status rdns",
        "geography": "country countryCode region city src registered_country registered_country_code geo_sources",
        "reputation": "trust_score isResidential is_datacenter is_mobile is_vpn is_proxy is_tor is_crawler is_abuser abuser_score intelligence vpn_trace reddit_blocked ai_verdict",
        "history": "location_history asn_history company_history",
        "context": "related_domains related_domains_pending is_public_service public_service",
    }
    grouped = {group: {k: obj[k] for k in keys.split() if k in obj}
               for group, keys in groups.items()}
    neighbors = obj.get("dc_neighbors")
    if isinstance(neighbors, list):
        grouped["context"]["same_asn_neighbors_reported"] = len(neighbors)
    return grouped


def observe(source, load, parse, ip, imported):
    try:
        data = parse(load(), ip)
        return {"status": "available", "source": source, "data": data}
    except (OSError, ValueError, RecursionError, subprocess.SubprocessError) as err:
        reason = str(err)
        if imported and isinstance(err, OSError):
            reason = err.strerror or "Could not read local file"
        return {"status": "unavailable", "source": source, "reason": reason}


def scores(sources):
    page = sources.get("page", {}).get("data", {})
    lookup_data = sources.get("lookup", {}).get("data", {})
    values = {
        "cached_table": page.get("cached_snapshot", {}).get("fields", {}).get("信任评分"),
        "page_metadata": page.get("page_metadata", {}).get("信任评分"),
        "rendered_page": page.get("rendered_trust_score"),
        "lookup_data": lookup_data.get("reputation", {}).get("trust_score"),
    }
    signals = {}
    for label, value in values.items():
        if value is None:
            continue
        match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*(?:/\s*100)?\s*", str(value))
        if match and 0 <= float(match[1]) <= 100:
            signals[label] = float(match[1])
    return {"reported_out_of_100": signals, "disagreement": len(set(signals.values())) > 1}


def share_summary(report):
    """Export a small allowlist; original provider text can contain the address anywhere."""
    out = {k: report[k] for k in ("status", "mode", "ip_version", "read_at_utc", "provider_trust_scores")
           if k in report}
    sources = report.get("sources", {})
    out["source_states"] = {name: item["status"] for name, item in sources.items()}
    risk = sources.get("lookup", {}).get("data", {}).get("reputation", {})
    out["provider_flags"] = {key: value for key, value in risk.items() if type(value) is bool}
    dnsbl = report.get("provider_details", {}).get("dnsbl", {}).get("data", {})
    if "counts" in dnsbl:
        out["dnsbl_counts"] = dnsbl["counts"]
    return out


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("target", nargs="?", help="One IPv4/IPv6 address or a Net.Coffee /ip/<address> URL")
    cli.add_argument("--current", action="store_true",
                     help="Ask Net.Coffee which address it sees for this curl process, then profile that IP")
    cli.add_argument("--html", type=Path, help="Read a saved snapshot or rendered report offline")
    cli.add_argument("--lookup", type=Path, help="Read saved page lookup JSON offline")
    cli.add_argument("--details", action="store_true", help="Read the page's additional provider datasets")
    cli.add_argument("--share", action="store_true", help="Print a reduced summary without IP, prefix, ASN or location")
    args = cli.parse_args()
    offline = bool(args.html or args.lookup)
    if bool(args.target) == args.current or (offline and args.current):
        cli.error("Supply one address or --current. Offline imports require an explicit address.")
    trace_url = ORIGIN + "/cdn-cgi/trace"
    if args.current:
        try:
            trace = fetch(trace_url)
            matches = re.findall(r"^ip=([^\s]+)\s*$", trace, re.MULTILINE)
            if len(matches) != 1:
                raise ValueError("Trace returned no unique IP address")
            ip = ipaddress.ip_address(matches[0])
        except (ValueError, OSError) as err:
            print(json.dumps({"status": "unavailable", "vantage": "curl process to Net.Coffee",
                              "source": trace_url, "reason": str(err)}))
            return 1
    else:
        try:
            ip = address(args.target)
        except ValueError as err:
            cli.error(str(err))
    report = {"ip": str(ip), "ip_version": ip.version,
              "read_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
              "mode": "saved_file" if offline else "provider_lookup"}
    if args.current:
        report["vantage"] = {"observer": "Net.Coffee", "client": "current curl process", "source": trace_url}
    if not public(ip):
        report.update(mode="local_classification", status="not_applicable",
                      reason="Special-use or non-public address; no public lookup performed.")
        print(json.dumps(share_summary(report) if args.share else report, indent=2))
        return 0

    encoded = quote(str(ip), safe=":")
    page_url = ORIGIN + "/ip/" + encoded
    lookup_url = ORIGIN + "/api/ip/lookup/" + encoded
    routes = [("page", args.html, page_url, read_page),
              ("lookup", args.lookup, lookup_url, lookup),
              ("ripe_route", None, RIPE + encoded, registry)]
    sources = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        jobs = {}
        for key, path, url, parse in routes:
            if offline and path is None:
                continue
            load = (lambda p=path: from_file(p)) if offline else (lambda u=url: fetch(u))
            jobs[key] = pool.submit(observe, "local_file" if offline else url, load, parse, ip, offline)
        for key, future in jobs.items():
            sources[key] = future.result()
    report["sources"] = sources
    report["provider_trust_scores"] = scores(sources)
    if args.details and not offline:
        primary = sources["lookup"]
        if primary["status"] == "available":
            asn = primary["data"]["network"].get("asn")
            report["provider_details"] = collect_details(ip, asn, get_json)
        else:
            report["provider_details"] = {"status": "unavailable", "reason": "Base lookup unavailable"}
    statuses = [item["status"] for item in sources.values()]
    report["status"] = ("unavailable" if all(s != "available" for s in statuses)
                        else "partial" if "unavailable" in statuses else "available")
    if "provider_details" in report and report["status"] == "available":
        if any(isinstance(v, dict) and v.get("status") in ("unavailable", "pending", "partial", "no_data")
               for v in report["provider_details"].values()):
            report["status"] = "partial"
    print(json.dumps(share_summary(report) if args.share else report, ensure_ascii=False, indent=2))
    return int(report["status"] == "unavailable")


if __name__ == "__main__":
    sys.exit(main())
