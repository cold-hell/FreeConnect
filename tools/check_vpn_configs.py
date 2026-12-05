# -*- coding: utf-8 -*-
"""Проверка кэшированных конфигов sing-box через `sing-box check` (ничего не запускает).

Если приложение хранит 37 готовых конфигов в config.json, надо убедиться, что они
валидны для текущей версии sing-box — иначе VPN-для-Discord тихо не поднимется.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

HOME = Path(r"C:\FreeConnect")
BIN = HOME / "runtime" / "bin" / "sing-box.exe"
OUT = Path(__file__).resolve().parents[1] / "tmp-analysis"


def main() -> None:
    cfg = json.loads((HOME / "config.json").read_text(encoding="utf-8"))
    servers = json.loads(cfg.get("vpn_config") or "[]")
    print(f"конфигов в кэше: {len(servers)}")
    OUT.mkdir(parents=True, exist_ok=True)

    ok = bad = 0
    problems: list[tuple[str, str]] = []
    types: dict[str, int] = {}
    for i, item in enumerate(servers):
        if not isinstance(item, dict) or "outbounds" not in item:
            continue
        remarks = str(item.get("remarks") or f"config_{i}")
        for ob in item.get("outbounds", []):
            t = str(ob.get("type"))
            types[t] = types.get(t, 0) + 1
        path = OUT / f"vpn_{i}.json"
        path.write_text(json.dumps(item, ensure_ascii=False, indent=2), encoding="utf-8")
        r = subprocess.run([str(BIN), "check", "-c", str(path)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode == 0:
            ok += 1
        else:
            bad += 1
            err = (r.stderr or r.stdout or "").strip().splitlines()
            msg = next((l for l in err if "ERROR" in l or "FATAL" in l), err[0] if err else "?")
            problems.append((remarks, msg[:160]))
        path.unlink(missing_ok=True)

    print(f"валидных: {ok} | с ошибками: {bad}")
    print("типы outbound:", ", ".join(f"{k}={v}" for k, v in sorted(types.items(), key=lambda x: -x[1])[:8]))
    if problems:
        print("\nпервые ошибки:")
        for name, msg in problems[:8]:
            print(f"  [{name}] {msg}")


if __name__ == "__main__":
    main()
