# -*- coding: utf-8 -*-
"""Конвертер стратегий zapret 2.0.0 (winws2) в наш strategies.json.

Что делает:
  * читает general*.bat из распакованного релиза 2.0.0;
  * вытаскивает командную строку winws2 (со склейкой переносов ^);
  * подставляет наши плейсхолдеры: {BIN}, {LISTS}, {LUA}, {GAME_TCP}, {GAME_UDP},
    {YT_WS_OPTIONS}, {YT_WS_PROFILE};
  * пишет runtime-совместимый strategies.json.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "tmp-zapret2" / "extracted" / "zapret-discord-youtube-2.0.0"
OUT = ROOT / "tmp-zapret2" / "strategies2.json"


def tokenize(cmd: str) -> list[str]:
    """Разбивает строку как cmd.exe: кавычки группируют, но не попадают в токен."""
    out, cur, in_q = [], [], False
    for ch in cmd:
        if ch == '"':
            in_q = not in_q
            continue
        if ch.isspace() and not in_q:
            if cur:
                out.append("".join(cur))
                cur = []
            continue
        cur.append(ch)
    if cur:
        out.append("".join(cur))
    return out


def extract_cmd(text: str) -> str | None:
    """Достаёт команду winws2: клеит строки, пока предыдущая кончается ^.

    Пустые строки внутри блока пропускаем (в батниках 2.0.0 они есть между блоками).
    """
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if "winws2.exe" in line and line.strip().lower().startswith("start"):
            parts = []
            j = i
            while j < len(lines):
                raw = lines[j].rstrip()
                if not raw.strip():
                    j += 1
                    continue
                cont = raw.endswith("^")
                body = raw[:-1].strip() if cont else raw.strip()
                if body:
                    parts.append(body)
                j += 1
                if not cont:
                    break
            return " ".join(parts)
    return None


def convert(name_file: str) -> dict | None:
    bat = SRC / name_file
    text = bat.read_text(encoding="utf-8", errors="replace")
    cmd = extract_cmd(text)
    if not cmd:
        return None
    # отрезаем всё до winws2.exe включительно
    idx = cmd.find("winws2.exe")
    rest = cmd[idx + len("winws2.exe"):].lstrip()
    if rest.startswith('"'):
        rest = rest[1:]  # закрывающая кавычка от "%BIN%winws2.exe"
    tokens = tokenize(rest)
    args: list[str] = []
    for t in tokens:
        t = (t.replace("%BIN%", "{BIN}/")
              .replace("%LISTS%", "{LISTS}/")
              .replace("%LUA%", "{LUA}/")
              .replace("%GameFilterTCP%", "{GAME_TCP}")
              .replace("%GameFilterUDP%", "{GAME_UDP}")
              .replace("%YoutubeWSOptions%", "{YT_WS_OPTIONS}")
              .replace("%YoutubeWSProfile%", "{YT_WS_PROFILE}"))
        if not t:
            continue
        if "%" in t:
            raise ValueError(f"{name_file}: нераскрытая переменная: {t}")
        args.append(t)

    name = name_file[:-4]
    if name == "general":
        name = "Default"
    else:
        name = name.replace("general ", "").strip()
        if name.startswith("(") and name.endswith(")"):
            name = name[1:-1]
    sid = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    return {"id": sid, "name": name, "source_bat": name_file, "args": args}


def main() -> None:
    files = sorted(p.name for p in SRC.glob("general*.bat"))
    strategies = []
    problems = []
    for f in files:
        try:
            s = convert(f)
        except Exception as e:  # noqa: BLE001
            problems.append(f"{f}: {e}")
            continue
        if s:
            strategies.append(s)
        else:
            problems.append(f"{f}: команда winws2 не найдена")
    data = {"format": "zapret2", "source": "zapret-discord-youtube 2.0.0", "strategies": strategies}
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"стратегий: {len(strategies)} -> {OUT}")
    for s in strategies:
        print(f"  {s['name']:22} args={len(s['args']):3}  yt_ws={'да' if any('YT_WS' in a for a in s['args']) else 'нет'}")
    if problems:
        print("ПРОБЛЕМЫ:")
        for p in problems:
            print("  ", p)


if __name__ == "__main__":
    main()
