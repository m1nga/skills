"""Read the supplementary data feeds linked by Net.Coffee's IP report."""

from ipaddress import IPv4Address, IPv6Address
import re
from urllib.parse import quote


SITE = "https://ip.net.coffee"
FEEDS = SITE + "/api/ipv2/"


def _read(url, get_json, project):
    section = {"source_url": url}
    try:
        body = get_json(url)
        if not isinstance(body, dict):
            raise ValueError("Expected a JSON object")
        if body.get("error"):
            return dict(section, status="unavailable", reason=str(body["error"])[:200])
        if body.get("pending"):
            return dict(section, status="pending", reason="Provider aggregation is pending")
        if body.get("supported") is False:
            return dict(section, status="unsupported", reason="Provider does not support this query")
        if body.get("ok") is False:
            return dict(section, status="unavailable", reason="Provider returned an unsuccessful response")
        data = project(body)
        if data is None:
            return dict(section, status="no_data", reason="No usable observations returned")
        status = "partial" if data.get("counts", {}).get("unknown", 0) else "available"
        return dict(section, status=status, data=data)
    except (OSError, ValueError) as exc:
        return dict(section, status="unavailable", reason=str(exc)[:200])


def _pick(record, fields):
    return {key: record[key] for key in fields.split() if key in record}


def _bgp(body):
    if not any(isinstance(body.get(k), list) and body[k] for k in ("origins", "upstreams", "snapshots")):
        return None
    return _pick(body, "prefix paths origins upstreams second snapshots rpki_status taken_at")


def _heat(body):
    days, values = body.get("days"), body.get("vals")
    if not isinstance(days, list) or not isinstance(values, list) or not values or len(days) != len(values):
        return None
    return _pick(body, "prefix cidr idx chg mode days vals peak")


def _radar(body):
    human = body.get("human")
    if type(human) not in (int, float) or not 0 <= human <= 100:
        return None
    return {
        "scope": "ASN",
        "window_days": 28,
        "human_percent": human,
        "automated_percent": round(100 - human, 4),
        "basis": "Raw ASN-level Radar estimate before the site's IP-specific adjustment",
    }


def _companies(body):
    rows = body.get("companies")
    if not isinstance(rows, list):
        return None
    companies = [_pick(row, "name type") for row in rows
                 if isinstance(row, dict) and isinstance(row.get("name"), str)
                 and row["name"].strip().lower() not in ("", "n/a", "na", "none", "null", "unknown", "-", "—")]
    return {"companies": companies} if companies else None


def _dns_verdict(row):
    status = str(row.get("status") or "").strip().lower()
    codes = row.get("codes") or []
    if not isinstance(codes, list) or any(not isinstance(code, str) for code in codes):
        return "unknown"
    if row.get("error") or status in ("error", "timeout", "refused", "servfail"):
        return "unknown"
    spamhaus = "spamhaus" in str(row.get("zone", "")).lower()
    if spamhaus and any(code.startswith("127.255.255.") for code in codes):
        return "unknown"
    if status not in ("", "ok", "success", "listed", "not_listed", "clean", "nxdomain", "nodata", "noerror"):
        return "unknown"
    if row.get("listed") is True:
        if spamhaus and codes and set(codes) <= {"127.0.0.10", "127.0.0.11"}:
            return "policy_only"
        return "listed"
    if row.get("listed") is False and status != "listed" and not codes:
        return "not_listed"
    return "unknown"


def _dnsbl(body):
    rows = body.get("results")
    if not isinstance(rows, list) or not rows:
        return None
    results = []
    counts = dict.fromkeys(("listed", "not_listed", "policy_only", "unknown"), 0)
    for row in rows:
        if not isinstance(row, dict):
            row = {}
        item = _pick(row, "engine zone category status listed codes ms error")
        item["interpretation"] = _dns_verdict(row)
        counts[item["interpretation"]] += 1
        results.append(item)
    return {"counts": counts, "results": results}


def collect_details(ip, asn, get_json):
    """Return per-feature source, status, and observations via a fixed provider."""
    if not isinstance(ip, (IPv4Address, IPv6Address)) or not ip.is_global or ip.is_multicast or "%" in str(ip):
        raise ValueError("A single public IP address is required")
    address = quote(str(ip), safe="")
    page = SITE + "/ip/" + address
    sections = {"bgp": _read(FEEDS + "bgp/" + address, get_json, _bgp)}
    for name, project in (("dnsbl", _dnsbl), ("heat", _heat)):
        if ip.version == 4:
            sections[name] = _read(FEEDS + name + "/" + address, get_json, project)
        else:
            sections[name] = {"source_url": page, "status": "unsupported", "reason": "IPv4-only site feature"}

    match = re.fullmatch(r"(?:AS)?([0-9]{1,10})", str(asn).strip(), re.IGNORECASE)
    number = int(match[1]) if match else 0
    for name, route, project in (("radar", "radar", _radar), ("asn_companies", "asncos", _companies)):
        if 0 < number <= 4294967295:
            sections[name] = _read(FEEDS + route + "/" + str(number), get_json, project)
        else:
            sections[name] = {"source_url": page, "status": "no_data", "reason": "Missing or invalid ASN"}
    sections["ports"] = {
        "source_url": page,
        "status": "import_only",
        "reason": "Read a pre-existing observation from the supplied report",
    }
    return sections
