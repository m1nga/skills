"""List TCP listening ports on this machine using the local OS socket table."""
import argparse
import datetime as dt
import ipaddress
import json
import platform
import shutil
import subprocess
import sys


def listener(endpoint):
    address, sep, port = endpoint.rpartition(":")
    if not sep or not port.isdecimal() or not 0 < int(port) <= 65535:
        return None
    address = address.strip("[]").split("%", 1)[0]
    if address in ("*", "", "0.0.0.0", "::"):
        scope = "wildcard"
    else:
        try:
            scope = "loopback" if ipaddress.ip_address(address).is_loopback else "specific_interface"
        except ValueError:
            return None
    return int(port), scope


def sockets(system):
    # Endpoint data stays local. Emit only port numbers and binding scope.
    if system == "Darwin" or (system == "Linux" and not shutil.which("ss")):
        args = ["lsof", "-nP", "-a", "-iTCP", "-sTCP:LISTEN", "-Fn"]
        kind = "lsof"
    elif system == "Linux":
        args, kind = ["ss", "-H", "-lnt"], "ss"
    elif system == "Windows":
        args, kind = ["netstat", "-an", "-p", "tcp"], "netstat"
    else:
        raise ValueError("Supported systems: macOS, Linux and Windows")
    result = subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=8)
    if result.returncode and not (kind == "lsof" and result.returncode == 1 and not result.stderr.strip()):
        raise ValueError(f"{kind} exited {result.returncode}")
    rows = set()
    for line in result.stdout.splitlines():
        parts = line.split()
        endpoint = None
        if kind == "lsof" and line.startswith("n"):
            endpoint = line[1:]
        elif kind == "ss" and len(parts) >= 5 and parts[0] == "LISTEN":
            endpoint = parts[3]
        elif kind == "netstat" and len(parts) >= 4 and parts[0].upper() == "TCP" and parts[3].upper() == "LISTENING":
            endpoint = parts[1]
        if endpoint:
            item = listener(endpoint)
            if item:
                rows.add(item)
    return kind, [{"port": port, "binding": binding} for port, binding in sorted(rows)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    summary = {"observed_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
               "vantage": "current machine, current user permissions",
               "interpretation": "Local TCP listeners. Inbound reachability also depends on routing, NAT and firewall rules."}
    try:
        source, rows = sockets(platform.system())
        summary.update(source=source, listeners=rows, status="observed")
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        summary.update(status="unavailable", reason=str(exc))
    print(json.dumps(summary, indent=2))
    return int(summary["status"] == "unavailable")


if __name__ == "__main__":
    sys.exit(main())
