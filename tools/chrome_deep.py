# -*- coding: utf-8 -*-
"""Глубокий разбор сетевых настроек Chrome: профили, DoH, прокси, расширения, флаги."""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

UD = Path(os.environ["LOCALAPPDATA"]) / "Google" / "Chrome" / "User Data"


def ps(cmd: str) -> str:
    r = subprocess.run(["powershell", "-NoProfile", "-Command", cmd],
                       capture_output=True, text=True, encoding="cp866", errors="replace")
    return r.stdout or ""


def main() -> None:
    print("=== командная строка ОСНОВНОГО процесса Chrome (без --type=) ===")
    out = ps("Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" | "
             "Where-Object { $_.CommandLine -notmatch '--type=' } | "
             "Select-Object -ExpandProperty CommandLine")
    for line in out.splitlines():
        if line.strip():
            print("  ", line.strip()[:600])
    print()

    print("=== профили в User Data ===")
    profiles = []
    if UD.is_dir():
        for d in sorted(UD.iterdir()):
            if d.is_dir() and ((d / "Preferences").is_file()):
                profiles.append(d)
    print("  ", [p.name for p in profiles] or "не найдены")
    print()

    for prof in profiles:
        print(f"=== профиль {prof.name} ===")
        for fname in ("Preferences", "Secure Preferences"):
            f = prof / fname
            if not f.is_file():
                continue
            try:
                d = json.loads(f.read_text(encoding="utf-8", errors="replace"))
            except Exception as e:  # noqa: BLE001
                print(f"  {fname}: не разобрать ({e})")
                continue
            for key in ("dns_over_https", "secure_dns", "proxy", "async_dns"):
                if key in d:
                    print(f"  {fname}.{key} = {json.dumps(d[key], ensure_ascii=False)[:400]}")
            ext = d.get("extensions", {}).get("settings", {})
            if ext:
                print(f"  расширений: {len(ext)}")
                for eid, info in ext.items():
                    manifest = info.get("manifest", {}) or {}
                    name = manifest.get("name") or info.get("path") or eid
                    perms = manifest.get("permissions") or []
                    host = (manifest.get("host_permissions") or [])
                    interesting = [p for p in perms if p in ("proxy", "webRequest", "declarativeNetRequest")]
                    state = info.get("state")
                    if interesting or host or state == 1:
                        print(f"    - {str(name)[:50]:50} state={state} "
                              f"perms={interesting} hosts={str(host)[:80]}")
        print()

    print("=== Local State (политики/варианты) ===")
    ls = UD / "Local State"
    if ls.is_file():
        try:
            d = json.loads(ls.read_text(encoding="utf-8", errors="replace"))
            for key in ("dns_over_https", "proxy", "policy"):
                if key in d:
                    print(f"  {key}: {json.dumps(d[key], ensure_ascii=False)[:300]}")
        except Exception as e:  # noqa: BLE001
            print("  не разобрать:", e)

    print("=== политики Chrome в реестре (все ветки) ===")
    for root in (r"HKLM\SOFTWARE\Policies\Google\Chrome",
                 r"HKLM\SOFTWARE\WOW6432Node\Policies\Google\Chrome",
                 r"HKCU\SOFTWARE\Policies\Google\Chrome"):
        r = subprocess.run(["reg", "query", root], capture_output=True, text=True,
                           encoding="cp866", errors="replace")
        print(f"  {root}: {'ЕСТЬ' if r.returncode == 0 else 'нет'}")
        if r.returncode == 0:
            print("   ", (r.stdout or "").strip()[:600])


if __name__ == "__main__":
    main()
