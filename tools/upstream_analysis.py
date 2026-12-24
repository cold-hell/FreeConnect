# -*- coding: utf-8 -*-
"""Аналитика: свежие issue Flowseal/zapret-discord-youtube за последний месяц + README.

Только чтение GitHub API. Сохраняет сырые данные в tmp-analysis/.
"""
from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = "Flowseal/zapret-discord-youtube"
OUT = Path(r"C:\Users\Pavel Durov\Desktop\work\deepseek\FreeConnect\tmp-analysis")
TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()


def api(url: str) -> dict | list:
    req = urllib.request.Request(url, headers={
        "User-Agent": "FreeConnect", "Accept": "application/vnd.github+json",
        "Authorization": f"bearer {TOKEN}"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc)
    since = (now - timedelta(days=31)).strftime("%Y-%m-%d")
    print("сегодня (UTC):", now.strftime("%Y-%m-%d %H:%M"), "| смотрим с", since)

    repo = api(f"https://api.github.com/repos/{REPO}")
    print("repo updated:", repo["updated_at"], "| open issues:", repo["open_issues_count"])
    print("pushed_at:", repo["pushed_at"], "| default branch:", repo["default_branch"])

    # README
    readme = api(f"https://api.github.com/repos/{REPO}/readme")
    import base64
    raw = base64.b64decode(readme["content"]).decode("utf-8", "replace")
    (OUT / "README.md").write_text(raw, encoding="utf-8")
    print("README:", len(raw), "симв.,", len(raw.splitlines()), "строк")

    # релизы (последние 5)
    rel = api(f"https://api.github.com/repos/{REPO}/releases?per_page=5")
    (OUT / "releases.json").write_text(json.dumps(rel, ensure_ascii=False, indent=2), encoding="utf-8")
    for r in rel:
        print("релиз:", r["tag_name"], "|", r["published_at"], "| ассетов:", len(r.get("assets") or []))

    # свежие коммиты
    commits = api(f"https://api.github.com/repos/{REPO}/commits?per_page=25")
    (OUT / "commits.json").write_text(json.dumps(commits, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n=== последние коммиты ===")
    for c in commits[:15]:
        msg = (c["commit"]["message"] or "").splitlines()[0]
        print(" ", c["commit"]["author"]["date"][:16], msg[:100])

    # issue за месяц (обновлявшиеся)
    q = f"repo:{REPO} is:issue updated:>={since}"
    items: list[dict] = []
    for page in range(1, 6):
        url = ("https://api.github.com/search/issues?per_page=100&sort=updated&order=desc"
               "&q=" + urllib.parse.quote(q) + f"&page={page}")
        d = api(url)
        batch = d.get("items", [])
        items.extend(batch)
        print(f"  search page {page}: {len(batch)} (total {d.get('total_count')})")
        if len(batch) < 100 or len(items) >= min(500, d.get("total_count", 0)):
            break
    (OUT / "issues_month.json").write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\nissues за месяц:", len(items))

    # сводка по заголовкам
    for it in items[:80]:
        print(f"  #{it['number']:>5} [{it['state']:6}] комм={it['comments']:>3} {it['updated_at'][:10]} {it['title'][:90]}")


if __name__ == "__main__":
    main()
