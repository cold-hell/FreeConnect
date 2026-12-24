# -*- coding: utf-8 -*-
"""Детали ключевых свежих issue: суть + полезные комментарии (решения)."""
from __future__ import annotations

import json
import os
import re
import urllib.request
from pathlib import Path

REPO = "Flowseal/zapret-discord-youtube"
OUT = Path(r"C:\Users\Pavel Durov\Desktop\work\deepseek\FreeConnect\tmp-analysis")
TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()
NUMBERS = [18725, 19013, 19177, 19874, 19918, 19830, 18292, 19038, 18226, 19895]

HINTS = re.compile(
    r"помог|решен|фикс|fix|совет|попроб|нужно|надо|добав|исключ|ipset|exclude|"
    r"youtube.?ws|стратег|конфиг|альт|alt|переключ|обнов|2\.0|winws2|lua|"
    r"тспу|ростелеком|пинг|5000|впн|warp|днс|dns|хостелс|hosts", re.I)


def api(url: str):
    req = urllib.request.Request(url, headers={
        "User-Agent": "FreeConnect", "Accept": "application/vnd.github+json",
        "Authorization": f"bearer {TOKEN}"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def main() -> None:
    report = []
    for num in NUMBERS:
        try:
            it = api(f"https://api.github.com/repos/{REPO}/issues/{num}")
            cs = api(f"https://api.github.com/repos/{REPO}/issues/{num}/comments?per_page=100")
        except Exception as e:  # noqa: BLE001
            print(f"#{num}: ошибка {e}")
            continue
        body = (it.get("body") or "").strip()
        print("=" * 78)
        print(f"#{num} [{it['state']}] {it['title']}")
        print(f"  создан {it['created_at'][:10]} | комментариев {it['comments']}")
        print("  --- тело ---")
        print("   " + body[:900].replace("\n", " ")[:900])
        good = []
        for c in cs:
            b = (c.get("body") or "").strip()
            if b and HINTS.search(b) and len(b) > 40:
                good.append((c["user"]["login"], c["created_at"][:10], " ".join(b.split())[:420]))
        print(f"  --- полезных комментариев: {len(good)} (показываю до 6) ---")
        for login, date, txt in good[-6:]:
            print(f"   [{date}] {login}: {txt}")
        report.append({"number": num, "title": it["title"], "body": body[:2000],
                       "comments": good[-20:]})
    (OUT / "key_issues_details.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
