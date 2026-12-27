# -*- mode: python ; coding: utf-8 -*-
"""Сборка FreeConnect в единый .exe с админ-манифестом.

Бандлим:
  - ui/                     фронтенд (index.html/app.js/style.css)
  - C:\\FreeConnect\\runtime  winws.exe + WinDivert + lists + strategies.json
Первый запуск разворачивает runtime в C:\\FreeConnect\\runtime (см. app._provision_runtime).
"""
import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

_RUNTIME_SRC = Path(os.environ.get("FC_RUNTIME_SRC", r"C:\FreeConnect\runtime"))


def _runtime_datas():
    """Файлы рантайма для бандла — БЕЗ личного и отладочного мусора.

    Раньше `datas` тянул весь рабочий C:\\FreeConnect\\runtime как есть, и в
    установщик для новых пользователей уезжали:
      * singbox*.json, scratch-probe.json, route-check.json — конфиги VPN-зондов
        (в них сервер/пароль VPN владельца сборки!);
      * tgws_prev/ — прошлая (старая) копия ядра обхода Telegram;
      * *.bak*, *.backup, *_checked.txt, ipset-all.test-backup.txt — бэкапы/отметки;
      * bin\\winws.exe — старое ядро zapret 1.x (нужен только winws2.exe);
      * __pycache__.
    Остальное (winws2, WinDivert, списки, lua, tgws, strategies.json, hosts,
    MicrosoftEdgeWebview2Setup.exe, ACTIVE_*.bin) кладём как раньше.
    """
    out = []
    if not _RUNTIME_SRC.is_dir():
        return out
    for p in sorted(_RUNTIME_SRC.rglob("*")):
        if p.is_dir():
            continue
        rel = p.relative_to(_RUNTIME_SRC)
        parts = [x.lower() for x in rel.parts]
        name = rel.name.lower()
        if "__pycache__" in parts or "tgws_prev" in parts:
            continue
        if name.endswith(".json") and (name.startswith("singbox")
                                       or name in ("route-check.json", "scratch-probe.json")):
            continue
        if ".bak" in name or name.endswith(".backup") or name.endswith("_checked.txt") \
                or name == "ipset-all.test-backup.txt":
            continue
        if name == "winws.exe":
            continue
        out.append((str(p), str(Path("runtime") / rel.parent)))
    return out


datas = [
    ('ui', 'ui'),
    # встроенный ipset для игрового фильтра (как «Update IPSet List» в zapret)
    ('data', 'data'),
    *_runtime_datas(),
]

hiddenimports = []
hiddenimports += collect_submodules('webview')   # backend winforms/edgechromium
hiddenimports += ['pystray._win32', 'PIL._tkinter_finder', 'clr']
hiddenimports += ['freeconnect.voicewatch']   # импортируется лениво из app.py
# Ядро обхода Telegram (freeconnect/tgws) тоже импортируется лениво — внутри функций
# tgproxy.py, — поэтому статический анализ PyInstaller его не видит. Перечисляем явно.
hiddenimports += collect_submodules('freeconnect.tgws')
hiddenimports += ['freeconnect.tgws_update', 'httpx', 'h2', 'certifi']

a = Analysis(
    ['freeconnect_main.py'],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter'],
    noarchive=False,
)
pyz = PYZ(a.pure)

# onedir (папка exe + DLL рядом), НЕ onefile. Onefile при каждом запуске распаковывал
# python314.dll во временную %TEMP%\_MEIxxxx и грузил оттуда — в контексте «сразу после
# установки / из установщика» распаковка стабильно падала «Failed to load Python DLL».
# onedir грузит DLL прямо из своей папки {app}\_internal — никакой распаковки, ошибки нет.
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,  # onedir: бинарники/данные собирает COLLECT, не EXE
    name='FreeConnect',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,          # оконное приложение (логи пишутся в C:\FreeConnect\logs)
    disable_windowed_traceback=False,
    uac_admin=True,         # winws/WinDivert требуют администратора
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='ui/icon.ico',
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='FreeConnect',     # -> dist\FreeConnect\ (FreeConnect.exe + _internal\)
)
