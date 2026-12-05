# -*- coding: utf-8 -*-
"""Старт: восстановить DNS, если прошлый запуск оставил его на 127.0.0.1."""
from pathlib import Path

p = Path(__file__).resolve().parents[1] / "freeconnect" / "app.py"
t = p.read_text(encoding="utf-8")

HELPER_ANCHOR = "def _ensure_steam() -> None:"
HELPER = '''def _recover_doh_dns() -> None:
    """Если прошлая сессия оставила DNS адаптера на 127.0.0.1 (DoH умер/убили),
    возвращаем прежние серверы. Иначе у человека «нет интернета» без объяснений."""
    try:
        from . import doh
        if doh.DoHManager(_log).recover_stale():
            _log("doh: DNS восстановлен после аварийного завершения")
    except Exception as e:  # noqa: BLE001
        _log(f"doh: восстановление DNS не удалось: {e}")


def _ensure_steam() -> None:'''
if "def _recover_doh_dns(" not in t and HELPER_ANCHOR in t:
    t = t.replace(HELPER_ANCHOR, HELPER, 1)

OLD = '''    try:
        _secure_secret_files()   # config.json/custom_strategies.json — только для своих'''
NEW = '''    _recover_doh_dns()           # вернуть DNS, если прошлый запуск оставил DoH-адрес
    try:
        _secure_secret_files()   # config.json/custom_strategies.json — только для своих'''
if "_recover_doh_dns()" not in t.split("def _recover_doh_dns")[0] and OLD in t:
    t = t.replace(OLD, NEW, 1)

p.write_text(t, encoding="utf-8", newline="")
print("app.py: восстановление DNS на старте подключено")
print("  вызов в run():", "_recover_doh_dns()           # вернуть DNS" in t)
