# -*- coding: utf-8 -*-
"""Cloudflare WARP через AmneziaWG-обфускацию (mihomo) — автонастройка без участия пользователя.

Почему mihomo, а не sing-box: обычный WireGuard до WARP на сетях с ТСПУ режется
(handshake без ответа на всех портах), а AmneziaWG-обфускация (junk-пакеты jc/jmin/jmax
+ маскировка первого пакета под QUIC i1) проходит. mihomo (Clash.Meta) умеет
amnezia-wg-option; у sing-box этого нет.

Схема:
  1. Генерим X25519-ключ, регистрируем устройство через Android-API 1.1.1.1
     (POST https://api.cloudflareclient.com/v0a5641/reg), включаем warp_enabled.
  2. Из ответа берём peer public_key, адрес интерфейса и endpoint.
  3. Поднимаем mihomo с TUN-инбаундом и wireguard-прокси с amnezia-wg-option;
     весь трафик (rules MATCH,WARP) идёт через Cloudflare.
Пользователь только ставит тумблер «Cloudflare WARP» в настройках.
"""
from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import time
import random
import urllib.request

from . import paths

API = "https://api.cloudflareclient.com/v0a5641"
UA = "1.1.1.1/6.38.9-5641 (Android 16.0.0)"
CFVER = "a-6.38.9-5641"
CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0

# Маска первого пакета (QUIC Initial) из шаблона генератора WARP-конфигов.
I1 = "<b 0xc800000001018800002b45615e996de27ff5ec5f583061ab38eac69fd8fec356802847cd1c7c15a87402bb0a433d4054defedc066e>"

# Порядок перебора endpoint'ов (проверенный 162.159.192.1:4500 + запасные).
CANDIDATES = [
    ("162.159.192.1", 4500),
    ("162.159.192.1", 2408),
    ("162.159.192.8", 2408),
    ("162.159.195.1", 4500),
]

# Пул endpoint'ов как у генератора (префиксы x порты) — используется, если базовые не ответили.
PREFIXES = ["162.159.192.", "162.159.195.", "8.6.112.", "8.34.70.", "8.34.146.", "8.35.211.",
            "8.39.125.", "8.39.204.", "8.39.214.", "8.47.69.",
            "188.114.96.", "188.114.97.", "188.114.98.", "188.114.99."]
PORTS = [500, 854, 859, 864, 878, 880, 890, 891, 894, 903, 908, 928, 934, 939, 942, 943, 945, 946,
         955, 968, 987, 988, 1002, 1010, 1014, 1018, 1070, 1074, 1180, 1387, 1701, 1843, 2371, 2408,
         2506, 3138, 3476, 3581, 3854, 4177, 4198, 4233, 4500, 5279, 5956, 7103, 7152, 7156, 7281,
         7559, 8319, 8742, 8854, 8886]

# API генератора warp-generation-config.github.io: отдаёт свежие ключи WARP.
FRESH_API_URLS = [
    "https://warp-workers.warp-api.cfd",
    "https://warp-sub.warp-api.cfd",
    "https://warp-vercel-chi.warp-api.cfd",
    "https://warp-vercel-murex.warp-api.cfd",
    "https://warp-netlify.warp-api.cfd",
]

_progress = {"phase": "idle", "detail": ""}

_proc = None
_logf = None


def _log(msg: str) -> None:
    print(msg, flush=True)


def progress() -> dict:
    return dict(_progress)


def pool_endpoints(n: int = 10) -> list:
    """Случайные endpoint'ы из пула генератора (префикс + случайный последний октет 1-10, порт из списка)."""
    out, seen = [], set(CANDIDATES)
    guard = 0
    while len(out) < n and guard < 500:
        guard += 1
        host = random.choice(PREFIXES) + str(random.randint(1, 10))
        port = random.choice(PORTS)
        if (host, port) in seen:
            continue
        seen.add((host, port))
        out.append((host, port))
    return out


def fetch_fresh_config(log=_log):
    """Свежий конфиг WARP из API генератора (как кнопка генерации на сайте). None — не вышло."""
    for u in FRESH_API_URLS:
        try:
            req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0", "X-Client": "WARP"})
            d = json.loads(urllib.request.urlopen(req, timeout=12).read())
            if d.get("privKey") and d.get("peer_pub") and d.get("client_ipv4"):
                log("warp: свежий конфиг получен из %s" % u.split("//")[1])
                _progress.update(phase="fresh", detail="Получен свежий конфиг — пробую…")
                return {"private_key": d["privKey"], "peer_public_key": d["peer_pub"],
                        "address_v4": d["client_ipv4"], "address_v6": d.get("client_ipv6", ""),
                        "endpoint_ip": "162.159.192.1", "endpoint_port": 4500,
                        "created": int(time.time()), "fresh_from": u}
        except Exception:  # noqa: BLE001
            continue
    return None


def _headers(token: str | None = None) -> dict:
    h = {"User-Agent": UA, "CF-Client-Version": CFVER,
         "Content-Type": "application/json; charset=UTF-8", "Accept": "application/json"}
    if token:
        h["Authorization"] = "Bearer " + token
    return h


def _gen_keypair() -> tuple[str, str]:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

    priv = X25519PrivateKey.generate()
    priv_raw = priv.private_bytes(serialization.Encoding.Raw,
                                  serialization.PrivateFormat.Raw,
                                  serialization.NoEncryption())
    pub_raw = priv.public_key().public_bytes(serialization.Encoding.Raw,
                                              serialization.PublicFormat.Raw)
    return base64.b64encode(priv_raw).decode(), base64.b64encode(pub_raw).decode()


def register(timeout: float = 30.0) -> dict:
    """Регистрирует новое WARP-устройство, возвращает сохраняемый словарь."""
    _progress.update(phase="register", detail="Регистрирую устройство в Cloudflare…")
    priv_b64, pub_b64 = _gen_keypair()
    body = {
        "fcm_token": "", "install_id": "", "key": pub_b64, "locale": "en_US",
        "model": "PC", "tos": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime()),
        "serial_number": "", "os_version": "16.0.0", "key_type": "curve25519",
        "tunnel_type": "wireguard",
    }
    req = urllib.request.Request(API + "/reg", data=json.dumps(body).encode(),
                                 headers=_headers(), method="POST")
    d = json.loads(urllib.request.urlopen(req, timeout=timeout).read())

    # Включаем WARP на аккаунте (как делает приложение 1.1.1.1)
    try:
        req2 = urllib.request.Request(API + "/reg/" + str(d["id"]),
                                      data=json.dumps({"warp_enabled": True}).encode(),
                                      headers=_headers(d.get("token", "")), method="PATCH")
        urllib.request.urlopen(req2, timeout=timeout).read()
    except Exception:  # noqa: BLE001
        pass

    peers = (d.get("config") or {}).get("peers") or []
    if not peers:
        raise RuntimeError("WARP: в ответе нет peer")
    peer = peers[0]
    ep = peer.get("endpoint") or {}
    v4 = str(ep.get("v4") or "")
    host_ip = v4.split(":")[0] if v4 else ""
    if not host_ip:
        host_host = str(ep.get("host") or "")
        host_ip = host_host.split(":")[0] if host_host else ""
    port = 2408
    try:
        if ep.get("ports"):
            port = int(ep["ports"][0])
    except Exception:  # noqa: BLE001
        pass
    ifaces = ((d.get("config") or {}).get("interface") or {}).get("addresses") or {}
    return {
        "device_id": d.get("id", ""),
        "token": d.get("token", ""),
        "private_key": priv_b64,
        "peer_public_key": peer.get("public_key", ""),
        "address_v4": ifaces.get("v4", ""),
        "address_v6": ifaces.get("v6", ""),
        "endpoint_ip": host_ip,
        "endpoint_port": port,
        "created": int(time.time()),
    }


def ensure_config(cfg: dict, log=_log) -> dict:
    """Возвращает конфиг WARP из cfg или регистрирует новый (сохраняя в cfg)."""
    w = cfg.get("warp")
    if isinstance(w, dict) and w.get("private_key") and w.get("peer_public_key") \
            and w.get("address_v4"):
        return w
    log("warp: регистрирую устройство в Cloudflare…")
    w = register()
    cfg["warp"] = w
    log("warp: устройство зарегистрировано (endpoint %s:%s)"
        % (w.get("endpoint_ip"), w.get("endpoint_port")))
    return w


def build_mihomo_config(w: dict, host: str, port: int) -> str:
    """YAML для mihomo: TUN -> wireguard c amnezia-wg-option -> весь трафик в WARP."""
    v4 = str(w.get("address_v4") or "172.16.0.2")
    v6 = str(w.get("address_v6") or "")
    ipv6_line = ("    ipv6: %s\n" % v6) if v6 else ""
    return (
        "mixed-port: 7890\n"
        "allow-lan: false\n"
        "mode: rule\n"
        "log-level: warning\n"
        "ipv6: false\n"
        "\n"
        "dns:\n"
        "  enable: true\n"
        "  listen: 127.0.0.1:1053\n"
        "  nameserver:\n"
        "    - 1.1.1.1\n"
        "  proxy-server-nameserver:\n"
        "    - 1.1.1.1\n"
        "\n"
        "tun:\n"
        "  enable: true\n"
        "  stack: system\n"
        "  auto-route: true\n"
        "  auto-detect-interface: true\n"
        "  strict-route: false\n"
        "  dns-hijack:\n"
        "    - any:53\n"
        "\n"
        "proxies:\n"
        "  - name: WARP\n"
        "    type: wireguard\n"
        "    server: %s\n"
        "    port: %d\n"
        "    ip: %s\n"
        "%s"
        "    private-key: %s\n"
        "    public-key: %s\n"
        "    allowed-ips: ['0.0.0.0/0']\n"
        "    udp: true\n"
        "    mtu: 1280\n"
        "    remote-dns-resolve: true\n"
        "    dns: [1.1.1.1, 1.0.0.1]\n"
        "    amnezia-wg-option:\n"
        "      version: 3\n"
        "      jc: 6\n"
        "      jmin: 10\n"
        "      jmax: 50\n"
        "      i1: %s\n"
        "\n"
        "rules:\n"
        "  - MATCH,WARP\n"
    ) % (host, int(port), v4, ipv6_line, w.get("private_key", ""),
         w.get("peer_public_key", ""), I1)


def _exe():
    return paths.BIN_DIR / "mihomo.exe"


def is_running() -> bool:
    global _proc
    p = _proc
    return p is not None and p.poll() is None


def _start_once(w: dict, host: str, port: int, log=_log) -> tuple[bool, str]:
    global _proc, _logf
    exe = _exe()
    if not exe.is_file():
        return False, "mihomo.exe не найден в runtime/bin"
    try:
        paths.ensure_dirs()
        cfg_path = paths.RUNTIME_DIR / "warp.yaml"
        cfg_path.write_text(build_mihomo_config(w, host, port), encoding="utf-8")
        try:
            _logf = open(paths.LOG_DIR / "warp.log", "ab")
        except Exception:  # noqa: BLE001
            _logf = None
        _proc = subprocess.Popen(
            [str(exe), "-d", str(paths.RUNTIME_DIR), "-f", str(cfg_path)],
            cwd=str(paths.BIN_DIR),
            stdout=(_logf or subprocess.DEVNULL), stderr=subprocess.STDOUT,
            creationflags=CREATE_NO_WINDOW,
        )
        time.sleep(1.0)
        if _proc.poll() is not None:
            code = _proc.returncode
            _proc = None
            return False, "mihomo завершился (код %s) — см. logs/warp.log" % code
        return True, ""
    except Exception as e:  # noqa: BLE001
        return False, "warp: не удалось запустить — %s" % e


def probe(timeout: float = 2.0) -> bool:
    """Проверка, что трафик реально идёт через WARP (cloudflare trace -> warp=on)."""
    try:
        with urllib.request.urlopen("https://www.cloudflare.com/cdn-cgi/trace", timeout=timeout) as r:
            txt = r.read(4000).decode("utf-8", "ignore")
        return "warp=on" in txt
    except Exception:  # noqa: BLE001
        return False


def _try_endpoints(w: dict, endpoints: list, log=_log, window: float = 3.0) -> bool:
    """Перебирает endpoint'ы: запускает mihomo и ждёт warp=on (до window сек на каждый)."""
    for host, port in endpoints:
        _progress.update(phase="try", detail="Пробую %s:%d…" % (host, port))
        ok, err = _start_once(w, host, port, log)
        if not ok:
            continue
        t0 = time.time()
        ready = False
        while time.time() - t0 < window:
            if not is_running():
                break
            if probe(1.5):
                ready = True
                break
            time.sleep(0.25)
        if ready:
            log("warp: подключён через %s:%d" % (host, port))
            _progress.update(phase="connected", detail="Подключено через %s:%d" % (host, port))
            return True
        stop()
        log("warp: %s:%d не ответил — пробую следующий" % (host, port))
    return False


def start(w: dict, log=_log) -> tuple[bool, str]:
    """Запускает mihomo (AmneziaWG-WARP): базовые endpoint'ы, затем пул генератора."""
    global _proc
    if is_running():
        return True, ""
    _progress.update(phase="connecting", detail="Подключаюсь к Cloudflare WARP…")
    if _try_endpoints(w, CANDIDATES, log):
        return True, ""
    pool = pool_endpoints(10)
    log("warp: базовые endpoint'ы не ответили — пробую пул генератора (%d шт.)" % len(pool))
    if _try_endpoints(w, pool, log):
        return True, ""
    _progress.update(phase="failed", detail="WARP не подключился — все endpoint'ы не ответили")
    return False, "WARP не подключился: ни один endpoint не ответил. Обход оставлен как был."


def stop() -> None:
    global _proc, _logf
    p = _proc
    _proc = None
    if p is not None and p.poll() is None:
        try:
            p.terminate()
            try:
                p.wait(timeout=4)
            except Exception:  # noqa: BLE001
                p.kill()
        except Exception:  # noqa: BLE001
            pass
    try:
        if _logf is not None:
            _logf.close()
    except Exception:  # noqa: BLE001
        pass
    _logf = None
