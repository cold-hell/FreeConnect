# -*- coding: utf-8 -*-
"""Сбор свежих данных: релизы/коммиты zapret, tg-ws-proxy, поиск issue по фейкам/играм."""
from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from pathlib import Path

OUT = Path(r"C:\Users\Pavel Durov\Desktop\work\deepseek\FreeConnect\tmp-analysis")
TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()


def api(url: str):
    req = urllib.request.Request(url, headers={
        "User-Agent": "FreeConnect", "Accept": "application/vnd.github+json",
        "Authorization": f"bearer {TOKEN}"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def main() -> None:
    zr = "Flowseal/zapret-discord-youtube"

    print("=== zapret: релизы ===")
    rel = api(f"https://api.github.com/repos/{zr}/releases?per_page=4")
    for r in rel:
        print("  ", r["tag_name"], r["published_at"][:10], "|", (r.get("body") or "").replace("\r", "")[:200].replace("\n", " "))

    print("\n=== zapret: коммиты после релиза 2.0.0 ===")
    commits = api(f"https://api.github.com/repos/{zr}/commits?per_page=30")
    for c in commits[:16]:
        print("  ", c["commit"]["author"]["date"][:16], (c["commit"]["message"] or "").splitlines()[0][:100])

    print("\n=== tg-ws-proxy ===")
    try:
        repo = api("https://api.github.com/repos/Flowseal/tg-ws-proxy")
        print("  обновлён:", repo["updated_at"], "| pushed:", repo["pushed_at"], "| звёзд:", repo["stargazers_count"])
        tr = api("https://api.github.com/repos/Flowseal/tg-ws-proxy/git/trees/main?recursive=1")
        files = [t["path"] for t in tr.get("tree", []) if t["type"] == "blob"]
        print("  файлы:", files[:30])
        tc = api("https://api.github.com/repos/Flowseal/tg-ws-proxy/commits?per_page=12")
        for c in tc[:12]:
            print("  ", c["commit"]["author"]["date"][:16], (c["commit"]["message"] or "").splitlines()[0][:90])
        trel = api("https://api.github.com/repos/Flowseal/tg-ws-proxy/releases?per_page=5")
        print("  релизы tgws:", [(x["tag_name"], x["published_at"][:10]) for x in trel])
    except Exception as e:  # noqa: BLE001
        print("  ошибка tgws:", e)


if __name__ == "__main__":
    main()
