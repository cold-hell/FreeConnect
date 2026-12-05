# -*- coding: utf-8 -*-
"""Читает обсуждения Flowseal через GraphQL и собирает рекомендации по фейкам.

Токен берётся из переменной окружения GITHUB_TOKEN (в вывод не попадает).
Только чтение.
"""
from __future__ import annotations

import collections
import json
import os
import re
import urllib.request

REPO_OWNER = "Flowseal"
REPO_NAME = "zapret-discord-youtube"
DISCUSSIONS = (18452, 3279, 17548, 13970)
KEYWORDS = ("фейк", "fake", ".bin", "stun", "quic", "repeats", "tls")

QUERY = """
query($owner: String!, $name: String!, $number: Int!) {
  repository(owner: $owner, name: $name) {
    discussion(number: $number) {
      number
      title
      bodyText
      comments(first: 60) {
        nodes { bodyText author { login } }
      }
    }
  }
}
"""


def gql(token: str, number: int) -> dict | None:
    body = json.dumps({"query": QUERY,
                       "variables": {"owner": REPO_OWNER, "name": REPO_NAME, "number": number}}).encode()
    req = urllib.request.Request(
        "https://api.github.com/graphql", data=body,
        headers={"Authorization": f"bearer {token}", "User-Agent": "FreeConnect",
                 "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
    except Exception as exc:  # noqa: BLE001
        print(f"  #{number}: ошибка запроса {type(exc).__name__}: {exc}")
        return None
    if "errors" in data:
        print(f"  #{number}: GraphQL ошибки: {str(data['errors'])[:200]}")
        return None
    return (data.get("data") or {}).get("repository", {}).get("discussion")


def main() -> None:
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if not token:
        print("нет GITHUB_TOKEN в окружении")
        return
    files = collections.Counter()
    for number in DISCUSSIONS:
        print("=" * 72)
        disc = gql(token, number)
        if not disc:
            continue
        print(f"#{disc['number']}: {disc['title'][:90]}")
        texts = [disc.get("bodyText") or ""]
        for node in (disc.get("comments") or {}).get("nodes", []):
            texts.append(node.get("bodyText") or "")
        for text in texts:
            for name in re.findall(r"([A-Za-z0-9_.\-]+\.bin)", text):
                files[name] += 1
        # печатаем только то, что относится к фейкам
        shown = 0
        for text in texts:
            low = text.lower()
            if not any(k in low for k in KEYWORDS):
                continue
            clean = " ".join(text.split())
            print(f"  - {clean[:300]}")
            shown += 1
            if shown >= 12:
                break
    print()
    print("=== ИТОГО .bin по этим обсуждениям ===")
    for name, count in files.most_common(15):
        print(f"  {count:3}x {name}")


if __name__ == "__main__":
    main()
