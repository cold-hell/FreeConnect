# -*- coding: utf-8 -*-
"""Проверка: реально ли IP-шлюзы GeoHide отдают нужные сайты (chatgpt.com и др.).

Проверяем три вещи для каждого домена:
  1) прямой доступ (как сейчас, без hosts) — работает или нет;
  2) доступ через IP-шлюз GeoHide с той же SNI — отдаёт ли TLS и правильный ли сертификат;
  3) реальный HTTP-ответ через шлюз (код 200/302/403 и т.п.).
"""
from __future__ import annotations

import socket
import ssl
import time

PINS = {
    "chatgpt.com": "193.233.112.68",
    "api.openai.com": "193.233.112.88",
    "auth.openai.com": "193.233.112.88",
    "notion.com": "193.233.112.68",
    "gql.twitch.tv": "193.233.112.68",
}


def resolve(host: str) -> str:
    try:
        return socket.gethostbyname(host)
    except OSError as e:
        return f"DNS FAIL ({e.errno})"


def https_via(host: str, ip: str | None, timeout: float = 10.0) -> str:
    """GET / по адресу ip (или по DNS), с SNI=host и проверкой сертификата."""
    ctx = ssl.create_default_context()
    s = socket.socket()
    s.settimeout(timeout)
    target = ip or resolve(host)
    if not isinstance(target, str) or target.startswith("DNS FAIL"):
        return f"нет адреса ({target})"
    try:
        t0 = time.perf_counter()
        s.connect((target, 443))
        connect_ms = (time.perf_counter() - t0) * 1000
        ss = ctx.wrap_socket(s, server_hostname=host)
        cert = ss.getpeercert()
        cn = ""
        for rdn in cert.get("subject", ()):
            for k, v in rdn:
                if k == "commonName":
                    cn = v
        sans = [v for k, v in cert.get("subjectAltName", ()) if k == "DNS"][:4]
        t1 = time.perf_counter()
        ss.sendall(f"GET / HTTP/1.1\r\nHost: {host}\r\nUser-Agent: FreeConnect\r\n"
                   f"Connection: close\r\n\r\n".encode())
        data = ss.recv(96)
        ms = (time.perf_counter() - t1) * 1000
        code = data.split(b" ")[1][:3].decode(errors="replace") if b" " in data else "?"
        return (f"OK {code} | TCP {connect_ms:.0f}мс, ответ {ms:.0f}мс | "
                f"CN={cn} SAN={sans}")
    except ssl.SSLCertVerificationError as e:
        return f"СЕРТИФИКАТ НЕ СХОДИТСЯ: {str(e)[:60]}"
    except Exception as e:  # noqa: BLE001
        return f"{type(e).__name__}: {str(e)[:60]}"
    finally:
        try:
            s.close()
        except Exception:  # noqa: BLE001
            pass


def main() -> None:
    print("=== 1. Прямой доступ (без hosts) ===")
    for host in PINS:
        print(f"  {host:18} DNS={resolve(host):16} {https_via(host, None)}")
    print()
    print("=== 2. Через IP-шлюз GeoHide (как будет с hosts) ===")
    for host, ip in PINS.items():
        print(f"  {host:18} -> {ip:16} {https_via(host, ip)}")


if __name__ == "__main__":
    main()
