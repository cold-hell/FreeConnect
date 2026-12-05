# -*- coding: utf-8 -*-
"""Собирает рекомендации по фейкам для Discord (пинг 5000) из тредов Flowseal.

Только чтение GitHub API. Ничего не меняет.
"""
from __future__ import annotations

import collections
import json
import re
import urllib.request

REPO = "Flowseal/zapret-discord-youtube"
THREADS = (18491, 18461, 18212, 18352, 17785, 18412, 12557)
KEYWORDS = (".bin", "фейк", "fake", "stun", "quic", "repeats", "filt", "tls")


def api(url: str):
    req = urllib.request.Request(url, headers={
        "User-Agent": "FreeConnect", "Accept": "application/vnd.github+json"})
    return json.load(urllib.request.urlopen(req, timeout=25))


def main() -> None:
    files = collections.Counter()
    for num in THREADS:
        print("=" * 72)
        try:
            issue = api(f"https://api.github.com/repos/{REPO}/issues/{num}")
        except Exception as exc:  # noqa: BLE001
            print(f"#{num}: ошибка {exc}")
            continue
        print(f"#{num}: {issue['title'][:90]}")
        texts = [issue.get("body") or ""]
        try:
            comments = api(f"https://api.github.com/repos/{REPO}/issues/{num}/comments?per_page=100")
        except Exception:  # noqa: BLE001
            comments = []
        texts += [(c.get("body") or "") for c in comments]
        for text in texts:
            for name in re.findall(r"([A-Za-z0-9_.\-]+\.bin)", text):
                files[name] += 1
        for c in comments:
            body = (c.get("body") or "").strip()
            low = body.lower()
            if any(k in low for k in KEYWORDS) and len(body) > 20:
                user = c["user"]["login"]
                line = body.replace("\n", " ")
                print(f"  - {user}: {line[:280]}")
    print()
    print("=== ИТОГО упоминаний .bin во всех тредах ===")
    for name, count in files.most_common(15):
        print(f"  {count:3}x {name}")


if __name__ == "__main__":
    main()
