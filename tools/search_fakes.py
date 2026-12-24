# -*- coding: utf-8 -*-
import json, os, urllib.parse, urllib.request

TOK = os.environ.get("GITHUB_TOKEN", "")
QS = [
    'repo:Flowseal/zapret-discord-youtube is:issue stun updated:>=2026-11-25',
    'repo:Flowseal/zapret-discord-youtube is:issue ACTIVE_GAME updated:>=2026-11-25',
    'repo:Flowseal/zapret-discord-youtube is:issue ACTIVE_DISCORD updated:>=2026-11-25',
    'repo:Flowseal/zapret-discord-youtube is:issue "replace active fakes" updated:>=2026-11-25',
    'repo:Flowseal/zapret-discord-youtube is:issue фейк updated:>=2026-11-25',
    'repo:Flowseal/zapret-discord-youtube is:issue "game filter" updated:>=2026-12-10',
    'repo:Flowseal/zapret-discord-youtube is:issue "ipset none" updated:>=2026-11-25',
    'repo:Flowseal/zapret-discord-youtube is:issue "ipset any" updated:>=2026-11-25',
]
for q in QS:
    u = 'https://api.github.com/search/issues?per_page=8&sort=updated&order=desc&q=' + urllib.parse.quote(q)
    r = urllib.request.Request(u, headers={'User-Agent': 'FC', 'Accept': 'application/vnd.github+json', 'Authorization': 'bearer ' + TOK})
    try:
        d = json.loads(urllib.request.urlopen(r, timeout=30).read())
        print('\n', q.split('is:issue ')[1][:65], '->', d.get('total_count'))
        for it in d.get('items', [])[:6]:
            print('    #%d %s %s' % (it['number'], it['updated_at'][:10], it['title'][:72]))
    except Exception as e:  # noqa: BLE001
        print('ERR', e)
