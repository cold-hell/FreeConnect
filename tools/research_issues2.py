# -*- coding: utf-8 -*-
"""Поиск по свежим issue: игры, фейки, CUSTOM2, wssize_fixer, tgws."""
from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from pathlib import Path

OUT = Path(r"C:\Users\Pavel Durov\Desktop\work\deepseek\FreeConnect\tmp-analysis")
TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()
REPO = "Flowseal/zapret-discord-youtube"

QUERIES = {
    "games": f'repo:{REPO} is:issue игры updated:>=2026-12-05',
    "dota": f'repo:{REPO} is:issue дота updated:>=2026-12-05',
    "cs": f'repo:{REPO} is:issue cs2 updated:>=2026-12-05',
    "fakes": f'repo:{REPO} is:issue фейк updated:>=2026-12-05',
    "fake_en": f'repo:{REPO} is:issue fake updated:>=2026-12-05',
    "custom2": f'repo:{REPO} is:issue CUSTOM2',
    "wssize": f'repo:{REPO} is:issue wssize updated:>=2026-12-03',
    "gamefilter": f'repo:{REPO} is:issue GameFilter updated:>=2026-12-01',
    "active": f'repo:{REPO} is:issue ACTIVE updated:>=2026-12-01',
}



def api(url: str):
    req = urllib.request.Request(url, headers={
        "User-Agent": "FreeConnect", "Accept": "application/vnd.github+json",
        "Authorization": f"bearer {TOKEN}"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def main() -> None:
    for key, q in QUERIES.items():
        url = ("https://api.github.com/search/issues?per_page=30&sort=updated&order=desc&q="
               + urllib.parse.quote(q))
        try:
            d = api(url)
        except Exception as e:  # noqa: BLE001
            print(f"\n### {key}: ошибка {e}")
            continue
        items = d.get("items", [])
        print(f"\n### {key}: всего {d.get('total_count')}, показываю {len(items)}")
        for it in items[:18]:
            kind = "PR" if "pull_request" in it else "issue"
            print(f"  #{it['number']:>5} [{it['state']:6}] {kind:5} комм={it['comments']:>3} "
                  f"{it['updated_at'][:10]} {it['title'][:85]}")
        (OUT / f"search_{key}.json").write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
