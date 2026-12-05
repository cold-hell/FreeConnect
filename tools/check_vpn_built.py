# -*- coding: utf-8 -*-
"""Проверка РАБОЧЕГО конфига VPN: собираем его кодом приложения и валидируем
через `sing-box check` (процесс не запускается, TUN не поднимается).
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from freeconnect import vpn

HOME = Path(r"C:\FreeConnect")
BIN = HOME / "runtime" / "bin" / "sing-box.exe"
OUT = Path(__file__).resolve().parents[1] / "tmp-analysis"


def main() -> None:
    cfg = json.loads((HOME / "config.json").read_text(encoding="utf-8"))
    text = cfg.get("vpn_config") or ""
    servers = vpn.parse_servers(text)
    print(f"серверов разобрано из кэша: {len(servers)}")
    for s in servers[:5]:
        print(f"  {s.name[:24]:24} kind={s.kind:14} {s.address}:{s.port} via={'да' if s.via else 'нет'}")

    OUT.mkdir(parents=True, exist_ok=True)
    ok = bad = 0
    for i, srv in enumerate(servers[:6]):
        conf = vpn.build_singbox_config(srv, probe_port=None)
        p = OUT / f"built_{i}.json"
        p.write_text(json.dumps(conf, ensure_ascii=False, indent=2), encoding="utf-8")
        r = subprocess.run([str(BIN), "check", "-c", str(p)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        status = "OK" if r.returncode == 0 else "ОШИБКА"
        if r.returncode == 0:
            ok += 1
        else:
            bad += 1
        print(f"  [{i}] {srv.name[:24]:24} {status}")
        if r.returncode != 0:
            for line in (r.stderr or "").splitlines()[:3]:
                print(f"        {line[:160]}")
        p.unlink(missing_ok=True)

    print(f"\nвалидных: {ok} | с ошибками: {bad}")
    print("outbounds примера:", [o.get("type") for o in conf.get("outbounds", [])])
    print("inbounds примера:", [o.get("type") for o in conf.get("inbounds", [])])


if __name__ == "__main__":
    main()
