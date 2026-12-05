# -*- coding: utf-8 -*-
"""Загрузка ядра обхода Telegram с возможностью обновления «на лету».

Ядро (tg-ws-proxy) — это Python-пакет. Вендоренная копия лежит внутри приложения
(`freeconnect/tgws`), но её нельзя перезаписать на месте: она внутри сборки.
Поэтому обновлённое ядро кладётся в `runtime/tgws` и приоритетно грузится оттуда,
а вендоренная копия остаётся страховкой (если обновление битое — вернёмся к ней).
"""
from __future__ import annotations

import importlib
import importlib.util
import sys
from pathlib import Path

from . import paths

BUNDLED_DIR = Path(__file__).resolve().parent / "tgws"
_PKG_NAME = "fc_tgws_live"
_REQUIRED = ("__init__.py", "config.py", "tg_ws_proxy.py")

_cache: dict | None = None


def runtime_dir() -> Path:
    """Куда кладём обновлённое ядро."""
    return paths.RUNTIME_DIR / "tgws"


def _valid(path: Path) -> bool:
    return path.is_dir() and all((path / name).is_file() for name in _REQUIRED)


def _load_package(path: Path):
    """Загружает каталог как пакет с уникальным именем (без правки sys.path)."""
    spec = importlib.util.spec_from_file_location(
        _PKG_NAME, str(path / "__init__.py"),
        submodule_search_locations=[str(path)],
    )
    if spec is None or spec.loader is None:
        raise ImportError(f"не удалось загрузить ядро из {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[_PKG_NAME] = module
    spec.loader.exec_module(module)
    return module


def reset_cache() -> None:
    """Сбрасывает кэш — нужно после обновления ядра."""
    global _cache
    for name in [n for n in sys.modules if n == _PKG_NAME or n.startswith(_PKG_NAME + ".")]:
        sys.modules.pop(name, None)
    _cache = None


def core() -> tuple[object, object, str, Path]:
    """(config, tg_ws_proxy, версия, путь). Обновлённое ядро приоритетнее."""
    global _cache
    if _cache is not None:
        return _cache

    override = runtime_dir()
    if _valid(override):
        try:
            package = _load_package(override)
            config = importlib.import_module(_PKG_NAME + ".config")
            proxy = importlib.import_module(_PKG_NAME + ".tg_ws_proxy")
            version = str(getattr(package, "__version__", "unknown"))
            _cache = (config, proxy, version, override)
            return _cache
        except Exception:  # noqa: BLE001
            # битое обновление: выкидываем модули и падаем на вендоренную копию
            for name in [n for n in sys.modules if n.startswith(_PKG_NAME)]:
                sys.modules.pop(name, None)

    from .tgws import __version__ as bundled_version
    from .tgws import config as bundled_config
    from .tgws import tg_ws_proxy as bundled_proxy
    _cache = (bundled_config, bundled_proxy, str(bundled_version), BUNDLED_DIR)
    return _cache


def submodule(name: str):
    """Достаёт подмодуль активного ядра (например, balancer)."""
    core()
    if _valid(runtime_dir()):
        try:
            return importlib.import_module(f"{_PKG_NAME}.{name}")
        except Exception:  # noqa: BLE001
            pass
    return importlib.import_module(f".tgws.{name}", package=__package__)


def version() -> str:
    return core()[2]


def source() -> Path:
    """Откуда реально загружено ядро (runtime или вендоренное)."""
    return core()[3]
