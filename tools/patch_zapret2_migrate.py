# -*- coding: utf-8 -*-
"""Миграция списка рабочих стратегий после перехода на zapret 2.0.0."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
a = ROOT / "freeconnect" / "app.py"
t = a.read_text(encoding="utf-8")
changed = []

# 1) метод миграции — перед _find_strategy
ANCHOR = "    def _find_strategy(self, name: str) -> Strategy | None:"
MIG = '''    def _migrate_zapret2(self) -> None:
        """После перехода на zapret 2.0.0 чистит список рабочих стратегий:
        убирает названия, которых больше нет (например старые свои FreeConnect #N,
        сделанные под winws 1.x), и при необходимости выбирает FAKE TLS AUTO."""
        try:
            from . import strategies as _st
            if not _st.is_zapret2():
                return
            valid = {s.name for s in _st.load_strategies(include_custom=True)}
            before = len(self.working)
            self.working = [w for w in self.working if w.get("name") in valid]
            if self.strategy_name not in valid:
                self.strategy_name = ("FAKE TLS AUTO" if "FAKE TLS AUTO" in valid
                                      else (sorted(valid)[0] if valid else None))
            self._save()
            _log(f"migrate zapret2: working {before} -> {len(self.working)}, "
                 f"strategy={self.strategy_name}")
        except Exception as e:  # noqa: BLE001
            _log(f"migrate zapret2 failed: {e}")

    def _find_strategy(self, name: str) -> Strategy | None:'''
if "def _migrate_zapret2(" not in t and ANCHOR in t:
    t = t.replace(ANCHOR, MIG, 1)
    changed.append("метод _migrate_zapret2")

# 2) не подмешивать старые custom в список в _state()
OLD_CUSTOM = '''            for s in load_custom():
                if s.name not in names:
                    working.append({"id": s.name, "name": s.name, "discord": 3,
                                    "youtube": 3, "latency": None, "working": True, "custom": True})'''
NEW_CUSTOM = '''            for s in load_custom():
                if any(a.startswith("--dpi-desync=") for a in s.args):
                    continue        # стратегия старого формата (winws 1.x) — несовместима
                if s.name not in names:
                    working.append({"id": s.name, "name": s.name, "discord": 3,
                                    "youtube": 3, "latency": None, "working": True, "custom": True})'''
if OLD_CUSTOM in t:
    t = t.replace(OLD_CUSTOM, NEW_CUSTOM, 1)
    changed.append("фильтр legacy custom в _state()")

# 3) вызов из run() сразу после api = Api()
OLD_RUN = "    api = Api()\n"
NEW_RUN = "    api = Api()\n    api._migrate_zapret2()   # почистить список стратегий после перехода на zapret2\n"
if "api._migrate_zapret2()" not in t and OLD_RUN in t:
    t = t.replace(OLD_RUN, NEW_RUN, 1)
    changed.append("вызов в run()")

a.write_text(t, encoding="utf-8", newline="")
print("изменено:", changed or "ничего (якоря не найдены)")
