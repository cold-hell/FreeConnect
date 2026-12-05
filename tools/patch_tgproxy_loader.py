# -*- coding: utf-8 -*-
"""tgproxy берёт ядро через tgws_loader (обновлённое из runtime/tgws)."""
from pathlib import Path

p = Path(__file__).resolve().parents[1] / "freeconnect" / "tgproxy.py"
t = p.read_text(encoding="utf-8")

old = '''def _core():
    """Импортирует ядро по требованию: без него модуль всё равно импортируется,
    а GUI и тесты не падают на отсутствующих зависимостях."""
    from .tgws import config as core_config
    from .tgws import tg_ws_proxy as core_module
    return core_config, core_module'''
new = '''def _core():
    """Импортирует ядро по требованию: без него модуль всё равно импортируется,
    а GUI и тесты не падают на отсутствующих зависимостях.

    Источник — tgws_loader: сначала обновлённое ядро из runtime/tgws, иначе
    вендоренная копия. Так авто-обновление ядра применяется без переустановки."""
    from . import tgws_loader
    core_config, core_module, _version, _path = tgws_loader.core()
    return core_config, core_module'''
assert old in t, "не найден _core"
t = t.replace(old, new, 1)

old2 = '''def core_version() -> str:
    """Версия вендоренного ядра (из его же `__init__.py`)."""
    try:
        from .tgws import __version__ as version
        return str(version)
    except Exception:  # noqa: BLE001
        return "unknown"'''
new2 = '''def core_version() -> str:
    """Версия активного ядра (обновлённого из runtime/tgws или вендоренного)."""
    try:
        from . import tgws_loader
        return str(tgws_loader.version())
    except Exception:  # noqa: BLE001
        return "unknown"'''
assert old2 in t, "не найден core_version"
t = t.replace(old2, new2, 1)

old3 = '''    try:
        from .tgws.balancer import balancer
    except Exception as exc:  # noqa: BLE001
        return False, f"ядро недоступно: {exc}"'''
new3 = '''    try:
        from . import tgws_loader
        balancer = tgws_loader.submodule("balancer").balancer
    except Exception as exc:  # noqa: BLE001
        return False, f"ядро недоступно: {exc}"'''
assert old3 in t, "не найден импорт balancer"
t = t.replace(old3, new3, 1)

p.write_text(t, encoding="utf-8", newline="")
print("tgproxy.py: ядро берётся через tgws_loader")
