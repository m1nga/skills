#!/usr/bin/env python3
"""Observe the current runner's path to documented Claude hosts without signing in."""

import argparse
import http.client
import json
import queue
import socket
import ssl
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone


ENDPOINTS = {
    "api.anthropic.com": "Direct Claude API",
    "claude.com": "Browser sign-in entry",
    "claude.ai": "Claude web and account authentication",
    "platform.claude.com": "Console and OAuth token exchange",
}
STATUS_HOST = "status.claude.com"
STATUS_PATH = "/api/v2/status.json"


def resolve(host):
    answers = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    addresses = {(family, address[0]) for family, _, _, _, address in answers}
    return {
        "state": "resolved" if addresses else "no_answers",
        "ipv4_count": sum(family == socket.AF_INET for family, _ in addresses),
        "ipv6_count": sum(family == socket.AF_INET6 for family, _ in addresses),
    }


def proxy_route(host):
    """Only support plaintext HTTP CONNECT with anonymous, validated authority."""
    proxies = urllib.request.getproxies()
    raw = proxies.get("https") or proxies.get("all")
    if not raw and proxies.get("socks"):
        return ("proxy_bypass_rule" if urllib.request.proxy_bypass(host)
                else "skipped_proxy_scheme"), None
    if not raw:
        return "no_configured_proxy", None
    if urllib.request.proxy_bypass(host):
        return "proxy_bypass_rule", None
    try:
        parsed = urllib.parse.urlsplit(raw if "://" in raw else "http://" + raw)
        if parsed.username is not None or parsed.password is not None:
            return "skipped_proxy_credentials", None
        if parsed.scheme != "http":
            return "skipped_proxy_scheme", None
        if not parsed.hostname or parsed.query or parsed.fragment or parsed.path not in ("", "/"):
            return "skipped_proxy_format", None
        return "http_connect_proxy", (parsed.hostname, parsed.port or 80)
    except ValueError:
        return "skipped_proxy_format", None


def failure(exc):
    if isinstance(exc, ssl.SSLCertVerificationError):
        return "certificate_verification_failed"
    if isinstance(exc, ssl.SSLError):
        return "tls_failed"
    if isinstance(exc, socket.gaierror):
        return "name_resolution_failed"
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return "timeout"
    return type(exc).__name__


def official_status(response):
    if response.status != 200:
        return {"state": "unavailable", "reason": "non_200_response"}
    try:
        payload = response.read(16385)
        if len(payload) > 16384:
            raise ValueError("oversized response")
        document = json.loads(payload)
        summary = document["status"]
        values = (summary["indicator"], summary["description"], document["page"]["updated_at"])
        if not all(isinstance(value, str) and value for value in values):
            raise ValueError("invalid status fields")
        return dict(state="reported", indicator=values[0], description=values[1],
                    provider_updated_at=values[2])
    except (ValueError, KeyError, TypeError):
        return {"state": "unavailable", "reason": "invalid_status_document"}


def request(host, timeout):
    route, proxy = proxy_route(host)
    if route.startswith("skipped_"):
        return {"state": "skipped", "route": route}
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    endpoint, port = proxy or (host, 443)
    connection = http.client.HTTPSConnection(endpoint, port, timeout=timeout, context=context)
    is_status = host == STATUS_HOST
    try:
        if proxy:
            connection.set_tunnel(host, 443)
        connection.request("GET" if is_status else "HEAD", STATUS_PATH if is_status else "/",
                           headers={"User-Agent": "network-environment-check"})
        response = connection.getresponse()
        result = {"state": "http_response", "route": route, "http_status": response.status}
        if is_status:
            result["provider_status"] = official_status(response)
        return result
    except (OSError, ValueError, http.client.HTTPException) as exc:
        return {"state": "failed", "route": route, "reason": failure(exc)}
    finally:
        connection.close()


def observe(timeout, include_status):
    roles = ENDPOINTS.copy()
    if include_status:
        roles[STATUS_HOST] = "Provider-wide public status"
    records = {host: {"role": role} for host, role in roles.items()}
    completed = queue.Queue()

    def check(host, kind):
        try:
            result = resolve(host) if kind == "dns" else request(host, timeout)
        except (OSError, ValueError, http.client.HTTPException) as exc:
            result = {"state": "failed", "reason": failure(exc)}
        completed.put((host, kind, result))

    # System DNS calls have no portable per-request timeout. Bound total wait
    # while still reporting measurements that finished independently.
    deadline = time.monotonic() + timeout
    pending = {(host, kind) for host in roles for kind in ("dns", "https")}
    for host, kind in pending:
        threading.Thread(target=check, args=(host, kind), daemon=True).start()
    while pending:
        try:
            host, kind, result = completed.get(timeout=max(0, deadline - time.monotonic()))
        except queue.Empty:
            break
        records[host][kind] = result
        pending.remove((host, kind))
    for host, kind in pending:
        records[host][kind] = {"state": "unavailable", "reason": "measurement_deadline"}
    return {
        "observed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "vantage": "Python process on the current runner",
        "scope": "Anonymous HTTP responses at fixed public hosts. Account access, model calls and geographic eligibility are untested.",
        "route_note": "DNS uses the local resolver. HTTPS follows Python-visible static proxy and bypass settings. Browser PAC, application overrides, VPN and transparent routing may differ.",
        "hosts": records,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timeout", type=int, default=8, metavar="SECONDS",
                        help="overall measurement deadline, 1 to 60 seconds (default 8)")
    parser.add_argument("--status", action="store_true", help="also fetch the official public status summary")
    args = parser.parse_args()
    if not 1 <= args.timeout <= 60:
        parser.error("--timeout must be between 1 and 60 seconds")
    print(json.dumps(observe(args.timeout, args.status), indent=2))


if __name__ == "__main__":
    main()
