# -*- coding: utf-8 -*-
"""Обновление файла hosts — как service.bat → Update Hosts File в zapret 2.0.0.

Зачем: веб-версия Telegram и подключение к голосовому чату Discord. Домены
прибиваются к рабочим IP в обход DNS-подмены (декабрь 2026).

Свои записи добавляем отдельным блоком между маркерами: при обновлении старый
блок заменяется, остальной hosts не трогаем. Перед первой правкой — бэкап
`hosts.fc-backup` рядом с файлом.
"""
from __future__ import annotations

import os
import urllib.request
from pathlib import Path

HOSTS_URL = ("https://raw.githubusercontent.com/Flowseal/zapret-discord-youtube/"
             "main/.service/hosts")
MARK_BEGIN = "# >>> FreeConnect hosts (zapret) >>>"
MARK_END = "# <<< FreeConnect hosts (zapret) <<<"


def system_hosts_path() -> Path:
    root = os.environ.get("SystemRoot") or r"C:\Windows"
    return Path(root) / "System32" / "drivers" / "etc" / "hosts"


def parse(text: str) -> list[str]:
    """Оставляет строки «IP имя [имя...]» — без комментариев, мусора и дублей."""
    out: list[str] = []
    seen: set[str] = set()
    for line in (text or "").splitlines():
        s = line.split("#", 1)[0].strip()
        if not s:
            continue
        parts = s.split()
        if len(parts) < 2:
            continue
        octets = parts[0].split(".")
        if len(octets) != 4 or not all(o.isdigit() and 0 <= int(o) <= 255 for o in octets):
            continue
        line_norm = " ".join(parts)
        if line_norm in seen:
            continue
        seen.add(line_norm)
        out.append(line_norm)
    return out


def fetch(timeout: float = 15.0) -> list[str]:
    """Свежий список hosts из репозитория zapret (.service/hosts)."""
    req = urllib.request.Request(HOSTS_URL, headers={"User-Agent": "FreeConnect"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        text = r.read().decode("utf-8", "replace")
    return parse(text)


def bundled(bundle_dir: Path | None = None) -> list[str]:
    """Встроенный (на случай офлайна) список hosts."""
    from . import paths
    d = bundle_dir or (paths.APP_HOME / "data")
    try:
        return parse((Path(d) / "hosts-zapret.txt").read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return []


def _strip_block(lines: list[str]) -> list[str]:
    out: list[str] = []
    skip = False
    for line in lines:
        s = line.strip()
        if s == MARK_BEGIN:
            skip = True
            continue
        if s == MARK_END:
            skip = False
            continue
        if not skip:
            out.append(line)
    return out


def state(path: Path | None = None) -> dict:
    p = path or system_hosts_path()
    try:
        text = p.read_text(encoding="utf-8", errors="surrogateescape")
    except OSError:
        return {"applied": False, "entries": 0, "path": str(p)}
    inside = False
    n = 0
    for line in text.splitlines():
        s = line.strip()
        if s == MARK_BEGIN:
            inside = True
            continue
        if s == MARK_END:
            inside = False
            continue
        if inside and s and not s.startswith("#"):
            n += 1
    return {"applied": n > 0, "entries": n, "path": str(p)}


def apply(entries: list[str] | str, path: Path | None = None, log=None) -> dict:
    """Добавляет/обновляет блок FreeConnect в hosts. Нужны права администратора."""
    p = path or system_hosts_path()
    text_in = entries if isinstance(entries, str) else "\n".join(str(x) for x in entries)
    lines = parse(text_in)
    if not lines:
        return {"ok": False, "error": "пустой список hosts"}
    try:
        cur = (p.read_text(encoding="utf-8", errors="surrogateescape")
               if p.exists() else "")
    except OSError as e:
        return {"ok": False, "error": f"не прочитать hosts: {e}"}

    backup = p.with_name(p.name + ".fc-backup")
    try:
        if cur and not backup.exists():
            backup.write_text(cur, encoding="utf-8", errors="surrogateescape",
                              newline="\r\n")
    except OSError:
        pass

    base = _strip_block(cur.splitlines())
    while base and not base[-1].strip():
        base.pop()
    body = base + [""] + [MARK_BEGIN] + lines + [MARK_END]
    new_text = "\n".join(body) + "\n"
    try:
        p.write_text(new_text, encoding="utf-8", errors="surrogateescape", newline="\r\n")
    except OSError as e:
        return {"ok": False, "error": f"не записать hosts (нужны права администратора?): {e}"}
    if log:
        log(f"hosts: применено записей {len(lines)}")
    return {"ok": True, "entries": len(lines), "path": str(p)}


def remove(path: Path | None = None, log=None) -> dict:
    """Убирает блок FreeConnect из hosts (остальные записи не трогаем)."""
    p = path or system_hosts_path()
    try:
        cur = p.read_text(encoding="utf-8", errors="surrogateescape")
    except OSError as e:
        return {"ok": False, "error": f"не прочитать hosts: {e}"}
    base = _strip_block(cur.splitlines())
    while base and not base[-1].strip():
        base.pop()
    new_text = ("\n".join(base) + "\n") if base else ""
    try:
        p.write_text(new_text, encoding="utf-8", errors="surrogateescape", newline="\r\n")
    except OSError as e:
        return {"ok": False, "error": f"не записать hosts: {e}"}
    if log:
        log("hosts: блок FreeConnect удалён")
    return {"ok": True, "entries": 0, "path": str(p)}
