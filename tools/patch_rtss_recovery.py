# -*- coding: utf-8 -*-
"""app.py: авто-исключение RTSS для WebView2 + сторож старта (reload/перезапуск)."""
from pathlib import Path

p = Path(r"C:\Users\Pavel Durov\Desktop\work\deepseek\FreeConnect\freeconnect\app.py")
t = p.read_text(encoding="utf-8")
changed = []

# ---------------------------------------------------------------- helpers
ANCHOR = "def _recenter_window() -> None:"
HELPERS = '''_RTSS_PROFILE = """[OSD]
EnableOSD=0
EnableBgnd=0
EnableFill=0
EnableStat=0
BaseColor=FFFFFFFF
BgndColor=00000000
FillColor=80000000
PositionX=1
PositionY=3
ZoomRatio=2
CoordinateSpace=0
EnableFrameColorBar=0
FrameColorBarMode=0
RefreshPeriod=500
IntegerFramerate=1
MaximumFrametime=1
EnableFrametimeHistory=0
FrametimeHistoryWidth=-32
FrametimeHistoryHeight=-4
FrametimeHistoryStyle=0
ScaleToFit=0
[Statistics]
FramerateAveragingInterval=1000
PeakFramerateCalc=0
PercentileCalc=0
FrametimeCalc=0
PercentileBuffer=0
[Framerate]
Limit=0
LimitDenominator=1
LimitTime=0
LimitTimeDenominator=1
PassiveWait=1
SyncTimeout=0
SyncScanline0=0
SyncScanline1=0
SyncPeriods=0
SyncLimiter=3
SyncDisplay=0
ReflexLowLatency=0
ReflexLowLatencyBoost=0
ReflexGetLatency=0
[Hooking]
EnableHooking=0
EnableFloatingInjectionAddress=1
EnableDynamicOffsetDetection=0
HookLoadLibrary=0
HookDirectDraw=0
HookDirect3D8=0
HookDirect3D9=0
HookDirect3DSwapChain9Present=0
HookDXGI=0
HookDirect3D12=0
HookOpenGL=0
HookVulkan=0
InjectionDelay=15000
UseDetours=0
[Font]
Height=-9
Weight=400
Face=Unispace
Load=
[RendererDirect3D8]
Implementation=2
[RendererDirect3D9]
Implementation=2
[RendererDirect3D10]
Implementation=2
[RendererDirect3D11]
Implementation=2
[RendererDirect3D12]
Implementation=2
[RendererOpenGL]
Implementation=2
[RendererVulkan]
Implementation=2
"""


def _ensure_rtss_exclusion() -> None:
    """RivaTuner Statistics Server (MSI Afterburner/RTSS) хукает WebView2 и роняет его
    (0xC0000005 в RTSSHooks64.dll — подтверждено по 6 краш-дампам 27.12.2026).

    Лечится профилем-исключением для msedgewebview2.exe с EnableHooking=0
    (в UI RTSS это «Application detection level = None»). Если RTSS установлен и
    профиля ещё нет — создаём его сами (приложение запущено от админа).
    """
    try:
        pf86 = os.environ.get("ProgramFiles(x86)") or r"C:\\Program Files (x86)"
        rt = Path(pf86) / "RivaTuner Statistics Server"
        prof_dir = rt / "Profiles"
        if not prof_dir.is_dir():
            return
        wrote = []
        for name in ("msedgewebview2.exe.cfg", "FreeConnect.exe.cfg"):
            cfg = prof_dir / name
            try:
                if cfg.is_file() and "EnableHooking=0" in cfg.read_text(
                        encoding="utf-8", errors="replace"):
                    continue
                if cfg.is_file():
                    cfg.with_name(cfg.name + ".fc-backup").write_bytes(cfg.read_bytes())
                cfg.write_text(_RTSS_PROFILE, encoding="ascii", errors="replace")
                wrote.append(name)
            except OSError as e:  # noqa: BLE001
                _log(f"rtss: не удалось записать {name}: {e}")
        if not wrote:
            return
        _log(f"rtss: добавлено исключение WebView2 ({', '.join(wrote)}) — перезапускаю RTSS")
        # RTSS читает профили при старте — перезапускаем его (если был запущен)
        try:
            import subprocess as _sp
            was_running = bool(_run_tasklist("RTSS.exe"))
            if was_running:
                _sp.run(["taskkill", "/F", "/IM", "RTSS.exe", "/T"],
                        capture_output=True, timeout=10)
                _sp.run(["taskkill", "/F", "/IM", "RTSSHooksLoader64.exe", "/T"],
                        capture_output=True, timeout=10)
                time.sleep(1.5)
                _sp.Popen([str(rt / "RTSS.exe")], close_fds=True)
                _log("rtss: перезапущен с новым профилем")
        except Exception as e:  # noqa: BLE001
            _log(f"rtss: перезапуск не удался ({e}) — профиль применится после рестарта RTSS")
    except Exception as e:  # noqa: BLE001
        _log(f"rtss: проверка исключения сорвалась: {e}")


def _run_tasklist(image: str) -> bool:
    """Есть ли процесс с таким именем (просто, без psutil)."""
    try:
        import subprocess as _sp
        out = _sp.run(["tasklist", "/FI", f"IMAGENAME eq {image}", "/NH"],
                      capture_output=True, timeout=10,
                      creationflags=0x08000000).stdout.decode("cp866", "replace")
        return image.lower() in out.lower()
    except Exception:  # noqa: BLE001
        return False


def _boot_recovery_watchdog(api) -> None:
    """Сторож старта: если интерфейс не подтвердил загрузку (JS не прислал boot_ok —
    например, WebView2 упал) — перезагружаем страницу, а если не помогло —
    перезапускаем приложение (новый процесс, текущий выходит и освобождает мьютекс)."""
    try:
        time.sleep(12)
        if getattr(api, "_boot_ok", False):
            return
        _log("boot recovery: интерфейс не подтвердил загрузку за 12с — перезагружаю страницу")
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
            pass
    except Exception as e:  # noqa: BLE001
        _log(f"boot recovery error: {e}")


def _recenter_window() -> None:'''
if "_ensure_rtss_exclusion" not in t and ANCHOR in t:
    t = t.replace(ANCHOR, HELPERS, 1)
    changed.append("helpers: RTSS exclusion + boot recovery")

# ---------------------------------------------------------------- run(): вызовы
OLD = '''    _sanitize_lists()     # снять BOM со списков (иначе winws не грузит ipset)
'''
NEW = '''    _sanitize_lists()     # снять BOM со списков (иначе winws не грузит ipset)
    _ensure_rtss_exclusion()  # RTSS/Afterburner хукает WebView2 и роняет его — исключаем
'''
if OLD in t and "_ensure_rtss_exclusion()" not in t.split("def _ensure_rtss_exclusion")[0] + "":
    # аккуратно: заменяем только в run() (первое вхождение после def run)
    i = t.find("def run(")
    j = t.find(OLD, i)
    if j > 0:
        t = t[:j] + NEW + t[j + len(OLD):]
        changed.append("run: вызов _ensure_rtss_exclusion")

OLD2 = '''    threading.Thread(target=_show_signal_watcher, args=(api,), daemon=True,
                     name="show-signal").start()
'''
NEW2 = OLD2 + '''    threading.Thread(target=_boot_recovery_watchdog, args=(api,), daemon=True,
                     name="boot-recovery").start()
'''
if OLD2 in t and "boot-recovery" not in t:
    t = t.replace(OLD2, NEW2, 1)
    changed.append("run: сторож старта (boot-recovery)")

p.write_text(t, encoding="utf-8", newline="")
print("изменено:", changed or "ничего")
