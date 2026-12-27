# -*- coding: utf-8 -*-
"""app.py: отпускать мьютекс ДО Popen нового процесса."""
from pathlib import Path

p = Path(r"C:\Users\Pavel Durov\Desktop\work\deepseek\FreeConnect\freeconnect\app.py")
t = p.read_text(encoding="utf-8")

OLD = '''        try:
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
NEW = '''        try:
            import subprocess as _sp
            # ВАЖНО: сначала отпускаем мьютекс «одна копия» — иначе новый процесс
            # стартует, увидит мьютекс и молча выйдет (проверено 19:15:10).
            _release_single_instance()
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
if OLD in t:
    p.write_text(t.replace(OLD, NEW, 1), encoding="utf-8", newline="")
    print("порядок исправлен: release -> Popen -> exit")
else:
    print("НЕ НАЙДЕН блок перезапуска")
