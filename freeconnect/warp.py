# -*- coding: utf-8 -*-
"""Cloudflare WARP — бесплатный WireGuard-туннель (как wgcf), автонастройка без участия пользователя.

Схема:
  1. Генерим X25519-ключ, регистрируем устройство через Android-API 1.1.1.1
     (POST https://api.cloudflareclient.com/v0a5641/reg), включаем warp_enabled.
  2. Из ответа берём peer public_key, адрес интерфейса и endpoint.
  3. Поднимаем sing-box (он в комплекте) с TUN-инбаундом и wireguard-endpoint'ом;
     весь трафик (route.final=warp) идёт через Cloudflare.
Пользователь только ставит тумблер «Cloudflare WARP» в настройках.
"""
from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import time
import urllib.request

from . import paths

API = "https://api.cloudflareclient.com/v0a5641"
UA = "1.1.1.1/6.38.9-5641 (Android 16.0.0)"
CFVER = "a-6.38.9-5641"
TUN_NAME = "warp0"
CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0

_proc = None
_logf = None


def _log(msg: str) -> None:
    print(msg, flush=True)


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
            and w.get("endpoint_ip") and w.get("address_v4"):
        return w
    log("warp: регистрирую устройство в Cloudflare…")
    w = register()
    cfg["warp"] = w
    log("warp: устройство зарегистрировано (endpoint %s:%s)"
        % (w.get("endpoint_ip"), w.get("endpoint_port")))
    return w


def build_singbox_config(w: dict) -> dict:
    """Конфиг sing-box 1.13: TUN -> wireguard endpoint (весь трафик в WARP)."""
    return {
        "log": {"level": "warn"},
        "dns": {"servers": [{"tag": "cf", "type": "udp", "server": "1.1.1.1"}], "final": "cf"},
        "inbounds": [{
            "type": "tun", "tag": "tun-in", "interface_name": TUN_NAME,
            "address": ["172.19.0.1/30"], "auto_route": True,
            "strict_route": False, "stack": "system",
        }],
        "endpoints": [{
            "type": "wireguard", "tag": "warp", "mtu": 1280,
            "address": [str(w.get("address_v4") or "172.16.0.2") + "/32"],
            "private_key": w.get("private_key", ""),
            "peers": [{
                "address": w.get("endpoint_ip", ""),
                "port": int(w.get("endpoint_port") or 2408),
                "public_key": w.get("peer_public_key", ""),
                "allowed_ips": ["0.0.0.0/0", "::/0"],
            }],
        }],
        "route": {
            "rules": [], "final": "warp", "auto_detect_interface": True,
            "default_domain_resolver": {"server": "cf"},
        },
    }


def _singbox_exe():
    return paths.BIN_DIR / "sing-box.exe"


def is_running() -> bool:
    global _proc
    p = _proc
    return p is not None and p.poll() is None


def start(w: dict, log=_log) -> tuple[bool, str]:
    """Запускает sing-box с WARP-конфигом. Возвращает (ok, error)."""
    global _proc, _logf
    if is_running():
        return True, ""
    exe = _singbox_exe()
    if not exe.is_file():
        return False, "sing-box не найден (нет в рантайме)"
    try:
        paths.ensure_dirs()
        cfg_path = paths.RUNTIME_DIR / "warp.json"
        cfg_path.write_text(json.dumps(build_singbox_config(w), ensure_ascii=False, indent=1),
                            encoding="utf-8")
        try:
            _logf = open(paths.LOG_DIR / "warp.log", "wb")
        except Exception:  # noqa: BLE001
            _logf = None
        _proc = subprocess.Popen(
            [str(exe), "run", "-c", str(cfg_path)],
            cwd=str(paths.BIN_DIR),
            stdout=(_logf or subprocess.DEVNULL), stderr=subprocess.STDOUT,
            creationflags=CREATE_NO_WINDOW,
        )
        time.sleep(2.0)
        if _proc.poll() is not None:
            code = _proc.returncode
            _proc = None
            return False, f"sing-box завершился (код {code}) — см. logs/warp.log"
        log("warp: sing-box запущен (TUN %s)" % TUN_NAME)
        return True, ""
    except Exception as e:  # noqa: BLE001
        return False, f"warp: не удалось запустить — {e}"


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


def probe(timeout: float = 8.0) -> bool:
    """Проверка, что трафик реально идёт через WARP (cloudflare trace -> warp=on)."""
    import urllib.request as _u
    try:
        with _u.urlopen("https://www.cloudflare.com/cdn-cgi/trace", timeout=timeout) as r:
            txt = r.read(4000).decode("utf-8", "ignore")
        return "warp=on" in txt
    except Exception:  # noqa: BLE001
        return False
