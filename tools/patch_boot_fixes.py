# -*- coding: utf-8 -*-
"""app.py: центрирование окна, show-сигнал (панель задач), autoconnect без --tray,
boot_ok + восстановление зависшего старта, замеры времени старта."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
p = ROOT / "freeconnect" / "app.py"
t = p.read_text(encoding="utf-8")
changed = []

# ============================================================ 1) helpers: show event + geometry
ANCHOR = "def _acquire_single_instance() -> bool:"
HELPERS = '''_SHOW_EVENT_NAME = "Local\\\\FreeConnect_ShowWindow_v1"
_SHOW_EVENT_HANDLE = None
_RUN_T0 = 0.0


def _create_show_event():
    """Именованное событие «показать окно» (первый экземпляр его слушает)."""
    global _SHOW_EVENT_HANDLE
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        k32.CreateEventW.restype = ctypes.c_void_p
        k32.CreateEventW.argtypes = [ctypes.c_void_p, ctypes.c_int,
                                     ctypes.c_int, ctypes.c_wchar_p]
        h = k32.CreateEventW(None, False, False, _SHOW_EVENT_NAME)  # auto-reset
        if h:
            _SHOW_EVENT_HANDLE = h
            return h
    except Exception:  # noqa: BLE001
        pass
    return None


def _signal_show_window() -> bool:
    """Второй экземпляр: попросить уже запущенное приложение показать окно."""
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        k32.OpenEventW.restype = ctypes.c_void_p
        k32.OpenEventW.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_wchar_p]
        h = k32.OpenEventW(0x0002, False, _SHOW_EVENT_NAME)  # EVENT_MODIFY_STATE
        if not h:
            return False
        k32.SetEvent.argtypes = [ctypes.c_void_p]
        k32.CloseHandle.argtypes = [ctypes.c_void_p]
        k32.SetEvent(h)
        k32.CloseHandle(h)
        return True
    except Exception:  # noqa: BLE001
        return False


def _show_signal_watcher(api) -> None:
    """Фоновый поток первого экземпляра: ждёт сигнал «показать окно» и показывает."""
    h = _SHOW_EVENT_HANDLE
    if not h:
        return
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        k32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        k32.WaitForSingleObject.restype = ctypes.c_uint32
        while True:
            r = k32.WaitForSingleObject(h, 1000)
            if r == 0:
                try:
                    api._on_external_show()
                except Exception as e:  # noqa: BLE001
                    _log(f"show watcher error: {e}")
    except Exception as e:  # noqa: BLE001
        _log(f"show watcher failed: {e}")


def _centered_geometry():
    """(width, height, x, y) в логических px — окно по центру рабочей области.

    Учитываем DPI-масштаб: pywebview ждёт логические px и сам умножает на scale.
    Рабочую область (без панели задач) берём у ОСНОВНОГО монитора.
    None — если не удалось определить (тогда позиция по умолчанию pywebview).
    """
    W, H = 600, 920
    try:
        import ctypes
        from ctypes import wintypes

        class RECT(ctypes.Structure):
            _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                        ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_ulong), ("rcMonitor", RECT),
                        ("rcWork", RECT), ("dwFlags", ctypes.c_ulong)]

        user32 = ctypes.windll.user32
        hmon = user32.MonitorFromPoint(wintypes.POINT(0, 0), 1)  # MONITOR_DEFAULTTOPRIMARY
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        if not user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            return None
        wa = mi.rcWork
        pw, ph = wa.right - wa.left, wa.bottom - wa.top
        try:
            dpi = int(user32.GetDpiForSystem())
        except Exception:  # noqa: BLE001
            dpi = 96
        scale = (dpi or 96) / 96.0
        lw, lh = pw / scale, ph / scale
        left, top = wa.left / scale, wa.top / scale
        w = min(W, max(480, int(lw) - 16))
        h = min(H, max(760, int(lh) - 16))
        x = int(round(left + (lw - w) / 2))
        y = int(round(top + (lh - h) / 2))
        return w, h, x, y
    except Exception:  # noqa: BLE001
        return None


def _acquire_single_instance() -> bool:'''
if "_SHOW_EVENT_NAME" not in t and ANCHOR in t:
    t = t.replace(ANCHOR, HELPERS, 1)
    changed.append("helpers: show event + centered geometry")

# ============================================================ 2) run(): second instance signals
OLD_SI = '''    if not _acquire_single_instance():
        _log("FreeConnect уже запущен — выходим (одна копия)")
        return
'''
NEW_SI = '''    global _RUN_T0
    _RUN_T0 = time.time()
    if not _acquire_single_instance():
        # Второй запуск (закреплённая иконка на панели задач, ярлык, повторный клик):
        # не плодим окно, а ПРОСИМ первый экземпляр показать своё (named event).
        if _signal_show_window():
            _log("FreeConnect уже запущен — попросил показать окно")
        else:
            _log("FreeConnect уже запущен — выходим (одна копия)")
        return
    _create_show_event()
'''
if OLD_SI in t:
    t = t.replace(OLD_SI, NEW_SI, 1)
    changed.append("run: second instance -> show signal")
else:
    print("ВНИМАНИЕ: блок single instance не найден")

# ============================================================ 3) create_window: centered geometry
OLD_CW = '''    _log(f"create_window (frameless={api.frameless})")
    window = webview.create_window(
        "FreeConnect",
        url=str(index),
        js_api=api,
        width=600,
        height=920,
        min_size=(480, 760),
        background_color="#070912",
        frameless=api.frameless,
        # easy_drag у pywebview для frameless-окон включён ПО УМОЛЧАНИЮ и позволяет
        # тащить окно за ЛЮБУЮ точку — из-за этого зажатие ЛКМ в текстовом поле
        # двигало окно вместо выделения текста. Выключаем: тащить можно за полосу
        # .pywebview-drag-region (шапка), а в полях работает нормальное выделение.
        easy_drag=False,
        hidden=minimized,
    )
    api._win = window
'''
NEW_CW = '''    geo = _centered_geometry()
    if geo:
        win_w, win_h, win_x, win_y = geo
        _log(f"create_window (frameless={api.frameless}, {win_w}x{win_h} @ {win_x},{win_y})")
    else:
        win_w, win_h, win_x, win_y = 600, 920, None, None
        _log(f"create_window (frameless={api.frameless}, без геометрии)")
    window = webview.create_window(
        "FreeConnect",
        url=str(index),
        js_api=api,
        width=win_w,
        height=win_h,
        x=win_x,
        y=win_y,
        min_size=(480, 760),
        background_color="#070912",
        frameless=api.frameless,
        # easy_drag у pywebview для frameless-окон включён ПО УМОЛЧАНИЮ и позволяет
        # тащить окно за ЛЮБУЮ точку — из-за этого зажатие ЛКМ в текстовом поле
        # двигало окно вместо выделения текста. Выключаем: тащить можно за полосу
        # .pywebview-drag-region (шапка), а в полях работает нормальное выделение.
        easy_drag=False,
        hidden=minimized,
    )
    api._win = window
    threading.Thread(target=_show_signal_watcher, args=(api,), daemon=True,
                     name="show-signal").start()
'''
if OLD_CW in t:
    t = t.replace(OLD_CW, NEW_CW, 1)
    changed.append("create_window: centered geometry + show watcher")
else:
    print("ВНИМАНИЕ: блок create_window не найден")

# ============================================================ 4) autoconnect: no --tray gate + retry
OLD_AC = '''            if self.autostart_mode and auto and self.strategy_name:
                # На свежей загрузке WinDivert-драйвер/сеть могут быть не готовы —
                # winws падает кодом 1. Ретраим с паузой, пока не поднимется.
                for attempt in range(1, 6):
                    _log(f"autoconnect attempt {attempt}…")
                    self.enable()
                    if self.enabled:
                        break
                    _log(f"autoconnect attempt {attempt} failed")
                    time.sleep(4)
                _log(f"autoconnect: enabled={self.enabled}")'''
NEW_AC = '''            # Автовключение — при ЛЮБОМ запуске (ярлык/панель задач/задача/установщик),
            # если включён auto_enable. Раньше было только при запуске с --tray, из-за
            # чего «приложение открылось, а обход выключен».
            if auto and self.strategy_name:
                # На свежей загрузке WinDivert-драйвер/сеть могут быть не готовы —
                # winws падает кодом 1. Ретраим с паузой, пока не поднимется.
                for attempt in range(1, 7):
                    _log(f"autoconnect attempt {attempt}…")
                    self.enable()
                    if self.enabled:
                        break
                    _log(f"autoconnect attempt {attempt} failed")
                    time.sleep(min(2 * attempt, 6))
                _log(f"autoconnect: enabled={self.enabled} (+{time.time() - _RUN_T0:.1f}s)")
                if not self.enabled:
                    threading.Thread(target=self._autoconnect_retry, daemon=True,
                                     name="autoconnect-retry").start()'''
if OLD_AC in t:
    t = t.replace(OLD_AC, NEW_AC, 1)
    changed.append("autoconnect: без --tray + ретраи")
else:
    print("ВНИМАНИЕ: блок autoconnect не найден")

# метод _autoconnect_retry + boot_ok + _on_external_show — перед def _tray_show
ANCHOR2 = "    def _tray_show(self) -> None:"
ADD2 = '''    def _autoconnect_retry(self) -> None:
        """Автовключение не удалось при старте (драйвер/сеть ещё не готовы) — не
        сдаёмся навсегда: пробуем в фоне до ~3 минут."""
        try:
            deadline = time.time() + 180
            n = 0
            while time.time() < deadline and not self.enabled:
                time.sleep(15)
                if self.enabled or self._searching:
                    return
                n += 1
                _log(f"autoconnect retry {n}…")
                try:
                    self.enable()
                except Exception as e:  # noqa: BLE001
                    _log(f"autoconnect retry err: {e}")
                if self.enabled:
                    _log(f"autoconnect: enabled после повтора (+{time.time() - _RUN_T0:.1f}s)")
                    if self.tray:
                        try:
                            self.tray.set_active(True)
                        except Exception:  # noqa: BLE001
                            pass
                    self._push("onExternalState", self._state())
                    return
            if not self.enabled:
                _log("autoconnect: не удалось включить после всех попыток")
        except Exception as e:  # noqa: BLE001
            _log(f"autoconnect retry failed: {e}")

    def boot_ok(self) -> bool:
        """JS подтвердил: интерфейс загружен (сплэш убран)."""
        self._boot_ok = True
        _log(f"JS BOOT OK (интерфейс загружен, +{time.time() - _RUN_T0:.1f}s)")
        return True

    def _on_external_show(self) -> None:
        """Второй экземпляр попросил показать окно (клик по закреплённой иконке).
        Если старт ещё не подтверждён (JS не дошёл до конца загрузки) — перезагружаем
        страницу: это лечит «зависший» старт."""
        try:
            w = self._win or self._window()
            if w is None:
                return
            if not getattr(self, "_boot_ok", False):
                try:
                    w.load_url(str(_ui_dir() / "index.html"))
                    _log("show signal: страница перезагружена (boot не подтверждён)")
                except Exception as e:  # noqa: BLE001
                    _log(f"show signal: reload failed: {e}")
            w.show()
            w.restore()
            try:
                self._push("onExternalState", self._state())
            except Exception:  # noqa: BLE001
                pass
            _log("show signal: окно показано")
        except Exception as e:  # noqa: BLE001
            _log(f"show signal error: {e}")

    def _tray_show(self) -> None:'''
if "def _autoconnect_retry" not in t and ANCHOR2 in t:
    t = t.replace(ANCHOR2, ADD2, 1)
    changed.append("методы: _autoconnect_retry, boot_ok, _on_external_show")

# self._boot_ok = False в __init__
OLD_INIT = "        self.enabled = False\n        self.strategy_name: str | None = self.cfg.get(\"strategy\")"
NEW_INIT = "        self.enabled = False\n        self._boot_ok = False    # JS подтвердил загрузку интерфейса\n        self.strategy_name: str | None = self.cfg.get(\"strategy\")"
if "self._boot_ok = False" not in t and OLD_INIT in t:
    t = t.replace(OLD_INIT, NEW_INIT, 1)
    changed.append("__init__: _boot_ok")

# ============================================================ 5) time stamps: GUI READY / diagnostics done
OLD_GUI = '        _log("GUI READY (webview loaded, gui-loop started)")'
NEW_GUI = '        _log(f"GUI READY (webview loaded, gui-loop started, +{time.time() - _RUN_T0:.1f}s)")'
if OLD_GUI in t:
    t = t.replace(OLD_GUI, NEW_GUI, 1)
    changed.append("GUI READY: +время старта")

OLD_DONE = '        _log("diagnostics done")'
NEW_DONE = '        _log(f"diagnostics done (+{time.time() - _RUN_T0:.1f}s)")'
if OLD_DONE in t:
    t = t.replace(OLD_DONE, NEW_DONE, 1)
    changed.append("diagnostics done: +время старта")

p.write_text(t, encoding="utf-8", newline="")
print("изменено:", changed or "ничего")
