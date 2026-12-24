# -*- coding: utf-8 -*-
"""Детали выбранных issue: тело + полезные комментарии."""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.request
from pathlib import Path

REPO = "Flowseal/zapret-discord-youtube"
OUT = Path(r"C:\Users\Pavel Durov\Desktop\work\deepseek\FreeConnect\tmp-analysis")
TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()
NUMBERS = [int(x) for x in sys.argv[1:]] if len(sys.argv) > 1 else [19013, 19830, 19796, 19932, 18226, 18247]

HINTS = re.compile(
    r"помог|решен|фикс|fix|совет|попроб|нужно|надо|добав|исключ|ipset|exclude|"
    r"gamefilter|game filter|игров|фейк|blob|fake|stun|стратег|конфиг|альт|alt|"
    r"переключ|обнов|2\.0|winws2|lua|wssize|ютуб|youtube|дискорд|discord|пинг|ping|"
    r"5000|5к|тспу|ростелеком|резет|сброс|hosts|хостелс", re.I)


def api(url: str):
    req = urllib.request.Request(url, headers={
        "User-Agent": "FreeConnect", "Accept": "application/vnd.github+json",
        "Authorization": f"bearer {TOKEN}"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def main() -> None:
    for num in NUMBERS:
        try:
            it = api(f"https://api.github.com/repos/{REPO}/issues/{num}")
            cs = api(f"https://api.github.com/repos/{REPO}/issues/{num}/comments?per_page=100")
        except Exception as e:  # noqa: BLE001
            print(f"#{num}: ошибка {e}")
            continue
        body = (it.get("body") or "").strip()
        print("=" * 78)
        print(f"#{num} [{it['state']}] {it['title']}  (создан {it['created_at'][:10]}, комм {it['comments']})")
        print("  " + " ".join(body.split())[:700])
        good = []
        for c in cs:
            b = (c.get("body") or "").strip()
            if b and HINTS.search(b) and len(b) > 30:
                good.append((c["user"]["login"], c["created_at"][:10], " ".join(b.split())[:400]))
        print(f"  --- полезных комментариев: {len(good)} / {len(cs)} ---")
        for login, date, txt in good[-5:]:
            print(f"   [{date}] {login}: {txt}")


if __name__ == "__main__":
    main()
