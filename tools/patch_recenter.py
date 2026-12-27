# -*- coding: utf-8 -*-
"""app.py: точное центрирование после создания окна (по фактическому rect)."""
from pathlib import Path

p = Path(r"C:\Users\Pavel Durov\Desktop\work\deepseek\FreeConnect\freeconnect\app.py")
t = p.read_text(encoding="utf-8")

# 1) helper _recenter_window — перед def _centered_geometry
ANCHOR = "def _centered_geometry():"
HELPER = '''def _recenter_window() -> None:
    """Точное центрирование по ФАКТИЧЕСКОМУ размеру окна.

    pywebview задаёт Size=600x920 до снятия рамки, а frameless-окно получается
    меньше (на этой машине 584x881) — поэтому по запрошенному размеру центр
    смещён на ~8/20 px. Здесь берём реальный rect и ставим окно ровно по центру
    рабочей области (без панели задач).
    """
    try:
        import ctypes
        from ctypes import wintypes

        u = ctypes.windll.user32
        hwnd = u.FindWindowW(None, "FreeConnect")
        if not hwnd:
            return
        r = wintypes.RECT()
        if not u.GetWindowRect(hwnd, ctypes.byref(r)):
            return
        w, h = r.right - r.left, r.bottom - r.top
        wa = wintypes.RECT()
        u.SystemParametersInfoW(0x0030, 0, ctypes.byref(wa), 0)  # SPI_GETWORKAREA
        x = wa.left + (wa.right - wa.left - w) // 2
        y = wa.top + (wa.bottom - wa.top - h) // 2
        SWP_NOSIZE, SWP_NOZORDER, SWP_NOACTIVATE = 0x0001, 0x0004, 0x0010
        u.SetWindowPos(hwnd, 0, x, y, 0, 0,
                       SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE)
        _log(f"recenter: окно {w}x{h} -> ({x},{y})")
    except Exception as e:  # noqa: BLE001
        _log(f"recenter failed: {e}")


def _centered_geometry():'''
if "def _recenter_window" not in t and ANCHOR in t:
    t = t.replace(ANCHOR, HELPER, 1)
    print("helper _recenter_window добавлен")

# 2) вызов в on_gui_ready (до старта трея)
OLD = '''        _log("gui ready -> start_tray")
        self.start_tray()'''
NEW = '''        _recenter_window()          # pywebview-окно меньше запрошенного — центрируем по факту
        _log("gui ready -> start_tray")
        self.start_tray()'''
if OLD in t:
    t = t.replace(OLD, NEW, 1)
    print("on_gui_ready: вызов _recenter_window")
else:
    print("ВНИМАНИЕ: блок on_gui_ready не найден")

p.write_text(t, encoding="utf-8", newline="")
