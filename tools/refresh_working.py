# -*- coding: utf-8 -*-
"""Headless-прогон штатного поиска стратегий (как кнопка «Поиск стратегий»).

Обновляет config.json: working (оценки с winws2 1.0.9) и strategy (лучшая).
Запускать ОТ АДМИНИСТРАТОРА, при остановленном приложении.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(r"C:\Users\Pavel Durov\Desktop\work\deepseek\FreeConnect")
sys.path.insert(0, str(ROOT))

from freeconnect import app as appmod  # noqa: E402
from freeconnect import config, strategies  # noqa: E402
from freeconnect.autosearch import search  # noqa: E402
from freeconnect.engine import Engine  # noqa: E402

OUT = ROOT / "tmp-zapret2" / "refresh_working.json"
LOG = ROOT / "tmp-zapret2" / "refresh_working.log"


def main() -> None:
    LOG.write_text("", encoding="utf-8")

    def log(m: str) -> None:
        with LOG.open("a", encoding="utf-8") as f:
            f.write(m + "\n")

    t0 = time.time()
    log(f"старт {time.strftime('%H:%M:%S')}")
    eng = Engine()
    res = []
    try:
        results = search(engine=eng,
                         on_result=lambda sc: res.append(sc))
    finally:
        try:
            eng.stop()
        except Exception:  # noqa: BLE001
            pass

    items = [appmod._score_to_item(r) for r in results]
    offerable = [it for it in items if appmod._is_offerable(it)]
    log(f"стратегий протестировано: {len(results)}, offerable: {len(offerable)}")
    for it in sorted(items, key=lambda x: -x.get("discord", 0) * 3 - x.get("youtube", 0)):
        log(f"  {it['name']:22} d={it['discord']} y={it['youtube']} "
            f"dok={it['discord_ok']} yok={it['youtube_ok']} lat={it['latency']} "
            f"working={it['working']}")

    cfg = config.load()
    cfg["working"] = offerable
    working = [it for it in offerable if it["working"]]
    if working:
        cfg["strategy"] = working[0]["name"]
    config.save(cfg)
    log(f"config обновлён: working={len(offerable)}, strategy={cfg.get('strategy')}")
    OUT.write_text(json.dumps(offerable, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"готово за {time.time() - t0:.0f} с")


if __name__ == "__main__":
    main()
