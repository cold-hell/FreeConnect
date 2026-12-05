# -*- coding: utf-8 -*-
"""Ищет обсуждения про пинг 5000 и собирает, какие фейки советуют.

Токен из GITHUB_TOKEN. Только чтение.
"""
from __future__ import annotations

import collections
import json
import os
import re
import urllib.request

Q = """
query($q: String!, $n: Int!) {
  search(query: $q, type: DISCUSSION, first: $n) {
    nodes {
      ... on Discussion {
        number
        title
        bodyText
        comments(first: 50) { nodes { bodyText } }
      }
    }
  }
}
"""


def gql(token: str, query: str, number: int = 8):
    body = json.dumps({"query": Q, "variables": {"q": query, "n": number}}).encode()
    req = urllib.request.Request(
        "https://api.github.com/graphql", data=body,
        headers={"Authorization": f"bearer {token}", "User-Agent": "FreeConnect",
                 "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=40) as r:
        data = json.loads(r.read().decode("utf-8", "replace"))
    if "errors" in data:
        print("  GraphQL:", str(data["errors"])[:200])
        return []
    return ((data.get("data") or {}).get("search") or {}).get("nodes", []) or []


def main() -> None:
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if not token:
        print("нет токена")
        return
    queries = [
        'repo:Flowseal/zapret-discord-youtube "5000" in:title',
        'repo:Flowseal/zapret-discord-youtube "пинг" in:title',
        'repo:Flowseal/zapret-discord-youtube "фейк" in:body',
    ]
    seen: dict[int, dict] = {}
    for q in queries:
        try:
            for node in gql(token, q, 10):
                if node and node.get("number"):
                    seen.setdefault(node["number"], node)
        except Exception as exc:  # noqa: BLE001
            print(f"  ошибка поиска: {exc}")

    print("найдено обсуждений:", len(seen))
    files = collections.Counter()
    advice: list[tuple[int, str]] = []
    for num, node in sorted(seen.items()):
        title = (node.get("title") or "")[:80]
        texts = [node.get("bodyText") or ""]
        texts += [(c.get("bodyText") or "") for c in ((node.get("comments") or {}).get("nodes") or [])]
        for text in texts:
            for name in re.findall(r"([A-Za-z0-9_.\-]+\.bin)", text):
                files[name] += 1
        for text in texts:
            low = text.lower()
            if any(k in low for k in ("фейк", "fake", ".bin", "repeats", "filter-l7")):
                clean = " ".join(text.split())
                if len(clean) > 30:
                    advice.append((num, clean[:240]))
        print(f"  #{num} {title}")

    print()
    print("=== ТОП .bin по найденным обсуждениям ===")
    for name, count in files.most_common(15):
        print(f"  {count:3}x {name}")
    print()
    print("=== Что советуют (по 1 примеру на обсуждение) ===")
    shown: set[int] = set()
    for num, text in advice:
        if num in shown:
            continue
        shown.add(num)
        print(f"  #{num}: {text}")


if __name__ == "__main__":
    main()
