# -*- coding: utf-8 -*-
"""Снимок состояния установленного FreeConnect (только чтение, ничего не меняет).

Для глубокого анализа: конфиг, логи, рантайм, стратегии, целостность файлов.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

HOME = Path(r"C:\FreeConnect")
INSTALL = Path(r"E:\FreeConnect")


def human(n: int) -> str:
    return f"{n/1024/1024:.1f} МБ" if n > 1024 * 1024 else f"{n/1024:.0f} КБ"


def config_section() -> None:
    p = HOME / "config.json"
    print(f"=== config.json ({human(p.stat().st_size)}) ===")
    cfg = json.loads(p.read_text(encoding="utf-8"))
    rows = []
    for k, v in cfg.items():
        size = len(json.dumps(v, ensure_ascii=False))
        kind = type(v).__name__
        cnt = len(v) if isinstance(v, (list, dict)) else ""
        rows.append((size, k, kind, cnt))
    for size, k, kind, cnt in sorted(rows, reverse=True)[:10]:
        extra = f" ({cnt})" if cnt != "" else ""
        print(f"  {k:28} {size:>9} б  {kind}{extra}")
    print(f"  ключей всего: {len(cfg)}")
    print()


def logs_section() -> None:
    print("=== логи ===")
    logs = sorted((HOME / "logs").glob("*"))
    for f in logs:
        print(f"  {f.name:24} {human(f.stat().st_size):>10}")
    main = HOME / "logs" / "debug.log"
    if not main.is_file():
        return
    text = main.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    print(f"  всего строк: {len(lines)}")
    pats = {
        "ERROR": re.compile(r"error|traceback|exception|не удалось|failed", re.I),
        "WARN": re.compile(r"warn|предупрежд", re.I),
        "timeout": re.compile(r"таймаут|timeout", re.I),
    }
    for label, rx in pats.items():
        hits = [l for l in lines if rx.search(l)]
        print(f"  {label}: {len(hits)}")
        for h in hits[-4:]:
            print(f"    {h.strip()[:150]}")
    print("  --- последние 12 строк ---")
    for l in lines[-12:]:
        print(f"    {l.strip()[:150]}")
    print()


def runtime_section() -> None:
    rt = HOME / "runtime"
    print("=== runtime ===")
    for sub in ("bin", "lists"):
        d = rt / sub
        if d.is_dir():
            files = sorted(p for p in d.iterdir() if p.is_file())
            print(f"  {sub}: {len(files)} файлов, {human(sum(f.stat().st_size for f in files))}")
    sj = rt / "strategies.json"
    if sj.is_file():
        data = json.loads(sj.read_text(encoding="utf-8-sig"))
        items = data.get("strategies", data) if isinstance(data, dict) else data
        print(f"  strategies.json: {len(items)} стратегий, {human(sj.stat().st_size)}")
        for s in items[:4]:
            name = s.get("name") if isinstance(s, dict) else s
            print(f"    - {name}")
    winws = rt / "bin" / "winws.exe"
    print(f"  winws.exe: {'есть' if winws.is_file() else 'НЕТ'}")
    print()


def install_section() -> None:
    print("=== установка ===")
    exe = INSTALL / "FreeConnect.exe"
    print(f"  {exe}: {'есть' if exe.is_file() else 'НЕТ'}")
    internal = INSTALL / "_internal"
    if internal.is_dir():
        n = len(list(internal.rglob("*")))
        print(f"  _internal: {n} объектов")
        b = internal / "runtime" / "bin" / "ACTIVE_DISCORD_UDP.bin"
        r = internal / "runtime" / "bin" / "quic_initial_rutube_ru.bin"
        if b.is_file() and r.is_file():
            print(f"  фейк Discord = rutube: {b.read_bytes() == r.read_bytes()}")
        for name in ("data", "ui"):
            d = internal / name
            print(f"  {name}: {'есть' if d.is_dir() else 'НЕТ'}")
    print()


def main() -> None:
    config_section()
    logs_section()
    runtime_section()
    install_section()


if __name__ == "__main__":
    main()
