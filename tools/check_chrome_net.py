# -*- coding: utf-8 -*-
"""Смотрим настройки Chrome, влияющие на сеть: secure DNS (DoH), прокси, флаги запуска."""
import json
import os
from pathlib import Path

USER_DATA = Path(os.environ["LOCALAPPDATA"]) / "Google" / "Chrome" / "User Data"


def show(name: str, obj) -> None:
    print(f"  {name}: {json.dumps(obj, ensure_ascii=False)[:400]}")


def main() -> None:
    for fname in ("Preferences", "Secure Preferences"):
        p = USER_DATA / "Default" / fname
        if not p.is_file():
            print(f"нет файла: {p}")
            continue
        print(f"=== {fname} ===")
        try:
            d = json.loads(p.read_text(encoding="utf-8", errors="replace"))
        except Exception as e:  # noqa: BLE001
            print("  не разобрать:", e)
            continue
        for key in ("dns_over_https", "secure_dns", "proxy", "async_dns", "net"):
            if key in d:
                show(key, d[key])
        # иногда настройки лежат в profile.content_settings / brave
        if "profile" in d and isinstance(d["profile"], dict):
            for k in ("dns_over_https", "secure_dns"):
                if k in d["profile"]:
                    show("profile." + k, d["profile"][k])
        print()

    print("=== локальные политики Chrome (в реестре) ===")
    import subprocess
    for root in (r"HKLM\SOFTWARE\Policies\Google\Chrome", r"HKCU\SOFTWARE\Policies\Google\Chrome"):
        r = subprocess.run(["reg", "query", root], capture_output=True, text=True,
                           encoding="cp866", errors="replace")
        print(f"  {root}: {'есть' if r.returncode == 0 else 'нет'}")
        if r.returncode == 0:
            print("   ", (r.stdout or "").strip()[:400])

    print("=== флаги запуска Chrome ===")
    r = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" | "
         "Select-Object -ExpandProperty CommandLine | Select-Object -First 3"],
        capture_output=True, text=True, encoding="cp866", errors="replace")
    for line in (r.stdout or "").splitlines():
        line = line.strip()
        if line:
            print("  ", line[:300])


if __name__ == "__main__":
    main()
