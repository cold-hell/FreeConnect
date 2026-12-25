# -*- coding: utf-8 -*-
"""Смоук: 3 кандидата глубокого поиска реально запускаются на winws2 и тестируются."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(r"C:\Users\Pavel Durov\Desktop\work\deepseek\FreeConnect")
sys.path.insert(0, str(ROOT))

from freeconnect import deepsearch, strategies  # noqa: E402
from freeconnect.autosearch import evaluate_strategy  # noqa: E402
from freeconnect.engine import Engine  # noqa: E402
from freeconnect.tester import DEFAULT_TARGETS  # noqa: E402

OUT = ROOT / "tmp-zapret2" / "deepsmoke.log"


def main() -> None:
    lines = []

    def log(m: str) -> None:
        lines.append(m)
        OUT.write_text("\n".join(lines), encoding="utf-8")

    sts = strategies.load_strategies(include_custom=False)
    base = next((s for s in sts if s.name == "SIMPLE FAKE"), sts[0])
    cands = deepsearch.generate_candidates([base], 8, seed=7)
    log(f"base={base.name}, кандидатов={len(cands)}")
    eng = Engine()
    ok = 0
    try:
        for c in cands[:3]:
            sc = evaluate_strategy(eng, c, list(DEFAULT_TARGETS.keys()), timeout=5.0, settle=3.0)
            log(f"  {c.name}: working={sc.working} services_ok={sc.services_ok} "
                f"label={sc.result_label()!r} score={sc.score:.0f}")
            if sc.working:
                ok += 1
    finally:
        try:
            eng.stop()
        except Exception:  # noqa: BLE001
            pass
    log(f"рабочих кандидатов: {ok}/3")


if __name__ == "__main__":
    main()
