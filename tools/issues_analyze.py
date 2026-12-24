# -*- coding: utf-8 -*-
"""Категоризация issue за месяц: что болит у людей в декабре 2026."""
from __future__ import annotations

import collections
import json
import re
from pathlib import Path

OUT = Path(r"C:\Users\Pavel Durov\Desktop\work\deepseek\FreeConnect\tmp-analysis")
items = json.loads((OUT / "issues_month.json").read_text(encoding="utf-8"))

CATS = {
    "youtube": r"youtube|ютуб|yt\b|видео|ролик",
    "discord": r"discord|дискорд|дс\b|\bдс\b|войс|голос|rvc|rtc",
    "ping5000": r"5000|5к|пинг|ping|лаг|скач",
    "games": r"дота|dota|кс\b|cs2|cs 2|counter|игр|валорант|valorant|pubg|roblox|фортнайт|fortnite",
    "steam": r"steam|стим",
    "telegram": r"telegram|телеграм|\bтг\b",
    "rostelecom": r"ростелеком|rt\.ru|ростелеком",
    "tspu": r"тспу|tspu|белы[йх] список|белые списки",
    "speed": r"скорост|медленн|тормоз|буфериз",
    "vpn": r"впн|vpn|warp|варп",
    "errors": r"ошибк|error|не работает|перестал|отвал",
}
compiled = {k: re.compile(v, re.I) for k, v in CATS.items()}

counts = collections.Counter()
for it in items:
    text = (it.get("title") or "") + " " + (it.get("body") or "")
    for cat, rx in compiled.items():
        if rx.search(text):
            counts[cat] += 1

print("всего issue за месяц:", len(items))
print("\n=== категории (по упоминанию в заголовке/тексте) ===")
for cat, n in counts.most_common():
    print(f"  {cat:12} {n}")

# самые обсуждаемые
print("\n=== топ-25 по числу комментариев ===")
for it in sorted(items, key=lambda x: -x.get("comments", 0))[:25]:
    print(f"  #{it['number']:>5} комм={it['comments']:>3} {it['updated_at'][:10]} {it['title'][:95]}")

# свежие (созданы за последние 7 дней)
print("\n=== созданные за последние 7 дней (топ-20 по комментам) ===")
fresh = [it for it in items if it.get("created_at", "") >= "2026-12-17"]
print("  таких:", len(fresh))
for it in sorted(fresh, key=lambda x: -x.get("comments", 0))[:20]:
    print(f"  #{it['number']:>5} комм={it['comments']:>3} {it['created_at'][:10]} {it['title'][:95]}")

# пользовательские упоминания ключевых слов-новинок
print("\n=== упоминания новинок 2.0 ===")
for kw in ("youtube ws", "youtubews", "wssize", "winws2", "zapret2", "lua", "2.0.0"):
    n = sum(1 for it in items if kw in (((it.get("title") or "") + " " + (it.get("body") or "")).lower()))
    print(f"  {kw:12} {n}")
