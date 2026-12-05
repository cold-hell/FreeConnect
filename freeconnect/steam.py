# -*- coding: utf-8 -*-
"""Режим «Steam / Dota без обхода».

Проблема (жалоба пользователя): с включённым обходом Dota 2 иногда теряет связь
со Steam («нет связи со steam»), не грузятся история игр и руководства; без обхода
всё в порядке, переключение игрового фильтра не помогает.

Причина: Steam использует Valve-диапазоны и Akamai (SDR-релеи, клиент, веб).
Часть этих адресов попадает в `ipset-all.txt`, и тогда winws применяет к ним
десинк: поддельные пакеты ломают SDR-сессию и TLS к Akamai — Steam считает, что
связи нет.

Решение — вырезать трафик Valve/Akamai из обхода через `ipset-exclude-user.txt`
(его не перезаписывает обновление списков). FACEIT это не затрагивает: их серверы
на Hetzner/Datacamp (65.108.x, 212.102.x, 157.90.x), а не на Valve/Akamai.

Блок помечен комментариями, поэтому включается/выключается без потерь и виден
человеку в файле.
"""
from __future__ import annotations

from pathlib import Path

from . import config, paths

MARK_BEGIN = "# >>> FreeConnect: Steam/Dota без обхода >>>"
MARK_END = "# <<< FreeConnect: Steam/Dota без обхода <<<"

# Valve (AS32590) — игровые серверы Dota/CS, Steam Datagram Relay, клиент Steam.
VALVE_RANGES = (
    "155.133.224.0/19",
    "162.254.192.0/18",
    "185.25.180.0/22",
    "45.121.184.0/22",
    "103.10.124.0/23",
    "103.28.54.0/23",
    "146.66.152.0/21",
    "192.69.96.0/22",
    "205.196.6.0/24",
    "208.64.200.0/22",
    "193.84.64.0/19",
    "5.175.161.0/24",
    "162.254.128.0/18",
    "155.133.192.0/19",
)

# Akamai (2.16.0.0/13) — через него Steam раздаёт клиент, веб и часть SDR-релеев.
# Именно эти адреса чаще всего и попадают в ipset-all.
AKAMAI_RANGES = ("2.16.0.0/13",)

SETTING = "steam_passthrough"


def _ipset_user() -> Path:
    return paths.LISTS_DIR / "ipset-exclude-user.txt"


def ranges() -> list[str]:
    return list(VALVE_RANGES) + list(AKAMAI_RANGES)


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    tmp.replace(path)


def _strip_block(text: str) -> str:
    """Убирает наш блок (если он есть), не трогая остальные строки."""
    lines = text.splitlines()
    out: list[str] = []
    inside = False
    for line in lines:
        stripped = line.strip()
        if stripped == MARK_BEGIN:
            inside = True
            continue
        if stripped == MARK_END:
            inside = False
            continue
        if inside:
            continue
        out.append(line)
    while out and not out[-1].strip():
        out.pop()
    return "\n".join(out) + "\n" if out else ""


def is_enabled() -> bool:
    """Включён ли режим — по конфигу И по наличию блока в файле."""
    try:
        if not config.load().get(SETTING, True):
            return False
    except Exception:  # noqa: BLE001
        pass
    return MARK_BEGIN in _read(_ipset_user())


def apply(enabled: bool, log=None) -> int:
    """Включает/выключает блок. Возвращает число добавленных диапазонов."""
    path = _ipset_user()
    text = _strip_block(_read(path))
    if not enabled:
        _write(path, text)
        if log:
            log("steam: исключения Valve/Akamai убраны из обхода")
        return 0
    lines = [MARK_BEGIN] + list(ranges()) + [MARK_END]
    body = text.rstrip("\n")
    new_text = (body + ("\n" if body else "") + "\n".join(lines) + "\n")
    _write(path, new_text)
    if log:
        log(f"steam: трафик Valve/Akamai вне обхода ({len(ranges())} диапазонов)")
    return len(ranges())


def ensure(log=None) -> int:
    """Приводит файл в соответствие с настройкой (вызывается на старте)."""
    want = True
    try:
        want = bool(config.load().get(SETTING, True))
    except Exception:  # noqa: BLE001
        want = True
    have = MARK_BEGIN in _read(_ipset_user())
    if want == have:
        return 0
    return apply(want, log=log)
