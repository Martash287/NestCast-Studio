"""Network helpers: smart LAN IP routing detection and optional Private-profile Firewall rule."""

from __future__ import annotations

import ipaddress
import socket
import subprocess
import sys
from typing import Any


def get_route_ip_for_target(target_ip: str | None = None, target_port: int = 8009) -> str:
    """Determine the exact local IPv4 address used by Windows to reach a target IP."""
    probes = []
    if target_ip:
        probes.append((target_ip, target_port))
    probes.extend([("192.168.1.1", 80), ("10.0.0.1", 80), ("8.8.8.8", 80)])

    for host, port in probes:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.settimeout(0.5)
            s.connect((host, port))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
        except OSError:
            continue
        finally:
            s.close()

    return "127.0.0.1"


def list_local_ipv4_addresses() -> list[dict[str, Any]]:
    """Return available non-loopback IPv4 addresses sorted with private LAN IPs first."""
    ips: set[str] = set()
    primary = get_route_ip_for_target()
    if primary and not primary.startswith("127."):
        ips.add(primary)

    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip = info[4][0]
            if ip and not ip.startswith("127.") and not ip.startswith("169.254."):
                ips.add(ip)
    except OSError:
        pass

    def sort_key(ip: str) -> tuple[int, int, str]:
        is_primary = 0 if ip == primary else 1
        try:
            addr = ipaddress.IPv4Address(ip)
            # Prefer common home LAN subnets 192.168.x.x / 10.x.x.x over 172.16-31 (often WSL/Docker)
            if ip.startswith("192.168."):
                prio = 0
            elif ip.startswith("10."):
                prio = 1
            elif addr.is_private:
                prio = 2
            else:
                prio = 3
        except ValueError:
            prio = 4
        return (is_primary, prio, ip)

    result = []
    for ip in sorted(ips, key=sort_key):
        label = ip
        if ip == primary:
            label = f"{ip} (Standard-LAN)"
        elif ip.startswith("172."):
            label = f"{ip} (Virtuell/WSL?)"
        result.append({"ip": ip, "label": label, "is_primary": ip == primary})
    return result


def check_firewall_rule(port: int) -> dict[str, Any]:
    """Check if an inbound Windows Firewall rule exists for NestCast Studio on this port."""
    if sys.platform != "win32":
        return {"supported": False, "exists": True, "rule_name": ""}

    rule_name = f"NestCast Studio Audio Stream (TCP {port})"
    try:
        proc = subprocess.run(
            ["netsh", "advfirewall", "firewall", "show", "rule", f"name={rule_name}"],
            capture_output=True,
            text=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            timeout=5,
        )
        exists = proc.returncode == 0 and rule_name.lower() in (proc.stdout or "").lower()
        return {"supported": True, "exists": exists, "rule_name": rule_name, "port": port}
    except Exception as exc:
        return {"supported": True, "exists": False, "rule_name": rule_name, "error": str(exc)}


def request_add_firewall_rule(port: int) -> dict[str, Any]:
    """Prompt UAC explicitly on user request to add a Private-network-only inbound rule."""
    if sys.platform != "win32":
        return {"success": False, "error": "Nur unter Windows unterstützt."}

    rule_name = f"NestCast Studio Audio Stream (TCP {port})"
    ports_spec = f"{int(port)},{int(port) + 1}"
    # Restrict strictly to Private network profile (safer than profile=any!)
    netsh_args = (
        f'advfirewall firewall add rule name="{rule_name}" '
        f'dir=in action=allow protocol=TCP localport={ports_spec} profile=private'
    )
    ps_cmd = (
        f"Start-Process -FilePath 'netsh' -ArgumentList '{netsh_args}' "
        f"-Verb RunAs -Wait -WindowStyle Hidden"
    )
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_cmd],
            capture_output=True,
            text=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            timeout=60,
        )
        status = check_firewall_rule(port)
        if status.get("exists"):
            return {"success": True, "rule_name": rule_name}
        return {
            "success": False,
            "error": proc.stderr.strip() or "UAC abgebrochen oder Regel nicht erstellt.",
        }
    except Exception as exc:
        return {"success": False, "error": str(exc)}
