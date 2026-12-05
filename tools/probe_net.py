# -*- coding: utf-8 -*-
"""Сетевые проверки для анализа: доступность эндпоинтов обновлений и подписки.

Только чтение: HEAD/GET, ничего не пишет и не меняет.
"""
from __future__ import annotations

import json
import socket
import ssl
import time
from pathlib import Path

CFG = Path(r"C:\FreeConnect\config.json")


def tls_get(host: str, path: str = "/", timeout: float = 6.0) -> str:
    try:
        ip = socket.gethostbyname(host)
    except OSError as exc:
        return f"DNS FAIL ({exc})"
    try:
        t0 = time.perf_counter()
        raw = socket.create_connection((ip, 443), timeout=timeout)
        sock = ssl.create_default_context().wrap_socket(raw, server_hostname=host)
        req = f"HEAD {path} HTTP/1.1\r\nHost: {host}\r\nUser-Agent: FreeConnect\r\nConnection: close\r\n\r\n"
        sock.sendall(req.encode())
        data = sock.recv(64)
        sock.close()
        ms = (time.perf_counter() - t0) * 1000
        head = data.split(b"\r\n")[0].decode("latin-1", "replace")
        return f"OK {ms:.0f}ms ip={ip} {head}"
    except Exception as exc:  # noqa: BLE001
        return f"{type(exc).__name__}: {str(exc)[:60]}"


def main() -> None:
    print("=== эндпоинты, нужные для обновлений и подписки ===")
    for host, path in (
        ("api.github.com", "/repos/Flowseal/zapret-discord-youtube/releases/latest"),
        ("raw.githubusercontent.com", "/Flowseal/zapret-discord-youtube/main/.service/ipset-service.txt"),
        ("github.com", "/"),
        ("sub.capybara.support", "/"),
    ):
        print(f"  {host:26} {tls_get(host, path)}")

    cfg = json.loads(CFG.read_text(encoding="utf-8"))
    print("\n=== состояние подписки/секретов в конфиге ===")
    sub = cfg.get("vpn_sub_url") or ""
    print(f"  vpn_sub_url: {sub[:70] or '(пусто)'}")
    print(f"  vpn_config: {len(cfg.get('vpn_config') or '')} символов кэша")
    for key in ("tg_secret", "vpn_hwid", "vpn_panel_announce"):
        val = cfg.get(key)
        shown = "(задан)" if val else "(пусто)"
        if key == "vpn_hwid" and val:
            shown = f"(задан, {len(str(val))} симв.)"
        print(f"  {key}: {shown}")
    try:
        servers = json.loads(cfg.get("vpn_config") or "[]")
        if isinstance(servers, list):
            print(f"  серверов в кэше: {len(servers)}")
            if servers:
                sample = servers[0]
                keys = list(sample)[:10] if isinstance(sample, dict) else type(sample).__name__
                print(f"  поля первого сервера: {keys}")
                raw = json.dumps(sample, ensure_ascii=False).lower()
                for secret in ("password", "private_key", "uuid", "secret", "public_key"):
                    if secret in raw:
                        print(f"  !! в кэше есть секретное поле: {secret}")
    except Exception as exc:  # noqa: BLE001
        print(f"  кэш серверов не JSON: {exc}")


if __name__ == "__main__":
    main()
