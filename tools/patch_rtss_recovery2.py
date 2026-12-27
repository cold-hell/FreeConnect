# -*- coding: utf-8 -*-
"""app.py: освобождение мьютекса перед авто-перезапуском + быстрый путь при мёртвом WebView2."""
from pathlib import Path

p = Path(r"C:\Users\Pavel Durov\Desktop\work\deepseek\FreeConnect\freeconnect\app.py")
t = p.read_text(encoding="utf-8")
changed = []

OLD = '''        _log("boot recovery: интерфейс не подтвердил загрузку за 12с — перезагружаю страницу")
        try:
            w = api._win or api._window()
            if w is not None:
                w.load_url(str(_ui_dir() / "index.html"))
        except Exception as e:  # noqa: BLE001
            _log(f"boot recovery: load_url ошибка: {e}")
        time.sleep(8)
        if getattr(api, "_boot_ok", False):
            _log("boot recovery: перезагрузка помогла")
            return
        _log("boot recovery: не помогло — перезапускаю приложение")
        try:
            import subprocess as _sp
            args = [sys.executable] + (["--tray"] if getattr(api, "autostart_mode", False) else [])
            _sp.Popen(args, cwd=str(Path(sys.executable).parent), close_fds=True,
                      creationflags=0x00000008 | 0x08000000)
        except Exception as e:  # noqa: BLE001
            _log(f"boot recovery: перезапуск не удался: {e}")
            return
        time.sleep(1.0)
        try:
            os._exit(0)
        except Exception:  # noqa: BLE001
            pass'''
NEW = '''        _log("boot recovery: интерфейс не подтвердил загрузку за 12с — перезагружаю страницу")
        reloaded = False
        try:
            w = api._win or api._window()
            if w is not None:
                w.load_url(str(_ui_dir() / "index.html"))
                reloaded = True
        except Exception as e:  # noqa: BLE001
            _log(f"boot recovery: load_url ошибка: {e}")
        if reloaded:
            time.sleep(8)
            if getattr(api, "_boot_ok", False):
                _log("boot recovery: перезагрузка помогла")
                return
        _log("boot recovery: не помогло — перезапускаю приложение")
        try:
            import subprocess as _sp
            args = [sys.executable] + (["--tray"] if getattr(api, "autostart_mode", False) else [])
            _sp.Popen(args, cwd=str(Path(sys.executable).parent), close_fds=True,
                      creationflags=0x00000008 | 0x08000000)
        except Exception as e:  # noqa: BLE001
            _log(f"boot recovery: перезапуск не удался: {e}")
            return
        # НОВЫЙ процесс стартует сразу и упрётся в наш мьютекс «одна копия» — поэтому
        # отпускаем его ДО выхода (иначе новый экземпляр молча завершится).
        time.sleep(0.4)
        _release_single_instance()
        time.sleep(2.0)
        try:
            os._exit(0)
        except Exception:  # noqa: BLE001
            pass'''
if OLD in t:
    t = t.replace(OLD, NEW, 1)
    changed.append("boot recovery: мьютекс + быстрый путь")

HELPER_ANCHOR = "def _boot_recovery_watchdog(api) -> None:"
HELPER = '''def _release_single_instance() -> None:
    """Отпустить мьютекс «одна копия», чтобы новый процесс (авто-перезапуск) смог стартовать."""
    global _SINGLE_INSTANCE_HANDLE
    try:
        import ctypes
        h = _SINGLE_INSTANCE_HANDLE
        if h:
            k32 = ctypes.windll.kernel32
            k32.CloseHandle.argtypes = [ctypes.c_void_p]
            k32.CloseHandle(ctypes.c_void_p(int(h)))
            _SINGLE_INSTANCE_HANDLE = None
    except Exception:  # noqa: BLE001
        pass


def _boot_recovery_watchdog(api) -> None:'''
if "def _release_single_instance" not in t and HELPER_ANCHOR in t:
    t = t.replace(HELPER_ANCHOR, HELPER, 1)
    changed.append("helper _release_single_instance")

p.write_text(t, encoding="utf-8", newline="")
print("изменено:", changed or "ничего")
