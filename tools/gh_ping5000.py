# -*- coding: utf-8 -*-
"""Достаёт тексты конкретных обсуждений про пинг 5000 и печатает советы по фейкам."""
from __future__ import annotations

import collections
import json
import os
import re
import urllib.request

NUMBERS = (16424, 16899, 16819, 17870, 17940, 18094, 18216, 18323, 17638, 16020)
Q = """
query($n: Int!) {
  repository(owner: "Flowseal", name: "zapret-discord-youtube") {
    discussion(number: $n) {
      number title bodyText
      comments(first: 60) { nodes { bodyText author { login } } }
    }
  }
}
"""


def gql(token: str, number: int):
    body = json.dumps({"query": Q, "variables": {"n": number}}).encode()
    req = urllib.request.Request(
        "https://api.github.com/graphql", data=body,
        headers={"Authorization": f"bearer {token}", "User-Agent": "FreeConnect",
                 "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=40) as r:
        data = json.loads(r.read().decode("utf-8", "replace"))
    return ((data.get("data") or {}).get("repository") or {}).get("discussion")


def main() -> None:
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if not token:
        print("нет токена")
        return
    files = collections.Counter()
    for number in NUMBERS:
        try:
            disc = gql(token, number)
        except Exception as exc:  # noqa: BLE001
            print(f"#{number}: ошибка {exc}")
            continue
        if not disc:
            print(f"#{number}: нет данных")
            continue
        print("=" * 72)
        print(f"#{disc['number']}: {disc['title'][:90]}")
        nodes = [{"bodyText": disc.get("bodyText") or "", "author": {"login": "OP"}}]
        nodes += ((disc.get("comments") or {}).get("nodes") or [])
        for node in nodes:
            text = (node.get("bodyText") or "").strip()
            if not text:
                continue
            for name in re.findall(r"([A-Za-z0-9_.\-]+\.bin)", text):
                files[name] += 1
            low = text.lower()
            if any(k in low for k in ("фейк", "fake", ".bin", "repeats", "filter-l7", "rutube")):
                clean = " ".join(text.split())
                who = (node.get("author") or {}).get("login", "?")
                print(f"  - {who}: {clean[:300]}")
    print()
    print("=== .bin в этих обсуждениях ===")
    for name, count in files.most_common(15):
        print(f"  {count:3}x {name}")


if __name__ == "__main__":
    main()
