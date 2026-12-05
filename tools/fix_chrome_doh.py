# -*- coding: utf-8 -*-
"""Chrome: вернуть «Защищённый DNS» в авто-режим (был принудительный Cloudflare DoH).

Симптом: при выключенном обходе Chrome не резолвит вообще ничего (DoH-эндпоинт
chrome.cloudflare-dns.com режется провайдером), а Edge и остальная система работают.

Делаем бэкап Local State и меняем mode: "secure" -> "automatic" (по умолчанию).
Chrome должен быть закрыт, иначе перезапишет файл при выходе.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

UD = Path(__import__("os").environ["LOCALAPPDATA"]) / "Google" / "Chrome" / "User Data"
LOCAL_STATE = UD / "Local State"
BACKUP = UD / "Local State.freeconnect.bak"


def chrome_running() -> bool:
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
                        "(Get-Process -Name chrome -ErrorAction SilentlyContinue | Measure-Object).Count"],
                       capture_output=True, text=True, encoding="cp866", errors="replace")
    try:
        return int((r.stdout or "0").strip() or 0) > 0
    except ValueError:
        return False


def close_chrome() -> None:
    subprocess.run(["powershell", "-NoProfile", "-Command",
                    "Get-Process -Name chrome -ErrorAction SilentlyContinue | "
                    "ForEach-Object { $_.CloseMainWindow() | Out-Null }; "
                    "Start-Sleep -Seconds 4; "
                    "Get-Process -Name chrome -ErrorAction SilentlyContinue | "
                    "Stop-Process -Force -ErrorAction SilentlyContinue"],
                   capture_output=True, text=True, encoding="cp866", errors="replace")


def main() -> None:
    if not LOCAL_STATE.is_file():
        print("нет файла Local State:", LOCAL_STATE)
        return
    if chrome_running():
        print("Chrome запущен — закрываю, чтобы он не перезаписал настройки…")
        close_chrome()

    raw = LOCAL_STATE.read_text(encoding="utf-8", errors="replace")
    before = json.loads(raw)
    cur = before.get("dns_over_https", {})
    print("  было:", json.dumps(cur, ensure_ascii=False))

    if not BACKUP.is_file():
        shutil.copy2(LOCAL_STATE, BACKUP)
        print("  бэкап:", BACKUP.name)

    mode = str(cur.get("mode", ""))
    if mode == "secure":
        cur["mode"] = "automatic"
        before["dns_over_https"] = cur
        LOCAL_STATE.write_text(json.dumps(before, ensure_ascii=False), encoding="utf-8")
        print("  стало:", json.dumps(cur, ensure_ascii=False))
    else:
        print("  режим уже не 'secure' — менять нечего")

    after = json.loads(LOCAL_STATE.read_text(encoding="utf-8", errors="replace"))
    print("  проверка файла:", json.dumps(after.get("dns_over_https", {}), ensure_ascii=False))

    # запускаем Chrome обратно
    exe = Path(__import__("os").environ.get("PROGRAMFILES", r"C:\Program Files")) / "Google" / "Chrome" / "Application" / "chrome.exe"
    if exe.is_file():
        subprocess.Popen([str(exe)], close_fds=True)
        print("  Chrome запущен")


if __name__ == "__main__":
    main()
