# -*- coding: utf-8 -*-
"""Анализ логов FreeConnect: какие ошибки повторяются и как часто (только чтение)."""
from __future__ import annotations

import collections
import re
from pathlib import Path

LOGS = Path(r"C:\FreeConnect\logs")
IP = re.compile(r"\d+\.\d+\.\d+\.\d+")
NUM = re.compile(r"\d+")
BRACKETS = re.compile(r"\[.*?\]")
TIMESTAMP = re.compile(r"^\d{2}:\d{2}:\d{2}\s*")


def normalize(line: str) -> str:
    s = TIMESTAMP.sub("", line.strip())
    s = IP.sub("IP", s)
    s = BRACKETS.sub("[..]", s)
    s = NUM.sub("N", s)
    return s[:130]


def main() -> None:
    p = LOGS / "debug.log"
    lines = [l for l in p.read_text(encoding="utf-8", errors="replace").splitlines() if l.strip()]
    print(f"строк в debug.log: {len(lines)}")

    print("\n=== топ-20 повторяющихся сообщений ===")
    counter = collections.Counter(normalize(l) for l in lines)
    for text, n in counter.most_common(20):
        print(f"  {n:4}x {text}")

    print("\n=== упоминания функционала ===")
    for key in ("update", "обнов", "vpn", "singbox", "sing-box", "game", "sites", "ipset",
                "strategy", "стратег", "tgws", "telegram", "watchdog", "voice", "doh", "dns"):
        hits = [l for l in lines if key in l.lower()]
        tail = hits[-1].strip()[:120] if hits else "-"
        print(f"  {key:10} {len(hits):5} | {tail}")

    print("\n=== прочие файлы логов ===")
    for f in sorted(LOGS.iterdir()):
        if f.name == "debug.log" or not f.is_file():
            continue
        size = f.stat().st_size
        if f.suffix == ".etl":
            print(f"  {f.name:28} {size/1024/1024:8.1f} МБ  (трассировка, не текст)")
            continue
        txt = f.read_text(encoding="utf-8", errors="replace").splitlines()
        print(f"  {f.name:28} {size/1024:7.0f} КБ, строк {len(txt)}")
        for l in txt[-3:]:
            if l.strip():
                print(f"      {l.strip()[:120]}")


if __name__ == "__main__":
    main()
