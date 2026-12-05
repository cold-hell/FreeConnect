# -*- coding: utf-8 -*-
"""Мелкие правки после первого патча: импорт CREATE_NO_WINDOW и raw-докстринг."""
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "freeconnect" / "app.py"
t = APP.read_text(encoding="utf-8")
before = t

t = t.replace('    from .engine import is_admin\n    if not is_admin():',
              '    from .engine import CREATE_NO_WINDOW, is_admin\n    if not is_admin():', 1)
t = t.replace('creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0',
              'creationflags=CREATE_NO_WINDOW', 1)
t = t.replace('def _secure_secret_files() -> None:\n    """Закрывает',
              'def _secure_secret_files() -> None:\n    r"""Закрывает', 1)

APP.write_text(t, encoding="utf-8", newline="")
print("правок применено:", sum(1 for a, b in zip(before.splitlines(), t.splitlines()) if a != b))
print("CREATE_NO_WINDOW импортирован:", "from .engine import CREATE_NO_WINDOW" in t)
print("raw-докстринг:", 'def _secure_secret_files() -> None:\n    r"""' in t)
