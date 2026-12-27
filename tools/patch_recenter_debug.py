# -*- coding: utf-8 -*-
"""app.py: диагностика/ретрай в _recenter_window."""
from pathlib import Path

p = Path(r"C:\Users\Pavel Durov\Desktop\work\deepseek\FreeConnect\freeconnect\app.py")
t = p.read_text(encoding="utf-8")

OLD = '''        u = ctypes.windll.user32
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
        _log(f"recenter: окно {w}x{h} -> ({x},{y})")'''
NEW = '''        u = ctypes.windll.user32
        hwnd = 0
        for _i in range(15):                       # окно могло ещё не появиться/не получить заголовок
            hwnd = u.FindWindowW(None, "FreeConnect")
            if hwnd:
                break
            time.sleep(0.2)
        if not hwnd:
            _log("recenter: окно 'FreeConnect' не найдено")
            return
        r = wintypes.RECT()
        ok = u.GetWindowRect(hwnd, ctypes.byref(r))
        if not ok:
            _log(f"recenter: GetWindowRect не сработал (hwnd={hwnd})")
            return
        w, h = r.right - r.left, r.bottom - r.top
        wa = wintypes.RECT()
        u.SystemParametersInfoW(0x0030, 0, ctypes.byref(wa), 0)  # SPI_GETWORKAREA
        x = wa.left + (wa.right - wa.left - w) // 2
        y = wa.top + (wa.bottom - wa.top - h) // 2
        SWP_NOSIZE, SWP_NOZORDER, SWP_NOACTIVATE = 0x0001, 0x0004, 0x0010
        res = u.SetWindowPos(hwnd, 0, x, y, 0, 0,
                             SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE)
        _log(f"recenter: hwnd={hwnd} окно {w}x{h} -> ({x},{y}) ok={bool(res)} err={ctypes.GetLastError()}")'''
if OLD in t:
    t = t.replace(OLD, NEW, 1)
    p.write_text(t, encoding="utf-8", newline="")
    print("recenter: диагностика + ретрай")
else:
    print("НЕ НАЙДЕН блок recenter")
