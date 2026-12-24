# -*- coding: utf-8 -*-
"""Глубокий поиск (генерация стратегий) написан под winws 1.x — блокируем на zapret2."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

s = ROOT / "freeconnect" / "strategies.py"
t = s.read_text(encoding="utf-8")
if "def is_zapret2(" not in t:
    anchor = "def load_strategies("
    add = '''def is_zapret2() -> bool:
    """Загружены ли стратегии формата zapret 2.0.0 (winws2)."""
    try:
        return str(json.loads(Path(paths.STRATEGIES_JSON).read_text(encoding="utf-8"))
                   .get("format") or "") == "zapret2"
    except Exception:  # noqa: BLE001
        return False


def load_strategies('''
    t = t.replace(anchor, add, 1)
    s.write_text(t, encoding="utf-8", newline="")
    print("strategies.py: is_zapret2() добавлен")

a = ROOT / "freeconnect" / "app.py"
at = a.read_text(encoding="utf-8")
OLD = '''    def start_deep_search(self) -> None:
        if self._searching:
            return
        self._searching = True
        self._cancel.clear()
        threading.Thread(target=self._run_deep, daemon=True).start()'''
NEW = '''    def start_deep_search(self) -> None:
        if self._searching:
            return
        # Глубокая генерация стратегий работает с аргументами winws 1.x (--dpi-desync).
        # Со стратегиями zapret 2.0.0 (winws2, --lua-desync) она несовместима —
        # временно выключена, чтобы не плодить заведомо битые свои стратегии.
        try:
            from . import strategies as _st
            if _st.is_zapret2():
                self._push("onError", "Глубокая генерация стратегий пока недоступна "
                                      "на ядре zapret 2.0 — используйте обычный поиск.")
                return
        except Exception:  # noqa: BLE001
            pass
        self._searching = True
        self._cancel.clear()
        threading.Thread(target=self._run_deep, daemon=True).start()'''
if OLD in at:
    at = at.replace(OLD, NEW, 1)
    a.write_text(at, encoding="utf-8", newline="")
    print("app.py: deep search отключён для zapret2")
else:
    print("ВНИМАНИЕ: start_deep_search не найден")
