# -*- coding: utf-8 -*-
"""Замена активных фейков — аналог пункта «Replace active fakes» из zapret 1.10.4.

В zapret это меню в service.bat: человек сам выбирает, какой пакет-обманка
подставлять для Discord и для игрового фильтра, если стандартный перестал
работать (например, Discord начинает показывать пинг 5000 — DPI начал распознавать
конкретный фейк, и его надо сменить на другой).

Мы даём то же самое в настройках приложения:
  * `fake_discord`  — файл для --dpi-desync-fake-discord / --dpi-desync-fake-stun;
  * `fake_game_udp` — файл для --dpi-desync-fake-unknown-udp в игровой секции.
Пустое значение = «как в стратегии» (ничего не переопределяем).
"""
from __future__ import annotations

import struct
from pathlib import Path

from . import config, paths

DISCORD_KEY = "fake_discord"
GAME_KEY = "fake_game_udp"

# Человекочитаемые подписи: по имени файла понятно, что это за пакет.
_LABELS = {
    "quic_initial_www_google_com.bin": "QUIC · google.com",
    "quic_initial_steamcommunity_com.bin": "QUIC · steamcommunity.com",
    "quic_initial_rutube_ru.bin": "QUIC · rutube.ru",
    "quic_initial_4pda.to.bin": "QUIC · 4pda.to",
    "quic_initial_4pda_to.bin": "QUIC · 4pda.to",
    "quic_initial_5ka_ru.bin": "QUIC · 5ka.ru",
    "quic_initial_dbankcloud_ru.bin": "QUIC · dbankcloud.ru",
    "quic_initial_tencent_com.bin": "QUIC · tencent.com",
    "stun.bin": "STUN (binding request)",
    "stun2.bin": "STUN (binding request, альтернативный)",
    "tls_clienthello_www_google_com.bin": "TLS · google.com",
    "tls_clienthello_max_ru.bin": "TLS · max.ru",
    "tls_clienthello_5ka_ru.bin": "TLS · 5ka.ru",
    "tls_clienthello_www_sferum_ru.bin": "TLS · sferum.ru",
    "tls_clienthello_4pda_to.bin": "TLS · 4pda.to",
    "tls_clienthello_sochi_park.bin": "TLS · sochi.park",
    "ACTIVE_DISCORD_UDP.bin": "активный фейк Discord (сейчас)",
    "ACTIVE_GAME_UDP.bin": "активный фейк игры (сейчас)",
}


def _kind(data: bytes) -> str:
    """Определяет тип пакета — для подписи в списке."""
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
    """Список фейков из runtime/bin с подписями и типом."""
    out: list[dict] = []
    bin_dir = paths.BIN_DIR
    if not bin_dir.is_dir():
        return out
    for p in sorted(bin_dir.glob("*.bin")):
        try:
            data = p.read_bytes()
        except OSError:
            continue
        out.append({
            "name": p.name,
            "label": label(p.name),
            "kind": _kind(data),
            "size": len(data),
        })
    return out


def state() -> dict:
    """Текущие выбранные фейки + список доступных."""
    cfg = config.load()
    return {
        "discord": str(cfg.get(DISCORD_KEY) or ""),
        "game": str(cfg.get(GAME_KEY) or ""),
        "items": available(),
    }


def _valid(name: str) -> str:
    """Пустое имя разрешено (значит «как в стратегии»); иначе файл должен существовать."""
    name = (name or "").strip()
    if not name:
        return ""
    if Path(name).name != name:          # запрещаем пути, только имя файла
        return ""
    return name if (paths.BIN_DIR / name).is_file() else ""


def save(discord: str, game: str) -> dict:
    """Сохраняет выбор. Возвращает то же, что state()."""
    cfg = config.load()
    cfg[DISCORD_KEY] = _valid(discord)
    cfg[GAME_KEY] = _valid(game)
    config.save(cfg)
    return state()


def overrides() -> tuple[str, str]:
    """(фейк Discord, фейк игры) из конфига; пустая строка = не переопределять."""
    cfg = config.load()
    return _valid(cfg.get(DISCORD_KEY) or ""), _valid(cfg.get(GAME_KEY) or "")
