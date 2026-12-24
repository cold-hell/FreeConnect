# -*- coding: utf-8 -*-
"""Резолвит аргументы 2.0.0 стратегии для тестового рантайма (без приложения)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RT = ROOT / "tmp-zapret2" / "runtime-test"
BIN, LISTS, LUA = RT / "bin", RT / "lists", RT / "lua"


def resolve(strategy: dict, yt_mode: str = "ws-disorder", game_filter: bool = True) -> list[str]:
    b = str(BIN).replace("\\", "/")
    l = str(LISTS).replace("\\", "/")
    u = str(LUA).replace("\\", "/")
    game_ports = "1024-65535" if game_filter else "12"

    ws_actions = {
        "ws-fake": ["--lua-desync=fake:blob=gz:tcp_seq=-10000:tcp_ack=-66000:ip_id=zero:repeats=5",
                    "--lua-desync=multidisorder:pos=1,midsld:ip_id=zero"],
        "ws-disorder": ["--lua-desync=multidisorder:pos=1,midsld-1:ip_id=zero"],
        "ws-disorder2": ["--lua-desync=multidisorder:pos=1,sld+2,midsld+2,endhost-3:ip_id=zero"],
    }.get(yt_mode, [])
    ws_extra = ["--blob=gz:0x00000000"] if yt_mode == "ws-fake" else []
    ws_options = []
    ws_profile = []
    if yt_mode != "disabled":
        ws_options = ["--wf-tcp-empty=1", "--ipcache-hostname=1",
                      f"--lua-init=@{u}/wssize-compensate.lua",
                      f"--lua-init=@{u}/wssize-retry.lua"] + ws_extra
        ws_profile = ["--name=GooglevideoWS", "--filter-tcp=443",
                      "--hostlist-domains=googlevideo.com", "--payload=all",
                      "--in-range=-s1", "--lua-desync=wssize_first_retry",
                      "--lua-desync=wssize_compensate", "--in-range=x",
                      "--lua-desync=wssize:wsize=1:scale=1", "--payload=tls_client_hello",
                      *ws_actions, "--new"]

    out: list[str] = []
    for a in strategy["args"]:
        if a == "{YT_WS_OPTIONS}":
            out.extend(ws_options)
            continue
        if a == "{YT_WS_PROFILE}":
            out.extend(ws_profile)
            continue
        a = (a.replace("{BIN}", b).replace("{LISTS}", l).replace("{LUA}", u)
              .replace("{GAME_TCP}", game_ports).replace("{GAME_UDP}", game_ports))
        out.append(a)
    return out


def main() -> None:
    name = sys.argv[1] if len(sys.argv) > 1 else "FAKE TLS AUTO"
    mode = sys.argv[2] if len(sys.argv) > 2 else "ws-disorder"
    data = json.loads((ROOT / "tmp-zapret2" / "strategies2.json").read_text(encoding="utf-8"))
    st = next(s for s in data["strategies"] if s["name"] == name)
    args = resolve(st, mode)
    out = ROOT / "tmp-zapret2" / "test-args.json"
    out.write_text(json.dumps(args, ensure_ascii=False), encoding="utf-8")
    print(f"{name} / {mode}: {len(args)} аргументов -> {out}")


if __name__ == "__main__":
    main()
