# -*- coding: utf-8 -*-
"""Переход YouTube WS на wssize_fixer (main после 2.0.0: winws2 1.0.9)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
s = ROOT / "freeconnect" / "strategies.py"
t = s.read_text(encoding="utf-8")

OLD = '''    options = ["--wf-tcp-empty=1", "--ipcache-hostname=1",
               f"--lua-init=@{lua_dir}/wssize-compensate.lua",
               f"--lua-init=@{lua_dir}/wssize-retry.lua"]
    options += _YT_WS_EXTRA.get(mode, [])
    profile = [
        "--name=GooglevideoWS", "--filter-tcp=443",
        "--hostlist-domains=googlevideo.com", "--payload=all",
        "--in-range=-s1", "--lua-desync=wssize_first_retry",
        "--lua-desync=wssize_compensate", "--in-range=x",
        "--lua-desync=wssize:wsize=1:scale=1", "--payload=tls_client_hello",
    ] + list(_YT_WS_ACTIONS.get(mode, [])) + ["--new"]
    return options, profile'''
NEW = '''    # main после 2.0.0 (zapret2 v1.0.9): wssize_fixer вместо wssize-compensate.lua
    options = ["--wf-tcp-empty=1", "--ipcache-hostname=1",
               f"--lua-init=@{lua_dir}/wssize-retry.lua"]
    options += _YT_WS_EXTRA.get(mode, [])
    profile = [
        "--name=GooglevideoWS", "--filter-tcp=443",
        "--hostlist-domains=googlevideo.com", "--payload=all",
        "--lua-desync=wssize_first_retry",
        "--lua-desync=wssize_fixer:wsize=1:scale=1",
        "--payload=tls_client_hello",
    ] + list(_YT_WS_ACTIONS.get(mode, [])) + ["--new"]
    return options, profile'''
if OLD in t:
    t = t.replace(OLD, NEW, 1)
    s.write_text(t, encoding="utf-8", newline="")
    print("strategies.py: YouTube WS -> wssize_fixer")
else:
    print("ВНИМАНИЕ: блок youtube_ws_tokens не найден (уже изменён?)")

# ------ тесты
tp = ROOT / "tests" / "test_youtube_ws.py"
tt = tp.read_text(encoding="utf-8")
tt = tt.replace('self.assertIn("--lua-desync=wssize:wsize=1:scale=1", joined)',
                'self.assertIn("--lua-desync=wssize_fixer:wsize=1:scale=1", joined)')
tt = tt.replace('self.assertTrue(any("wssize-compensate.lua" in a for a in args))\n', '')
tt = tt.replace('self.assertNotIn("wssize", joined)', 'self.assertNotIn("GooglevideoWS", joined)')
tp.write_text(tt, encoding="utf-8", newline="")
print("test_youtube_ws.py обновлён")
