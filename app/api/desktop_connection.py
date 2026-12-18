"""所有者向けに、起動中のGatewayで使えるスマホ用アドレスだけを生成する。"""
from ipaddress import IPv4Address, IPv4Network
import socket

import psutil
import segno


_LAN = tuple(map(IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
_TAILNET = IPv4Network("100.64.0.0/10")


def _interfaces():
    try:
        stats = psutil.net_if_stats()
        addresses = psutil.net_if_addrs()
    except (OSError, psutil.Error):
        return
    for name, entries in addresses.items():
        if name in stats and not stats[name].isup:
            continue
        for entry in entries:
            if entry.family == socket.AF_INET:
                yield name.casefold(), entry.address


def connection_info(host: str, port: int) -> dict:
    """Hostヘッダーや保存後の未反映設定を接続先に使わない。"""
    try:
        bind = IPv4Address(host)
    except ValueError:
        mode = "local" if host in {"localhost", "::1"} else "unsupported"
        return {"mode": mode, "port": port, "candidates": []}
    if bind.is_loopback:
        return {"mode": "local", "port": port, "candidates": []}

    candidates = []
    seen = set()
    for name, address in _interfaces():
        try:
            ip = IPv4Address(address)
        except ValueError:
            continue
        if ip in seen or (not bind.is_unspecified and ip != bind):
            continue
        if ip in _TAILNET and "tailscale" in name:
            kind = "tailscale"
        elif any(ip in network for network in _LAN):
            kind = "lan"
        else:
            continue
        seen.add(ip)
        url = f"http://{ip}:{port}/desktop/"
        candidates.append({
            "kind": kind, "ip": str(ip), "url": url,
            "qr": segno.make_qr(url, error="m").svg_data_uri(scale=6, border=4, light="white"),
        })
    return {"mode": "external", "port": port, "candidates": candidates}
