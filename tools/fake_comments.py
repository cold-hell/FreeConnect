# -*- coding: utf-8 -*-
"""Комментарии, где упоминаются фейки/блобы, по выбранным issue."""
import json, os, re, sys, urllib.request

TOK = os.environ.get("GITHUB_TOKEN", "")
REPO = "Flowseal/zapret-discord-youtube"
NUMS = [int(x) for x in sys.argv[1:]]
RX = re.compile(r"фейк|fake|блоб|blob|stun|ACTIVE_|замен|подмен", re.I)


def api(u):
    r = urllib.request.Request(u, headers={"User-Agent": "FC", "Accept": "application/vnd.github+json",
                                            "Authorization": "bearer " + TOK})
    return json.loads(urllib.request.urlopen(r, timeout=30).read())


for n in NUMS:
    try:
        it = api(f"https://api.github.com/repos/{REPO}/issues/{n}")
        cs = api(f"https://api.github.com/repos/{REPO}/issues/{n}/comments?per_page=100")
    except Exception as e:  # noqa: BLE001
        print(n, "ERR", e); continue
    print("=" * 75)
    print(f"#{n} {it['title'][:80]} ({it['created_at'][:10]}, комм {len(cs)})")
    body = " ".join((it.get("body") or "").split())
    if RX.search(body):
        print("  BODY:", body[:400])
    for c in cs:
        b = " ".join((c.get("body") or "").split())
        if RX.search(b):
            print(f"  [{c['created_at'][:10]}] {c['user']['login']}: {b[:330]}")
