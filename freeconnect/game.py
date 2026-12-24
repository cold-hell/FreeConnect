# -*- coding: utf-8 -*-
"""Игровой фильтр — перенос того, что делает zapret для EU-серверов.

Как это работает в zapret (проверено на живой машине):
  1. `service.bat` → «Update IPSet List» заполняет `lists\\ipset-all.txt`
     (≈33 000 подсетей из `.service/ipset-service.txt`);
  2. в `service.bat` включается **Game Filter** — тогда winws получает
     `--wf-udp=...,1024-65535` и игровую секцию
     `--filter-udp=1024-65535 --ipset=ipset-all.txt ...`;
  3. в игровой секции важна **форма пакета-обманки**: с QUIC-инициализацией
     (прежний `ACTIVE_GAME_UDP.bin`) сервер не открывается, а со
     **STUN binding request** (как в `stun2.bin`) — открывается.

Поэтому здесь три вещи:
  * `ensure_game_fake()` — кладёт STUN-пакет в `bin\\ACTIVE_GAME_UDP.bin`;
  * `ensure_ipset()` — наполняет `lists\\ipset-all.txt` (из сборки без сети);
  * `update_ipset()` — тянет свежий список из репозитория zapret (раз в сутки).
Без любого из трёх игровая секция либо не срабатывает, либо не помогает.
"""
from __future__ import annotations

import ipaddress
import time
import urllib.request
from pathlib import Path

from . import paths

IPSET_URL = ("https://raw.githubusercontent.com/Flowseal/zapret-discord-youtube/"
             "refs/heads/main/.service/ipset-service.txt")
MIN_ENTRIES = 1000          # меньше — считаем список пустым/битым
UPDATE_INTERVAL_H = 24
META_NAME = "ipset_checked.txt"

STUN_MAGIC = bytes.fromhex("2112a442")


def is_stun(data: bytes) -> bool:
    """STUN binding request: тип 0x0001/0x0003 и magic cookie 2112A442."""
    if len(data) < 20:
        return False
    return data[0:2] in (b"\x00\x01", b"\x00\x03") and data[4:8] == STUN_MAGIC


def game_fake_path() -> Path:
    return paths.BIN_DIR / "ACTIVE_GAME_UDP.bin"


def _is_quic(data: bytes) -> bool:
    return bool(data) and (data[0] & 0xC0) == 0xC0


def ensure_game_fake(log=None) -> bool:
    """Гарантирует, что игровой фейк — STUN. Возвращает True, если меняли файл."""
    fake = game_fake_path()
    try:
        current = fake.read_bytes() if fake.is_file() else b""
    except OSError:
        current = b""
    if is_stun(current):
        return False
    src = paths.BIN_DIR / "stun2.bin"
    try:
        data = src.read_bytes()
    except OSError:
        if log:
            log("game: нет stun2.bin — не могу поставить STUN-фейк")
        return False
    if not is_stun(data):
        if log:
            log("game: stun2.bin не является STUN-пакетом")
        return False
    try:
        fake.write_bytes(data)
    except OSError as e:
        if log:
            log(f"game: не удалось записать ACTIVE_GAME_UDP.bin: {e}")
        return False
    if log:
        was = "QUIC" if _is_quic(current) else ("STUN" if is_stun(current) else "неизвестно")
        log(f"game: игровой фейк заменён ({was} → STUN, {len(data)} б)")
    return True


def ipset_path() -> Path:
    return paths.LISTS_DIR / "ipset-all.txt"


# Режимы IPSet-фильтра (service.bat → IPSet Filter):
#   loaded — проверять IP по списку ipset-all.txt (обычный режим);
#   none   — одна заглушка TEST-NET: ни один IP не попадает под фильтр;
#   any    — пустой файл: под фильтр попадает ЛЮБОЙ IP (может ломать сайты).
IPSET_MODES = ("loaded", "none", "any")
IPSET_NONE_LINE = "203.0.113.113/32"


def backup_path() -> Path:
    return paths.LISTS_DIR / "ipset-all.txt.backup"


def ipset_mode() -> str:
    try:
        from . import config
        m = str(config.load().get("ipset_mode") or "loaded")
    except Exception:  # noqa: BLE001
        m = "loaded"
    return m if m in IPSET_MODES else "loaded"


def _count_text(text: str) -> int:
    return sum(1 for line in text.splitlines()
               if line.strip() and not line.strip().startswith("#")
               and _valid(line.strip()))


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    tmp.replace(path)


def apply_ipset_mode(mode: str | None = None, bundle_dir: Path | None = None, log=None) -> str:
    """Применяет режим IPSet-фильтра к lists/ipset-all.txt.

    Полный список всегда сохраняем в ipset-all.txt.backup — чтобы вернуться в loaded.
    """
    m = mode if mode in IPSET_MODES else ipset_mode()
    if m == "loaded":
        b = backup_path()
        try:
            if b.is_file():
                txt = b.read_text(encoding="utf-8", errors="replace")
                if _count_text(txt) >= MIN_ENTRIES:
                    _write_text(ipset_path(), txt)
                    return m
        except OSError:
            pass
        ensure_ipset(bundle_dir, log)
        return m

    # none / any: сначала сохраняем полный список, чтобы было что вернуть
    try:
        if backup_path().is_file():
            cur = backup_path().read_text(encoding="utf-8", errors="replace")
        else:
            cur = ""
    except OSError:
        cur = ""
    if _count_text(cur) < MIN_ENTRIES and count_entries() >= MIN_ENTRIES:
        try:
            backup_path().write_bytes(ipset_path().read_bytes())
        except OSError:
            pass
    if m == "none":
        _write_text(ipset_path(), IPSET_NONE_LINE + "\n")
    else:
        _write_text(ipset_path(), "")
    if log:
        log(f"game: IPSet-фильтр -> {m}")
    return m


def _meta_path() -> Path:
    return paths.LISTS_DIR / META_NAME


def parse_networks(text: str) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        try:
            net = str(ipaddress.ip_network(s, strict=False))
        except ValueError:
            continue
        if net in seen:
            continue
        seen.add(net)
        out.append(net)
    return out


def count_entries() -> int:
    try:
        text = ipset_path().read_text(encoding="utf-8", errors="replace")
    except OSError:
        return 0
    return _count_text(text)


def _valid(line: str) -> bool:
    try:
        ipaddress.ip_network(line, strict=False)
        return True
    except ValueError:
        return False


def _write_ipset(entries: list[str]) -> None:
    p = ipset_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    header = [
        "# FreeConnect: список подсетей для игрового фильтра.",
        f"# Подсетей: {len(entries)}. Обновлено: {time.strftime('%d.%m.%Y')}.",
        "# Источник: .service/ipset-service.txt из zapret (пункт «Update IPSet List»).",
        "",
    ]
    tmp = p.with_suffix(".tmp")
    tmp.write_text("\n".join(header + entries) + "\n", encoding="utf-8", newline="\n")
    tmp.replace(p)
    try:                       # эталон для режима loaded — держим в .backup
        backup_path().write_bytes(p.read_bytes())
    except OSError:
        pass


def ensure_ipset(bundle_dir: Path | None = None, log=None) -> int:
    """Если списка нет — кладём встроенный. Возвращает число подсетей."""
    if ipset_mode() != "loaded":
        return count_entries()        # none/any: список намеренно «пустой»
    if count_entries() >= MIN_ENTRIES:
        return count_entries()
    src = (bundle_dir or (paths.APP_HOME / "data")) / "ipset-all.txt"
    try:
        entries = parse_networks(src.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        entries = []
    if len(entries) < MIN_ENTRIES:
        if log:
            log("game: встроенного ipset нет — игровая секция работать не будет")
        return count_entries()
    try:
        _write_ipset(entries)
    except OSError as e:
        if log:
            log(f"game: не записался ipset: {e}")
        return count_entries()
    if log:
        log(f"game: установлен встроенный ipset ({len(entries)} подсетей)")
    return len(entries)


def last_check() -> float:
    try:
        return float(_meta_path().read_text(encoding="utf-8").strip() or 0)
    except (OSError, ValueError):
        return 0.0


def _set_last_check() -> None:
    try:
        paths.LISTS_DIR.mkdir(parents=True, exist_ok=True)
        _meta_path().write_text(f"{int(time.time())}\n", encoding="utf-8")
    except OSError:
        pass


def update_ipset(log=None, force: bool = False, timeout: float = 30.0) -> dict:
    """Скачивает свежий список. Без сети оставляет текущий."""
    def _log(m: str) -> None:
        if log:
            try:
                log(m)
            except Exception:  # noqa: BLE001
                pass

    if ipset_mode() != "loaded":
        return {"skipped": True, "changed": False, "entries": count_entries(),
                "error": ""}
    if not force:
        age_h = (time.time() - last_check()) / 3600.0
        if age_h < UPDATE_INTERVAL_H:
            return {"skipped": True, "changed": False, "entries": count_entries(),
                    "error": ""}

    res = {"skipped": False, "changed": False, "entries": count_entries(), "error": ""}
    try:
        req = urllib.request.Request(IPSET_URL, headers={"User-Agent": "FreeConnect"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            text = r.read().decode("utf-8", "replace")
        entries = parse_networks(text)
    except Exception as e:  # noqa: BLE001
        res["error"] = f"источник недоступен: {type(e).__name__}"
        _log(f"game: {res['error']} — работаю на текущем списке")
        return res

    if len(entries) < MIN_ENTRIES:
        res["error"] = f"мало подсетей: {len(entries)}"
        _log(f"game: {res['error']} — не применяю")
        return res

    try:
        _write_ipset(entries)
    except OSError as e:
        res["error"] = f"не записался файл: {e}"
        return res

    _set_last_check()
    res["changed"] = True
    res["entries"] = len(entries)
    _log(f"game: ipset обновлён — {len(entries)} подсетей")
    return res


def status() -> dict:
    fake = game_fake_path()
    try:
        fake_data = fake.read_bytes() if fake.is_file() else b""
    except OSError:
        fake_data = b""
    ts = last_check()
    return {
        "fake_stun": is_stun(fake_data),
        "fake_size": len(fake_data),
        "entries": count_entries(),
        "ipset_ready": count_entries() >= MIN_ENTRIES,
        "ipset_mode": ipset_mode(),
        "updated": time.strftime("%d.%m.%Y", time.localtime(ts)) if ts else "",
    }


def ensure_all(bundle_dir: Path | None = None, log=None) -> dict:
    """Старт: непустой ipset (+ докачка), затем обновление в фоне.

    В zapret 2.0.0 игровой фейк выбирается в настройках «Фейк игрового трафика»
    (он кладётся в ACTIVE_GAME_UDP.bin) — здесь его НЕ перетираем.
    """
    if ipset_mode() == "loaded":
        ensure_ipset(bundle_dir, log)
    else:
        apply_ipset_mode(None, bundle_dir, log)
    st = status()
    if log:
        log(f"game: ipset={st['entries']} подсетей, режим={st.get('ipset_mode')}")
    return st
