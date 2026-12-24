# -*- coding: utf-8 -*-
"""Замена активных фейков — как «Replace Active Fakes» в zapret 2.0.0.

В zapret 2.0.0 winws2 берёт пакеты-обманки по именам блоков из `lua/blobs.lua`:
  ACTIVE_DISCORD → bin/ACTIVE_DISCORD_UDP.bin
  ACTIVE_GAME    → bin/ACTIVE_GAME_UDP.bin
Поэтому «сменить фейк» = скопировать выбранный .bin на место ACTIVE-файла
(ровно так это делает service.bat → 8. Replace Active Fakes).

Выбор определяется по хешу содержимого ACTIVE-файла — что реально сейчас стоит.
"""
from __future__ import annotations

import hashlib
import struct
from pathlib import Path

from . import paths

DISCORD_TARGET = "ACTIVE_DISCORD_UDP.bin"
GAME_TARGET = "ACTIVE_GAME_UDP.bin"

_LABELS = {
    "quic_initial_www_google_com.bin": "QUIC · google.com",
    "quic_initial_www_google_com_2.bin": "QUIC · google.com (2)",
    "quic_initial_www_google_com_3.bin": "QUIC · google.com (3)",
    "quic_initial_steamcommunity_com.bin": "QUIC · steamcommunity.com",
    "quic_initial_steam_chat_com.bin": "QUIC · steam-chat.com",
    "quic_initial_steamstatic_com.bin": "QUIC · steamstatic.com",
    "quic_initial_rutube_ru.bin": "QUIC · rutube.ru",
    "quic_initial_4pda_to.bin": "QUIC · 4pda.to",
    "quic_initial_4pda.to.bin": "QUIC · 4pda.to",
    "quic_initial_5ka_ru.bin": "QUIC · 5ka.ru",
    "quic_initial_lemana_pro.bin": "QUIC · lemana.pro",
    "quic_initial_tencent_com.bin": "QUIC · tencent.com",
    "stun.bin": "STUN (binding request)",
    "stun2.bin": "STUN (binding request, альтернативный)",
    "tls_clienthello_www_google_com.bin": "TLS · google.com",
    "tls_clienthello_www_google_com_2.bin": "TLS · google.com (2)",
    "tls_clienthello_www_google_com_3.bin": "TLS · google.com (3)",
    "tls_clienthello_max_ru.bin": "TLS · max.ru",
    "tls_clienthello_5ka_ru.bin": "TLS · 5ka.ru",
    "tls_clienthello_www_sferum_ru.bin": "TLS · sferum.ru",
    "tls_clienthello_4pda_to.bin": "TLS · 4pda.to",
    "tls_clienthello_sochi_park.bin": "TLS · sochi.park",
    "tls_clienthello_awswaf_com.bin": "TLS · awswaf.com",
    "tls_clienthello_steam_chat_com.bin": "TLS · steam-chat.com",
    "tls_clienthello_steamstatic_com.bin": "TLS · steamstatic.com",
    "tls_clienthello_teamspeak_com.bin": "TLS · teamspeak.com",
}


def _kind(data: bytes) -> str:
    if len(data) < 8:
        return "?"
    if data[0] == 0x16 and len(data) > 2 and data[1] == 3:
        return "tls"
    if data[0] & 0xC0 == 0xC0:
        return "quic"
    try:
        if struct.unpack("!H", data[0:2])[0] in (1, 3) and data[4:8] == bytes.fromhex("2112a442"):
            return "stun"
    except struct.error:
        pass
    return "bin"


def label(name: str) -> str:
    return _LABELS.get(name, name.replace(".bin", ""))


def available() -> list[dict]:
    """Все фейки из runtime/bin (кроме самих ACTIVE-файлов и бэкапов)."""
    out: list[dict] = []
    bin_dir = paths.BIN_DIR
    if not bin_dir.is_dir():
        return out
    for p in sorted(bin_dir.glob("*.bin")):
        if p.name.startswith("ACTIVE_") or ".bak" in p.name:
            continue
        try:
            data = p.read_bytes()
        except OSError:
            continue
        out.append({"name": p.name, "label": label(p.name), "kind": _kind(data),
                    "size": len(data)})
    return out


def _sha(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return ""


def _current(target: str) -> str:
    """Имя файла, содержимое которого сейчас лежит в ACTIVE-файле (по хешу)."""
    h = _sha(paths.BIN_DIR / target)
    if not h:
        return ""
    for item in available():
        if _sha(paths.BIN_DIR / item["name"]) == h:
            return item["name"]
    return ""


def state() -> dict:
    return {"discord": _current(DISCORD_TARGET), "game": _current(GAME_TARGET),
            "items": available()}


def _valid(name: str) -> str:
    name = (name or "").strip()
    if not name or Path(name).name != name:
        return ""
    if name.startswith("ACTIVE_"):
        return ""
    return name if (paths.BIN_DIR / name).is_file() else ""


def save(discord: str = "", game: str = "") -> dict:
    """Ставит выбранные фейки на место ACTIVE_DISCORD/ACTIVE_GAME (как в zapret).

    Пустое значение = не трогать текущий. Перед первой заменой сохраняем исходник
    в .orig (на случай отката руками).
    """
    for target, chosen in ((DISCORD_TARGET, _valid(discord)), (GAME_TARGET, _valid(game))):
        if not chosen:
            continue
        src = paths.BIN_DIR / chosen
        dst = paths.BIN_DIR / target
        try:
            if src.resolve() == dst.resolve():
                continue
            orig = dst.with_name(dst.name + ".orig")
            if not orig.exists() and dst.is_file():
                orig.write_bytes(dst.read_bytes())
            dst.write_bytes(src.read_bytes())
        except OSError:
            continue
    return state()
