# -*- coding: utf-8 -*-
"""Headless автоподбор стратегий 2.0.0 (в elevated-контексте, отдельным процессом)."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(r"C:\Users\Pavel Durov\Desktop\work\deepseek\FreeConnect")
sys.path.insert(0, str(ROOT))

from freeconnect import strategies  # noqa: E402
from freeconnect.engine import Engine  # noqa: E402


def main() -> None:
    from freeconnect.autosearch import search
    from freeconnect import tester

    strategies_list = strategies.load_strategies(include_custom=False)
    out = ROOT / "tmp-zapret2" / "autosearch2.log"

    def log(msg: str) -> None:
        with out.open("a", encoding="utf-8") as f:
            f.write(msg + "\n")

    out.write_text("", encoding="utf-8")
    log(f"стратегий: {len(strategies_list)}")
    eng = Engine()
    results = []
    try:
        res = search(services=list(tester.DEFAULT_TARGETS.keys()),
                     strategies=strategies_list, timeout=5.0, settle=3.0,
                     probe_freeze=True, engine=eng,
                     on_result=lambda sc: (log(f"RESULT {sc.strategy.name}: working={sc.working} "
                                               f"services_ok={sc.services_ok} score={sc.score:.0f}"),
                                           results.append(sc)))
    finally:
        try:
            eng.stop()
        except Exception:
            pass
    rows = []
    for sc in results:
        rows.append({"name": sc.strategy.name, "working": bool(sc.working),
                     "services_ok": sc.services_ok, "score": round(getattr(sc, "score", 0), 1),
                     "error": getattr(sc, "error", "")[:120]})
    (ROOT / "tmp-zapret2" / "autosearch2.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    log("готово")


if __name__ == "__main__":
    main()
