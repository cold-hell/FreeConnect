"""
FreeConnect — графическое приложение (pywebview).

Связывает фронтенд ui/index.html с движком: включение/выключение обхода,
автоподбор стратегии с живым прогрессом, мониторинг голосового и авто-восстановление.
"""
from __future__ import annotations

import json
import os
import platform
import subprocess
import sys
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

try:
    import webview
except ImportError:   # pywebview нужен только в рантайме GUI (create_window/start);
    webview = None    # для юнит-тестов/CI без GUI-зависимости модуль импортируется и так

from . import __version__, config, paths, tester, tgproxy, vpn
from .autosearch import StrategyScore, search
from .engine import Engine, EngineError, is_admin
from .monitor import VoiceMonitor
from .watchdog import ServiceWatchdog
from .doh import DoHManager
from .singbox import SingBox, SingBoxError
from .tgproxy import TgProxy, TgProxyError
from .strategies import Strategy, load_strategies


def _bundle_base() -> Path:
    """Корень ресурсов: временная папка PyInstaller (_MEIPASS) или корень репо."""
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))


def _ui_dir() -> Path:
    """Папка с фронтендом (рядом с исходником или в бандле PyInstaller)."""
    return _bundle_base() / "ui"


def _provision_runtime() -> None:
    """Первый запуск: разворачивает встроенный рантайм (winws/WinDivert/lists/
    strategies.json) в ASCII-путь C:\\FreeConnect\\runtime, если его там ещё нет.

    Нужно для собранного .exe у друзей: у них нет заранее подготовленного рантайма,
    а держать его надо в пути без кириллицы (иначе winws/WinDivert ломаются).
    """
    src = _bundle_base() / "runtime"
    if paths.runtime_ready():
        # Рантайм уже развёрнут (обновление поверх): полное копирование пропускаем,
        # но ДОКИДЫВАЕМ новые файлы бандла (напр. sing-box.exe для VPN), иначе фича
        # не появится у тех, кто ставит апдейт поверх готового C:\FreeConnect\runtime.
        _provision_missing(src)
        # Апгрейд со старой версии (winws 1.x): strategies.json старого формата
        # остался бы, и winws2 печатал бы справку и выходил с кодом 1.
        _refresh_old_runtime(src)
        _ensure_strategy_blobs()
        return
    if not src.is_dir():
        _log(f"provision: встроенный рантайм не найден ({src})")
        return
    import shutil
    paths.ensure_dirs()
    paths.RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    for item in src.iterdir():
        dst = paths.RUNTIME_DIR / item.name
        try:
            if item.is_dir():
                shutil.copytree(item, dst, dirs_exist_ok=True)
            elif not dst.exists():
                shutil.copy2(item, dst)
        except Exception as e:  # noqa: BLE001
            _log(f"provision copy failed {item.name}: {e}")
    _log(f"runtime provisioned -> {paths.RUNTIME_DIR} (ready={paths.runtime_ready()})")
    _ensure_strategy_blobs()


def _ensure_strategy_blobs() -> None:
    """Гарантирует, что все .bin из strategies.json существуют (иначе winws падает и
    подбор бракует все стратегии). Апстрим ссылается на живые/чужие блобы — кладём им
    фолбэк. Best-effort, сбой не должен рушить старт."""
    try:
        from . import strategies
        n = strategies.ensure_referenced_blobs(_log)
        if n:
            _log(f"provision: докинуто фолбэк-блобов: {n}")
    except Exception as e:  # noqa: BLE001
        _log(f"provision blobs failed: {e}")


def _refresh_old_runtime(src: Path) -> None:
    """Обновление поверх старой версии (zapret 1.x / winws.exe → 2.0.0 / winws2).

    `_provision_missing` не перезаписывает существующие файлы, поэтому у тех, кто
    ставит 1.x поверх старой установки, остаются СТАРЫЕ strategies.json и lua —
    новый winws2 получает несовместимые аргументы, печатает справку и выходит
    с кодом 1 («winws завершился сразу (код 1) — --in-range=...»).

    Поэтому, если strategies.json не в формате zapret2, перезаписываем из бандла
    поставляемые файлы: strategies.json, lua/*, lists/*.txt (кроме *-user*).
    """
    try:
        from . import strategies as _st
        if _st.is_zapret2():
            return
    except Exception:  # noqa: BLE001
        return
    import shutil
    n = 0
    try:
        shutil.copy2(src / "strategies.json", paths.STRATEGIES_JSON)
        n += 1
    except Exception as e:  # noqa: BLE001
        _log(f"runtime refresh: strategies.json failed: {e}")
        return
    for sub in ("lua", "lists"):
        d = src / sub
        if not d.is_dir():
            continue
        for f in d.iterdir():
            if not f.is_file():
                continue
            if sub == "lists" and "-user" in f.name.lower():
                continue          # пользовательские списки — не трогаем
            try:
                dst = paths.RUNTIME_DIR / sub / f.name
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, dst)
                n += 1
            except Exception as e:  # noqa: BLE001
                _log(f"runtime refresh: {sub}/{f.name} failed: {e}")
    _log(f"runtime refresh: старый формат (winws1) → обновлено {n} файлов из бандла")


def _provision_missing(src: Path) -> None:
    """Докидывает в уже развёрнутый рантайм только ОТСУТСТВУЮЩИЕ файлы из бандла
    (напр. новый sing-box.exe при обновлении поверх). Существующие не трогаем —
    иначе затёрли бы санитайзенные от BOM списки и вернули бы старые бинарники."""
    if not src.is_dir():
        return
    import shutil
    for root, _dirs, files in os.walk(src):
        rel = Path(root).relative_to(src)
        dst_dir = paths.RUNTIME_DIR / rel
        for name in files:
            dst = dst_dir / name
            if dst.exists():
                continue
            try:
                dst_dir.mkdir(parents=True, exist_ok=True)
                shutil.copy2(Path(root) / name, dst)
                _log(f"provision: докинут {rel / name}")
            except Exception as e:  # noqa: BLE001
                _log(f"provision add failed {name}: {e}")


def _ensure_game() -> None:
    """Готовит игровой фильтр: STUN-пакет в ACTIVE_GAME_UDP.bin и непустой ipset.

    Без этого игровая секция стратегий либо не срабатывает (пустой ipset), либо
    не помогает (QUIC-фейк вместо STUN). Проверено на zapret: помогает именно STUN.
    """
    try:
        from . import game
        st = game.ensure_all(_bundle_base() / "data", _log)
        if st.get("ipset_ready"):
            _log(f"game filter готов: ipset {st.get('entries')} подсетей")
        import threading
        threading.Thread(target=lambda: game.update_ipset(log=_log), daemon=True).start()
    except Exception as e:  # noqa: BLE001
        _log(f"game filter setup failed: {e}")


def _sanitized_config(cfg: dict) -> str:
    """Копия конфига БЕЗ секретов — её кладём в архив логов для пересылки.

    В config.json лежат токен подписки, ключи серверов и секрет прокси Telegram.
    Человек отправляет архив «другу/разработчику», поэтому секреты вырезаем.
    """
    import json as _json
    secret_keys = ("vpn_config", "vpn_sub_url", "tg_secret", "vpn_hwid",
                   "vpn_panel_announce")
    out = dict(cfg)
    for key in secret_keys:
        if out.get(key):
            out[key] = "<скрыто>"
    return _json.dumps(out, ensure_ascii=False, indent=2)


def _secure_secret_files() -> None:
    r"""Закрывает config.json и custom_strategies.json от ДРУГИХ пользователей ПК.

    По умолчанию C:\FreeConnect наследует ACL корня диска: любой локальный
    пользователь может прочитать vpn_config (ключи серверов), vpn_sub_url (токен)
    и tg_secret. Оставляем доступ только Administrators, SYSTEM и текущему
    пользователю (чтобы приложение работало и без админа).
    """
    from .engine import CREATE_NO_WINDOW, is_admin
    if not is_admin():
        return
    targets = []
    try:
        targets.append(paths.CONFIG_PATH)
    except Exception:  # noqa: BLE001
        pass
    try:
        from .custom import CUSTOM_PATH
        targets.append(CUSTOM_PATH)
    except Exception:  # noqa: BLE001
        pass
    user = os.environ.get("USERNAME", "")
    for path in targets:
        try:
            if not Path(path).is_file():
                continue
        except Exception:  # noqa: BLE001
            continue
        args = ["icacls", str(path), "/inheritance:r",
                "/grant:r", "*S-1-5-32-544:F",   # BUILTIN\Administrators (SID, не зависит от языка)
                "*S-1-5-18:F"]                    # NT AUTHORITY\SYSTEM
        if user:
            args.append(f"{user}:F")
        try:
            subprocess.run(args, capture_output=True, timeout=15,
                           creationflags=CREATE_NO_WINDOW)
        except Exception as e:  # noqa: BLE001
            _log(f"acl: не удалось защитить {Path(path).name}: {e}")


def _recover_doh_dns() -> None:
    """Если прошлая сессия оставила DNS адаптера на 127.0.0.1 (DoH умер/убили),
    возвращаем прежние серверы. Иначе у человека «нет интернета» без объяснений."""
    try:
        from . import doh
        if doh.DoHManager(_log).recover_stale():
            _log("doh: DNS восстановлен после аварийного завершения")
    except Exception as e:  # noqa: BLE001
        _log(f"doh: восстановление DNS не удалось: {e}")


def _ensure_steam() -> None:
    """Приводит исключения Valve/Akamai в соответствие с настройкой."""
    try:
        from . import steam
        n = steam.ensure(log=_log)
        if n:
            _log(f"steam: режим «без обхода» применён ({n} диапазонов)")
    except Exception as e:  # noqa: BLE001
        _log(f"steam: не удалось применить исключения: {e}")


def _sanitize_lists() -> None:
    """Снимает UTF-8 BOM с файлов списков: winws читает BOM как битую первую
    строку («bad ip or subnet»), из-за чего, напр., ipset-all.txt грузится пустым."""
    try:
        lists_dir = paths.LISTS_DIR
        if not lists_dir.is_dir():
            return
        BOM = b"\xef\xbb\xbf"
        for f in lists_dir.glob("*.txt"):
            try:
                data = f.read_bytes()
                if data.startswith(BOM):
                    f.write_bytes(data[len(BOM):])
                    _log(f"BOM снят: {f.name}")
            except Exception:
                pass
    except Exception:
        pass


def _log(msg: str) -> None:
    """Живой лог этапов запуска — чтобы видеть, где зависло/упало."""
    try:
        paths.LOG_DIR.mkdir(parents=True, exist_ok=True)
        with open(paths.LOG_DIR / "debug.log", "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%H:%M:%S')} {msg}\n")
    except Exception:
        pass


def _is_offerable(item: dict) -> bool:
    """Показывать стратегию пользователю? Да, если она строго рабочая ИЛИ реально
    открывает Discord по сайтам. Второе — чтобы не прятать кандидата вроде ALT9
    только из-за отрицательного (косвенного) UDP-замера голоса."""
    return bool(item.get("working") or item.get("discord_sites_ok"))


def _extract_exe_from_zip(zip_bytes: bytes, exe_name: str, dest) -> None:
    """Достаёт установщик из codeload-архива зеркала (zip оборачивает файлы в подпапку)
    в dest. Ищет по имени файла (суффиксу). Используется, когда GitHub недоступен и
    обновление качается с SourceCraft (там анонимно доступны только codeload-архивы)."""
    import io
    import shutil as _sh
    import zipfile
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as z:
        member = next((m for m in z.namelist()
                       if m == exe_name or m.endswith("/" + exe_name)), None)
        if not member:
            raise RuntimeError(f"в архиве зеркала нет {exe_name}")
        with z.open(member) as src, open(dest, "wb") as out:
            _sh.copyfileobj(src, out)


def _sc_all_sites_ok(sc) -> bool:
    """Все целевые сервисы стратегии открыты хотя бы по сайтам (TCP/TLS)."""
    svcs = getattr(sc, "services", [])
    return bool(svcs) and all(s.sites_ok for s in svcs)


def _is_discord_capable(w: dict) -> bool:
    """Стратегия способна тянуть Discord-голос (для ручного переключения). Считаем
    способной, если голос подтверждён (discord_ok), ИЛИ Discord открыт по сайтам
    (discord_sites_ok — гайд-кандидаты), ИЛИ это встроенная стратегия с рабочим
    Discord (discord>=2 из автоподбора, напр. ALT9). Так у кнопки есть реальный
    выбор, а не только подтверждённая одна."""
    return bool(w.get("discord_ok") or w.get("discord_sites_ok")
                or (w.get("discord") or 0) >= 2)


def _pick_switch_candidate(working: list[dict], current: str | None) -> str | None:
    """Следующая Discord-способная стратегия ПОСЛЕ текущей (по кругу), кроме самой
    текущей — для ручной кнопки «Сменить стратегию». Циклический обход, чтобы повторные
    нажатия перебирали все варианты, а не возвращали один и тот же."""
    caps = [w.get("name") for w in working
            if w.get("name") and _is_discord_capable(w)]
    if not caps:
        return None
    if current in caps:
        i = caps.index(current)
        for j in range(1, len(caps) + 1):
            cand = caps[(i + j) % len(caps)]
            if cand != current:
                return cand
        return None
    return caps[0]


def _game_status() -> dict:
    """Состояние игрового фильтра для интерфейса."""
    try:
        from . import game
        return game.status()
    except Exception as e:  # noqa: BLE001
        return {"fake_stun": False, "entries": 0, "ipset_ready": False,
                "updated": "", "error": str(e)}


def _score_to_item(sc: StrategyScore) -> dict:
    """StrategyScore -> словарь для JS (name как идентификатор)."""
    def svc(name: str) -> int:
        for s in sc.services:
            if s.service == name:
                return sum(1 for x in s.sites if x.ok)
        return 0

    def _svc(name: str):
        for s in sc.services:
            if s.service == name:
                return s
        return None

    disc = _svc("discord")
    yt = _svc("youtube")
    lat = sc.avg_latency_ms
    is_custom = (str(sc.strategy.id).startswith("custom_")
                 or sc.strategy.name.startswith("FreeConnect"))
    return {
        "id": sc.strategy.name,
        "name": sc.strategy.name,
        "discord": svc("discord"),
        "youtube": svc("youtube"),
        # *_ok — сервис прошёл ПОЛНОСТЬЮ (для Discord — вместе с живым голосом/медиа).
        # discord_sites_ok — Discord открыт хотя бы по TCP/TLS (сайты), даже если наш
        # косвенный UDP-замер голоса дал минус. Нужно, чтобы recovery переключался
        # только на Discord-способную стратегию, а автоподбор не прятал такую как ALT9.
        "discord_ok": bool(disc.ok) if disc else False,
        "youtube_ok": bool(yt.ok) if yt else False,
        "discord_sites_ok": bool(disc.sites_ok) if disc else False,
        "latency": round(lat) if lat >= 0 else None,
        "working": sc.working,
        "custom": is_custom,
    }


class Api:
    """Методы, доступные из JS через window.pywebview.api.*"""

    def __init__(self) -> None:
        self.engine = Engine()
        self.cfg = config.load()
        self.enabled = False
        self._boot_ok = False    # JS подтвердил загрузку интерфейса
        self.strategy_name: str | None = self.cfg.get("strategy")
        self.working: list[dict] = self.cfg.get("working", [])
        self._cancel = threading.Event()
        # on_update намеренно None: не пушим пинг каждые 3с через evaluate_js
        # (UI и так опрашивает status()); это снижает нагрузку и риск подвисаний.
        self.monitor = VoiceMonitor(
            on_update=None, on_spike=self._on_voice_spike
        )
        # Watchdog доступности Discord/YouTube по TCP/TLS — дополняет голосовой монитор
        # (UDP). Деградация сервиса -> тот же авто-ремонт, что и всплеск голоса.
        self.watchdog = ServiceWatchdog(
            services_provider=lambda: ["discord", "youtube"],
            on_degraded=self._on_watchdog_degraded,
        )
        # DNS-over-HTTPS (опция, по умолчанию выкл): шифрует DNS, обходит DNS-подмену.
        self.doh = DoHManager(log=_log)
        # VPN-для-Discord: движок sing-box + разобранный список серверов из подписки.
        # Best-effort и полностью отдельно от winws (см. singbox.py). Серверы восстанавливаем
        # из кэша конфига при старте, чтобы список был доступен без повторного импорта.
        self.singbox = SingBox(log=_log)
        # Лёгкий пробник серверов: свой конфиг/лог, БЕЗ TUN и без прав админа,
        # чужие sing-box не глушит. Им перебираем кандидатов, не трогая системную сеть.
        self._vpn_probe = SingBox(log=_log, name="singbox-probe", kill_others=False)
        self._vpn_cancel = threading.Event()   # «выключили, пока шло подключение»
        self._vpn_connecting = False
        self._vpn_winner = None                # сервер, на котором реально стоит туннель
        self._vpn_servers: list = []
        try:
            cached = self.cfg.get("vpn_config", "")
            if cached:
                self._vpn_servers = vpn.parse_servers(cached)
        except Exception as e:  # noqa: BLE001
            _log(f"vpn: не разобрал кэш подписки: {e}")
        # Свои сайты: при первом запуске (и при повышении SEED_VERSION) домешиваем
        # популярные домены в пользовательский hostlist — чтобы порнхаб/трекеры и пр.
        # работали из коробки, а не заводились по одному домену вручную.
        self._seed_default_sites()
        # Соединение Telegram: локальный MTProto-прокси (ядро Flowseal/tg-ws-proxy,
        # вендорено в freeconnect/tgws — см. tgproxy.py). Полностью отдельно от
        # winws/sing-box, прав администратора не требует. Best-effort.
        self.tgproxy = TgProxy(log=_log)
        # Пассивный детектор голоса (эксперим., по умолчанию выкл): наблюдает реальный
        # медиапоток Discord через WinDivert SNIFF и ловит односторонний/мёртвый голос,
        # который STUN-монитор и watchdog не видят. Best-effort: сбой не рушит обход.
        self._voicewatch = None
        self._searching = False
        self._recovering = False
        # Гайд-подтверждение голоса (ground truth от живого Discord): бэкенд включает
        # кандидата и ждёт вердикт человека («Голос подключился!» / «Дальше»).
        self._vc_event = threading.Event()
        self._vc_verdict: bool | None = None
        self._last_recovery = 0.0
        self.recovery_cooldown = 30.0  # сек между авто-восстановлениями
        self._recover_count = 0        # сколько попыток восстановления подряд
        self.restart_before_switch = 2 # столько раз перезапускаем текущую, потом переключаемся
        self.recover_reset_after = 180.0  # если N сек всё ок — сбросить счётчик попыток
        self._recover_tried: set[str] = set()  # опробованные в текущей серии (не биться меж двух)
        self._recovery_paused_until = 0.0      # пауза после «перепробовал все» (антидребезг)
        self.recovery_exhaust_pause = 120.0    # сколько молчать, перебрав весь пул
        # окно / трей / фон
        self._win = None
        self.tray = None
        self._really_quit = False
        self.autostart_mode = False
        self.tray_enabled = True
        self.frameless = False
        self._diag_progress = None
        self._diag_thread = None
        # состояние проверки обновлений приложения (заполняет фоновый поток)
        self._update_info: dict = {"available": False, "version": "", "url": "", "notes": "",
                                   "source": "", "exe": ""}
        # Очередь событий бэкенд->UI. КРИТИЧНО: evaluate_js нельзя звать из фоновых
        # потоков (WebView2: "can only be accessed from the UI thread" → флуд COM-
        # исключений и зависание окна). Поэтому фон только КЛАДЁТ событие в очередь,
        # а JS сам её опрашивает (poll_events) в UI-потоке и вызывает window.onX.
        self._events: list[dict] = []
        self._events_lock = threading.Lock()

    # ---- вспомогательное ----
    def _window(self):
        return webview.windows[0] if webview.windows else None

    def _push(self, func: str, *args) -> None:
        """Положить событие для UI в очередь (JS заберёт через poll_events)."""
        with self._events_lock:
            self._events.append({"fn": func, "args": list(args)})
            # Защита от неограниченного роста, если UI долго не опрашивает.
            if len(self._events) > 300:
                self._events = self._events[-300:]

    def poll_events(self) -> list:
        """UI забирает накопленные события (вызывается из JS в UI-потоке)."""
        with self._events_lock:
            ev = self._events
            self._events = []
        return ev

    def dbg_dump(self, text: str) -> None:
        """Слить JS-таймлайн (метки этапов + разрывы кадров) в debug.log."""
        try:
            _log("---- JS TIMELINE ----")
            for line in str(text).splitlines():
                _log("  " + line)
            _log("---- END JS TIMELINE ----")
        except Exception:
            pass

    def js_log(self, msg: str) -> None:
        """Живая метка со стороны JS — сразу пишем в debug.log (не ждём конца)."""
        _log("JS: " + str(msg))

    def _migrate_zapret2(self) -> None:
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

    def _find_strategy(self, name: str) -> Strategy | None:
        for s in load_strategies():
            if s.name == name:
                return s
        return None

    @staticmethod
    def _strategy_rank(w: dict) -> int:
        """Ранг стратегии для авто-выбора: оба сервиса=3 > только Discord=2 >
        только YouTube=1 > прочее=0. Для своих стратегий Discord-«живость» берём
        из голос-валидированной метки в имени (All/Discord) + защита от битых
        данных (сайты>0); для встроенных — по числу открытых сайтов."""
        name = w.get("name", "") or ""
        d = w.get("discord", 0) or 0
        y = w.get("youtube", 0) or 0
        custom = w.get("custom", False)
        if custom:
            disc = (name.endswith(" All") or name.endswith(" Discord")) and d >= 1
            yt = name.endswith(" All") or name.endswith(" YouTube") or y >= 2
        else:
            disc = d >= 3
            yt = y >= 3
        return (2 if disc else 0) + (1 if yt else 0)

    def _best_strategy_name(self) -> str | None:
        """Лучшая стратегия для авто-подключения — работает и для Discord, и для
        YouTube. Если текущая сохранённая уже в топе — не трогаем её."""
        cands = [w for w in self.working if w.get("name")]
        if not cands:
            return self.strategy_name
        best_rank = max(self._strategy_rank(w) for w in cands)
        top = [w["name"] for w in cands if self._strategy_rank(w) == best_rank]
        if self.strategy_name in top:
            return self.strategy_name
        return top[0]

    def _state(self) -> dict:
        # В список подмешиваем свои стратегии (FreeConnect #N) — они всегда доступны.
        working = list(self.working)
        try:
            from .custom import load_custom
            names = {w["name"] for w in working}
            for s in load_custom():
                if any(a.startswith("--dpi-desync=") for a in s.args):
                    continue        # стратегия старого формата (winws 1.x) — несовместима
                if s.name not in names:
                    working.append({"id": s.name, "name": s.name, "discord": 3,
                                    "youtube": 3, "latency": None, "working": True, "custom": True})
        except Exception:
            pass
        return {
            "enabled": self.enabled,
            "strategy": self.strategy_name,
            "working": working,
            "admin": is_admin(),
            "onboarded": bool(self.cfg.get("onboarded", False)),
            "update": dict(self._update_info),
            "version": __version__,
            "vpn_on": self.singbox.is_running(),  # для бейджа «Discord через VPN» на главном
            "tg_on": self.tgproxy.is_running(),   # для бейджа «Telegram» на главном
            "warp_on": self._warp_on(),   # бейдж «WARP» на главной
        }

    def _save(self) -> None:
        self.cfg["strategy"] = self.strategy_name
        self.cfg["working"] = self.working
        config.save(self.cfg)

    # ---- API для JS ----
    def get_state(self) -> dict:
        return self._state()

    def set_onboarded(self, val: bool = True) -> None:
        """Запоминаем, что обучение пройдено (в config.json — переживает перезапуск)."""
        self.cfg["onboarded"] = bool(val)
        config.save(self.cfg)

    def collect_logs(self) -> dict:
        """Собирает логи+конфиг в один zip на рабочем столе и открывает проводник.
        Друг просто пересылает этот файл разработчику — сервер не нужен."""
        import zipfile
        import platform
        import datetime
        try:
            profile = os.environ.get("USERPROFILE", str(paths.APP_HOME))
            desktop = Path(profile) / "Desktop"
            out_dir = desktop if desktop.is_dir() else Path(profile)
            ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
            zip_path = out_dir / f"FreeConnect-логи-{ts}.zip"

            try:
                from . import webview2, strategy_update
                wv2 = webview2.is_installed()
            except Exception:
                wv2 = "?"
            try:
                from .custom import load_custom
                n_custom = len(load_custom())
            except Exception:
                n_custom = "?"
            info = [
                f"FreeConnect diagnostics {ts}",
                f"OS: {platform.platform()}",
                f"admin: {is_admin()}   frozen(exe): {getattr(sys, 'frozen', False)}",
                f"WebView2 installed: {wv2}",
                f"strategy: {self.strategy_name}   enabled: {self.enabled}",
                f"settings: {self.get_settings()}",
                f"custom strategies: {n_custom}",
                f"strategies_updated_at: {self.cfg.get('strategies_updated_at')}",
            ]
            files = [
                paths.LOG_DIR / "debug.log",
                paths.LOG_DIR / "debug.prev.log",  # прошлая сессия (до перезапуска/апдейта)
                paths.LOG_DIR / "winws.log",
                paths.LOG_DIR / "singbox.log",     # ошибки туннеля VPN (без них VPN не разобрать)
                paths.RUNTIME_DIR / "singbox.json",  # какой именно конфиг подняли
            ]
            try:
                from .custom import CUSTOM_PATH
                files.append(CUSTOM_PATH)
            except Exception:
                pass
            with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr("info.txt", "\n".join(info))
                # конфиг — БЕЗ секретов (токен подписки, ключи серверов, tg_secret)
                z.writestr("config.json", _sanitized_config(self.cfg))
                for f in files:
                    try:
                        if f.is_file():
                            z.write(f, f.name)
                    except Exception:
                        pass
            _log(f"collect_logs -> {zip_path}")
            try:
                subprocess.Popen(["explorer", "/select,", str(zip_path)])
            except Exception:
                pass
            return {"ok": True, "path": str(zip_path)}
        except Exception as e:  # noqa: BLE001
            _log(f"collect_logs failed: {e}")
            return {"ok": False, "error": str(e)}

    def is_frameless(self) -> bool:
        return self.frameless

    # ---- стартовая автоматизация (сплэш) ----
    # Диагностика идёт в ФОНОВОМ потоке (сеть не блокирует UI), а JS быстро
    # ОПРАШИВАЕТ прогресс. Ни evaluate_js, ни сети в UI-потоке — окно не замирает.
    def start_diagnostics(self) -> None:
        if self._diag_thread is not None and self._diag_thread.is_alive():
            return
        from . import diagnostics
        self._diag_progress = {"i": 0, "total": len(diagnostics.STEPS), "pct": 0,
                               "label": "", "status": None, "detail": "", "done": False}
        self._diag_thread = threading.Thread(target=self._run_diagnostics, daemon=True)
        self._diag_thread.start()

    def _run_diagnostics(self) -> None:
        from . import diagnostics
        from .diagnostics import Check
        _log("diagnostics begin")
        steps = diagnostics.STEPS
        total = len(steps)
        for i, (label, fn) in enumerate(steps):
            self._diag_progress = {"i": i, "total": total, "pct": round(i / total * 100),
                                   "label": label, "status": None, "detail": "", "done": False}
            _log(f"diag step {i}: {label}")
            try:
                c = fn()
            except Exception as e:  # noqa: BLE001
                c = Check(label, "warn", str(e)[:120])
            self._diag_progress = {"i": i, "total": total, "pct": round((i + 1) / total * 100),
                                   "label": c.name, "status": c.status, "detail": c.detail,
                                   "done": False}
        try:
            self.cfg = config.load()
            auto = self.cfg.get("auto_enable", True)
            # По умолчанию поднимаем ЛУЧШУЮ стратегию (работает и для Discord, и
            # для YouTube), а не последнюю сохранённую — иначе автозапуск мог
            # поднять ютуб-онли (как ловил юзер).
            best = self._best_strategy_name()
            if best and best != self.strategy_name:
                _log(f"autoconnect: выбрана лучшая стратегия {best} (была {self.strategy_name})")
                self.strategy_name = best
                self._save()
            _log(f"autoconnect check: autostart_mode={self.autostart_mode} "
                 f"auto_enable={auto} strategy={self.strategy_name}")
            # Автовключение — при ЛЮБОМ запуске (ярлык/панель задач/задача/установщик),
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
                                     name="autoconnect-retry").start()
            # VPN-для-Discord: если пользователь оставил туннель включённым (A1 —
            # держим, пока сам не выключит), поднимаем его при старте. Best-effort:
            # нет бинарника/серверов/прав — просто пропускаем, обход winws не страдает.
            if self.cfg.get("vpn_enabled") and self.singbox.available() and self._vpn_servers:
                _log("autoconnect: восстанавливаю VPN-туннель для Discord")
                res = self.vpn_set_enabled(True)
                if not res.get("ok"):
                    _log(f"autoconnect vpn: {res.get('error', 'не поднялся')}")
            # Обход Telegram: сначала обновляем ЯДРО (при запуске, а не в фоне посреди
            # работы), затем поднимаем прокси — чтобы стартовало уже свежее ядро.
            if self.cfg.get("tg_enabled"):
                try:
                    from . import tgws_update
                    up = tgws_update.auto_update(log=_log)
                    if up.get("updated"):
                        _log(f"autoconnect tg: ядро обновлено до {up.get('local')}")
                    elif up.get("error"):
                        _log(f"autoconnect tg: ядро не обновлено — {up.get('error')}")
                except Exception as e:  # noqa: BLE001
                    _log(f"autoconnect tg: авто-обновление ядра сорвалось: {e}")
            # Обход Telegram: поднимаем прокси при старте, если пользователь его не выключал.
            if self.cfg.get("tg_enabled") and self.tgproxy.available():
                _log("autoconnect: восстанавливаю прокси Telegram")
                res = self.tg_set_enabled(True)
                if not res.get("ok"):
                    _log(f"autoconnect tg: {res.get('error', 'не поднялся')}")
            if self.cfg.get("warp_enabled"):
                _log("autoconnect: поднимаю WARP")
                wr = self.warp_set_enabled(True)
                _log(f"autoconnect warp: ok={wr.get('ok')} err={wr.get('error', '')}")
                if wr.get("ok"):
                    self._push("onExternalState", self._state())
        except Exception as e:  # noqa: BLE001
            _log(f"diag finish err: {e}")
        p = dict(self._diag_progress)
        p["pct"], p["done"] = 100, True
        self._diag_progress = p
        _log(f"diagnostics done (+{time.time() - _RUN_T0:.1f}s)")
        # Обновление стратегий из upstream — в ФОНЕ (20 сетевых запросов не должны
        # задерживать автоподключение). Свежий набор применится со следующего старта.
        threading.Thread(target=self._bg_update_strategies, daemon=True).start()
        # Проверка новой версии самого приложения (GitHub Releases) — тоже в фоне.
        threading.Thread(target=self._bg_check_update, daemon=True).start()
        # Свежесть ядра обхода Telegram (Flowseal/tg-ws-proxy): один быстрый запрос
        # к GitHub Releases. Само ядро меняется только вместе с релизом FreeConnect.
        threading.Thread(target=self._bg_check_tg_core, daemon=True).start()

    def _bg_check_tg_core(self) -> None:
        """Фоновая проверка, нет ли у ядра Telegram более новой версии."""
        try:
            from . import tgws_update
            info = tgws_update.maybe_check(self.cfg)
            if info.get("checked"):
                config.save(self.cfg)
            if info.get("available"):
                _log(f"tgws: доступно обновление ядра {info.get('latest')} "
                     f"(у нас {info.get('local')})")
            elif info.get("error"):
                _log(f"tgws update check: {info['error']}")
        except Exception as e:  # noqa: BLE001
            _log(f"tgws update check failed: {e}")

    def _bg_update_strategies(self) -> None:
        try:
            from . import strategy_update
            n, err = strategy_update.maybe_update()
            _log(f"strategy update (bg): обновлено={n} err={err!r}")
        except Exception as e:  # noqa: BLE001
            _log(f"strategy update (bg) failed: {e}")

    def _bg_check_update(self) -> None:
        try:
            from . import app_update
            info = app_update.check()
            if info.get("error"):
                _log(f"app update check [{info.get('source', '?')}]: {info['error']}")
            else:
                self._update_info = {k: info.get(k, "")
                                     for k in ("available", "version", "url", "notes", "source", "exe")}
                _log(f"app update [{info.get('source', '?')}]: "
                     f"available={info['available']} version={info['version']!r}")
        except Exception as e:  # noqa: BLE001
            _log(f"app update check failed: {e}")

    def check_app_update(self) -> dict:
        """Ручная проверка обновления (кнопка в настройках). Возвращает состояние."""
        self._bg_check_update()
        return dict(self._update_info)

    def open_url(self, url: str) -> None:
        """Открывает ссылку в браузере по умолчанию (страница/установщик релиза)."""
        try:
            if url and url.startswith(("http://", "https://")):
                import webbrowser
                webbrowser.open(url)
        except Exception as e:  # noqa: BLE001
            _log(f"open_url failed: {e}")

    def install_update(self) -> dict:
        """Тихое автообновление: качает установщик и ставит поверх БЕЗ запроса UAC
        (мы уже под админом) и БЕЗ диалогов. Приложение само закроется, освободив
        файлы, а установщик после установки перезапустит его ([Run] без skipifsilent).
        Возвращает {ok} сразу; работа идёт в фоне, статус — через события."""
        info = self._update_info or {}
        url = info.get("url", "")
        source = info.get("source", "github")
        exe_name = info.get("exe", "")
        if source == "mirror":
            # с зеркала (SourceCraft) установщик приходит в codeload-архиве (.zip)
            if not (url.startswith(("http://", "https://")) and "/zipball/" in url):
                return {"ok": False, "error": "нет ссылки на архив зеркала"}
        elif not (url.startswith(("http://", "https://")) and url.lower().endswith(".exe")):
            return {"ok": False, "error": "нет прямой ссылки на установщик"}
        threading.Thread(target=self._do_install_update, args=(url, source, exe_name),
                         daemon=True).start()
        return {"ok": True}

    def _do_install_update(self, url: str, source: str = "github", exe_name: str = "") -> None:
        import shutil as _sh
        import urllib.request
        try:
            if not getattr(sys, "frozen", False):
                raise RuntimeError("автообновление только в собранном приложении")
            exe = sys.executable  # путь установленного FreeConnect.exe (после установки — новый)
            # Файлы кладём в ASCII-путь C:\FreeConnect (не в %TEMP% с кириллицей —
            # cmd/пути с кириллицей ненадёжны).
            paths.ensure_dirs()
            base = paths.APP_HOME
            setup = base / "FreeConnect-Setup-update.exe"
            bat = base / "FreeConnect-update.bat"

            req = urllib.request.Request(url, headers={"User-Agent": "FreeConnect"})
            if source == "mirror":
                # codeload-архив с установщиком внутри — качаем и распаковываем в setup.
                with urllib.request.urlopen(req, timeout=120) as r:
                    data = r.read()
                _extract_exe_from_zip(data, exe_name or "FreeConnect-Setup.exe", setup)
                _log(f"update (mirror) extracted -> {setup} ({setup.stat().st_size} b)")
            else:
                with urllib.request.urlopen(req, timeout=60) as r, open(setup, "wb") as f:
                    _sh.copyfileobj(r, f)
                _log(f"update downloaded -> {setup} ({setup.stat().st_size} b)")

            # Трамплин: ждёт завершения тихого установщика, затем стартует приложение
            # как ОБЫЧНЫЙ запуск (start = ShellExecute) — чистое окружение, onefile
            # распаковывается корректно. Раньше перезапуск делал сам установщик через
            # [Run] runascurrentuser и onefile падал «python3xx.dll не найден».
            bat.write_text(
                "@echo off\r\n"
                ":wait\r\n"
                'tasklist /fi "imagename eq FreeConnect-Setup-update.exe" 2>nul | '
                'find /i "FreeConnect-Setup-update.exe" >nul\r\n'
                "if not errorlevel 1 (\r\n"
                "  ping -n 2 127.0.0.1 >nul\r\n"
                "  goto wait\r\n"
                ")\r\n"
                "ping -n 3 127.0.0.1 >nul\r\n"
                f'start "" "{exe}"\r\n'
                'del "%~f0"\r\n',
                encoding="ascii")

            DETACHED = 0x00000008 | 0x00000200   # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
            subprocess.Popen(
                [str(setup), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NOCANCEL", "/NORESTART"],
                creationflags=DETACHED, close_fds=True)
            subprocess.Popen(
                ["cmd", "/c", str(bat)],
                creationflags=DETACHED | 0x08000000,  # + CREATE_NO_WINDOW
                close_fds=True)
            _log("update: установщик+трамплин запущены -> закрываюсь для замены файлов")
            time.sleep(0.8)
            self._tray_quit()   # освобождаем FreeConnect.exe; трамплин перезапустит после установки
        except Exception as e:  # noqa: BLE001
            _log(f"install_update failed: {e}")
            self._push("onUpdateError", str(e))

    def get_startup_progress(self) -> dict:
        return self._diag_progress or {"i": 0, "total": 6, "pct": 0,
                                       "label": "", "status": None, "detail": "", "done": False}

    # ---- управление окном (кастомный заголовок) + трей ----
    def minimize_window(self) -> None:
        try:
            (self._win or self._window()).minimize()
        except Exception:
            pass

    def close_window(self) -> None:
        # Крестик прячет в трей; если трея нет — обычное закрытие.
        if self.tray:
            self.hide_to_tray()
        else:
            self._tray_quit()

    def on_gui_ready(self) -> None:
        """Вызывается pywebview В ОТДЕЛЬНОМ ПОТОКЕ уже после старта GUI-цикла."""
        _log(f"GUI READY (webview loaded, gui-loop started, +{time.time() - _RUN_T0:.1f}s)")
        if not self.tray_enabled:
            return
        _recenter_window()          # pywebview-окно меньше запрошенного — центрируем по факту
        _log("gui ready -> start_tray")
        self.start_tray()
        _log("tray started")

    def hide_to_tray(self) -> None:
        try:
            (self._win or self._window()).hide()
        except Exception:
            pass

    def start_tray(self) -> None:
        try:
            from .tray import Tray
            self.tray = Tray(on_show=self._tray_show, on_toggle=self._tray_toggle,
                             on_quit=self._tray_quit)
            self.tray.start()
        except Exception as e:  # noqa: BLE001
            _log(f"tray failed: {e}")
            self.tray = None

    def _autoconnect_retry(self) -> None:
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

    def _tray_show(self) -> None:
        try:
            w = self._win or self._window()
            w.show()
            w.restore()
        except Exception:
            pass

    def _tray_toggle(self) -> None:
        if self.enabled:
            self.disable()
        else:
            self.enable()
        self._push("onExternalState", self._state())

    def _tray_quit(self) -> None:
        """Выход из трея: сначала быстро гасим обход, остальное — с лимитом времени.

        Раньше здесь последовательно шли остановка мониторов, возврат DNS (DoH),
        sing-box и Telegram-прокси — в сумме это давало 15-20 секунд «зависания».
        Теперь winws убивается сразу (обход не остаётся сиротой), а остальное
        выполняется с общим лимитом, чтобы выход был мгновенным.
        """
        self._really_quit = True
        self._stop_engine_watch()
        try:
            self.hide_to_tray()
        except Exception:  # noqa: BLE001
            pass
        if self.tray:
            try:
                self.tray.stop()
            except Exception:  # noqa: BLE001
                pass
        # 1) самое важное и быстрое — снять обход
        try:
            self.engine.stop()
        except Exception as e:  # noqa: BLE001
            _log(f"quit: engine.stop error: {e}")

        # 2) остальное — в фоне, с дедлайном
        def _cleanup() -> None:
            deadline = time.time() + 6.0
            steps = (("monitors", self._stop_monitors),
                     ("doh", self._stop_doh),
                     ("warp", self._stop_warp),
                     ("singbox", self.singbox.stop),
                     ("tgproxy", self.tgproxy.stop))
            for name, fn in steps:
                if time.time() > deadline:
                    _log(f"quit: таймаут, пропускаю {name}")
                    break
                try:
                    fn()
                except Exception as e:  # noqa: BLE001
                    _log(f"quit: {name} error: {e}")

        th = threading.Thread(target=_cleanup, daemon=True)
        th.start()
        th.join(timeout=6.0)
        try:
            (self._win or self._window()).destroy()
        except Exception:  # noqa: BLE001
            pass

    def on_closing(self):
        """Обработчик закрытия окна: прячем в трей вместо выхода."""
        try:
            if self._really_quit or not self.tray:
                return True   # без трея — обычное закрытие
            self.hide_to_tray()
            return False
        except Exception as e:  # noqa: BLE001
            _log(f"on_closing error: {e}")
            return True

    def get_settings(self) -> dict:
        # autostart читаем из РЕАЛЬНОГО состояния задачи Планировщика, а не из cfg —
        # чтобы галка не врала (в dev-режиме без .exe задача не создаётся вовсе).
        try:
            from . import autostart
            autostart_on = autostart.is_enabled()
        except Exception:
            autostart_on = self.cfg.get("autostart", False)
        return {
            "autostart": autostart_on,
            "autostart_available": bool(getattr(sys, "frozen", False)),
            "monitor": self.cfg.get("monitor", True),
            "auto_enable": self.cfg.get("auto_enable", True),
            "game_filter": self.cfg.get("game_filter", False),
            "game_filter_mode": self.cfg.get("game_filter_mode", "all"),
            "game_filter_tcp_range": self.cfg.get("game_filter_tcp_range", "1024-65535"),
            "game_filter_udp_range": self.cfg.get("game_filter_udp_range", "1024-65535"),
            "ipset_mode": self.cfg.get("ipset_mode", "loaded"),
            "game_status": _game_status(),
            "doh": self.cfg.get("doh", False),
            "voice_confirm": self.cfg.get("voice_confirm", False),
            "voice_watch": self.cfg.get("voice_watch", False),
            "steam_passthrough": self.cfg.get("steam_passthrough", True),
            "youtube_ws": self.cfg.get("youtube_ws", "ws-disorder"),
            "warp_enabled": bool(self.cfg.get("warp_enabled", False)),
        }

    # ---- Cloudflare WARP (бесплатный туннель) ----
    def warp_get_state(self) -> dict:
        try:
            from . import warp
            w = self.cfg.get("warp") or {}
            return {"enabled": bool(self.cfg.get("warp_enabled", False)),
                    "running": warp.is_running(),
                    "progress": warp.progress(),
                    "registered": bool(w.get("private_key"))}
        except Exception as e:  # noqa: BLE001
            return {"enabled": False, "running": False, "error": str(e)}

    def warp_set_enabled(self, on: bool = False) -> dict:
        """Тумблер WARP в настройках: сам регистрируется в Cloudflare и поднимает sing-box."""
        try:
            from . import warp, config as _config
            if on:
                w = warp.ensure_config(self.cfg, _log)
                self.cfg["warp"] = w
                _config.save(self.cfg)
                # Обход (winws) нужен для прохождения AmneziaWG-хендшейка WARP.
                if not self.enabled or not self.engine.is_running():
                    _log("warp: обход выключен — включаю его перед WARP")
                    self.enable()
                ok, err = warp.start(w, _log)
                if not ok:
                    # Автообновление: свежий конфиг из API генератора WARP (как на сайте)
                    _log("warp: свой конфиг не сработал — беру свежий из API генератора")
                    fw = warp.fetch_fresh_config(_log)
                    if fw:
                        ok, err = warp.start(fw, _log)
                        if ok:
                            self.cfg["warp"] = fw
                            _log("warp: переключился на свежий конфиг")
                if not ok:
                    _log(f"warp: {err}")
                    return {"ok": False, "error": err, "enabled": False,
                            "running": warp.is_running()}
                if not warp.probe(8.0):
                    _log("warp: туннель поднялся, но трафик через WARP не идёт (handshake/UDP режется) — выключаю")
                    warp.stop()
                    return {"ok": False, "enabled": False, "running": False,
                            "error": "WARP не подключился: похоже, провайдер режет WARP (UDP). Обход оставлен как был."}
                self.cfg["warp_enabled"] = True
                _log("warp: ВКЛЮЧЁН (весь трафик через Cloudflare WARP)")
            else:
                warp.stop()
                self.cfg["warp_enabled"] = False
                _log("warp: выключен")
            _config.save(self.cfg)
            return {"ok": True, "enabled": bool(self.cfg.get("warp_enabled")),
                    "running": warp.is_running()}
        except Exception as e:  # noqa: BLE001
            _log(f"warp_set_enabled error: {e}")
            return {"ok": False, "error": str(e)}

    def _warp_on(self) -> bool:
        try:
            from . import warp
            return bool(self.cfg.get("warp_enabled")) and warp.is_running()
        except Exception:  # noqa: BLE001
            return False

    def _stop_warp(self) -> None:
        from . import warp
        warp.stop()

    def run_diagnostics_now(self) -> dict:
        """Кнопка «Запустить диагностику» в настройках: полный отчёт по окружению."""
        try:
            from . import diagnostics
            res = diagnostics.run_full(engine_running=self.engine.is_running())
            for c in res:
                _log(f"diag: {c.status:5s} {c.name} — {c.detail}")
            return {"ok": True, "checks": [{"name": c.name, "status": c.status,
                                             "detail": c.detail} for c in res]}
        except Exception as e:  # noqa: BLE001
            _log(f"run_diagnostics_now error: {e}")
            return {"ok": False, "error": str(e), "checks": []}

    def fakes_get(self) -> dict:
        """Список доступных пакетов-обманок и текущий выбор (для настроек)."""
        try:
            from . import fakes
            return fakes.state()
        except Exception as e:  # noqa: BLE001
            _log(f"fakes_get error: {e}")
            return {"discord": "", "game": "", "items": []}

    def fakes_set(self, discord: str = "", game: str = "") -> dict:
        """Меняет активные фейки. Если обход включён — перезапускает winws, чтобы
        новый пакет-обманка применился сразу (как «Replace active fakes» в zapret)."""
        try:
            from . import fakes
            state = fakes.save(discord, game)
        except Exception as e:  # noqa: BLE001
            _log(f"fakes_set error: {e}")
            return {"discord": "", "game": "", "items": [], "error": str(e)}
        restarted = False
        if self.enabled:
            restarted = self.enable().get("enabled", False)
        _log(f"fakes: discord={state.get('discord') or 'как в стратегии'} "
             f"game={state.get('game') or 'как в стратегии'} restarted={restarted}")
        return {**state, "restarted": restarted}

    def update_ipset(self) -> dict:
        """Кнопка «Обновить списки»: тянет свежий ipset из репозитория zapret."""
        try:
            from . import game
            res = game.update_ipset(log=_log, force=True)
        except Exception as e:  # noqa: BLE001
            res = {"changed": False, "entries": 0, "error": str(e), "skipped": False}
        return {"result": res, "settings": self.get_settings()}

    def steam_set_enabled(self, enabled: bool = True) -> dict:
        """Включает/выключает режим «Steam/Dota без обхода» и перезапускает winws."""
        try:
            from . import steam
            steam.apply(bool(enabled), log=_log)
            self.cfg[steam.SETTING] = bool(enabled)
            config.save(self.cfg)
        except Exception as e:  # noqa: BLE001
            _log(f"steam: переключение не удалось: {e}")
            return {**self.get_settings(), "ok": False, "error": str(e)}
        if self.enabled:
            self.enable()   # перечитать ipset-exclude
        _log(f"steam: режим «без обхода» = {bool(enabled)}")
        return {**self.get_settings(), "ok": True}

    def apply_hosts(self) -> dict:
        """Обновляет hosts (как service.bat → Update Hosts File): веб-Телеграм + голос Discord.

        Сначала свежий список из репозитория zapret (.service/hosts), при неудаче —
        встроенный из data/hosts-zapret.txt. Свои записи не трогаем, добавляем блок
        между маркерами; перед первой правкой — бэкап hosts.fc-backup.
        """
        try:
            from . import hosts
            entries: list[str] = []
            src = ""
            try:
                entries = hosts.fetch()
                src = "github"
            except Exception as e:  # noqa: BLE001
                _log(f"hosts: не скачался свежий список ({type(e).__name__}) — беру встроенный")
            if not entries:
                entries = hosts.bundled(_bundle_base() / "data")
                src = "bundle"
            if not entries:
                return {"ok": False, "error": "не удалось получить список hosts"}
            res = hosts.apply(entries, log=_log)
            res["source"] = src
            if res.get("ok"):
                _log(f"hosts: применено {res['entries']} записей (источник: {src})")
            return res
        except Exception as e:  # noqa: BLE001
            _log(f"hosts apply error: {e}")
            return {"ok": False, "error": str(e)}

    def hosts_status(self) -> dict:
        try:
            from . import hosts
            return hosts.state()
        except Exception as e:  # noqa: BLE001
            return {"applied": False, "entries": 0, "error": str(e)}

    def remove_hosts(self) -> dict:
        try:
            from . import hosts
            return hosts.remove(log=_log)
        except Exception as e:  # noqa: BLE001
            _log(f"hosts remove error: {e}")
            return {"ok": False, "error": str(e)}

    def set_game_filter_mode(self, mode: str = "all") -> dict:
        """Режим Game Filter: all (TCP+UDP) / tcp / udp — как service.bat → Game Filter."""
        try:
            from .strategies import GAME_FILTER_MODES
            mode = str(mode or "all")
            if mode not in GAME_FILTER_MODES:
                return {"ok": False, "error": f"неизвестный режим: {mode}"}
            self.cfg["game_filter_mode"] = mode
            config.save(self.cfg)
            if self.enabled:
                self.enable()
            _log(f"game_filter_mode -> {mode}")
            return {**self.get_settings(), "ok": True, "message": f"Game Filter: {mode}"}
        except Exception as e:  # noqa: BLE001
            _log(f"game_filter_mode error: {e}")
            return {"ok": False, "error": str(e)}

    def set_game_filter_range(self, proto: str = "tcp", value: str = "") -> dict:
        """Диапазон портов Game Filter (tcp/udp): '1024-65535' или '1024-1934,1936-65535'."""
        try:
            from .strategies import valid_port_range, DEFAULT_GAME_RANGE
            proto = str(proto or "").lower()
            if proto not in ("tcp", "udp"):
                return {"ok": False, "error": f"неизвестный протокол: {proto}"}
            norm = valid_port_range(str(value or ""))
            if not norm:
                return {"ok": False, "error": "неверный диапазон: пример 1024-65535"}
            self.cfg[f"game_filter_{proto}_range"] = norm
            config.save(self.cfg)
            if self.enabled:
                self.enable()
            _log(f"game_filter_{proto}_range -> {norm}")
            return {**self.get_settings(), "ok": True, "message": f"{proto.upper()}: {norm}"}
        except Exception as e:  # noqa: BLE001
            _log(f"game_filter_range error: {e}")
            return {"ok": False, "error": str(e)}

    def set_game_filter_ranges(self, tcp: str = "", udp: str = "") -> dict:
        """Задать оба диапазона Game Filter разом (одна перезагрузка winws2).

        Используется кнопками-пресетами в настройках («Порты игр» / «Все порты»).
        """
        try:
            from .strategies import valid_port_range
            vals = {}
            for proto, value in (("tcp", tcp), ("udp", udp)):
                norm = valid_port_range(str(value or ""))
                if not norm:
                    return {"ok": False,
                            "error": f"неверный диапазон {proto.upper()}: {value}"}
                vals[proto] = norm
            self.cfg["game_filter_tcp_range"] = vals["tcp"]
            self.cfg["game_filter_udp_range"] = vals["udp"]
            config.save(self.cfg)
            if self.enabled:
                self.enable()
            _log(f"game_filter_ranges -> tcp={vals['tcp']} udp={vals['udp']}")
            return {**self.get_settings(), "ok": True,
                    "message": f"TCP: {vals['tcp']}, UDP: {vals['udp']}"}
        except Exception as e:  # noqa: BLE001
            _log(f"game_filter_ranges error: {e}")
            return {"ok": False, "error": str(e)}

    def set_ipset_mode(self, mode: str = "loaded") -> dict:
        """Режим IPSet-фильтра: loaded / none / any (как zapret service.bat → IPSet Filter)."""
        try:
            from . import game
            mode = str(mode or "loaded")
            if mode not in game.IPSET_MODES:
                return {"ok": False, "error": f"неизвестный режим: {mode}"}
            self.cfg["ipset_mode"] = mode
            config.save(self.cfg)
            game.apply_ipset_mode(mode, _bundle_base() / "data", _log)
            if self.enabled:
                self.enable()          # winws2 перечитает ipset-all.txt
            _log(f"ipset_mode -> {mode}")
            return {**self.get_settings(), "ok": True, "message": f"IPSet: {mode}"}
        except Exception as e:  # noqa: BLE001
            _log(f"ipset_mode error: {e}")
            return {"ok": False, "error": str(e)}

    def set_youtube_ws(self, mode: str = "ws-disorder") -> dict:
        """Переключает режим YouTube WS (профиль wssize для googlevideo)."""
        try:
            from .strategies import YOUTUBE_WS_MODES, DEFAULT_YOUTUBE_WS
            mode = str(mode or DEFAULT_YOUTUBE_WS)
            if mode not in YOUTUBE_WS_MODES:
                return {"ok": False, "error": f"неизвестный режим: {mode}",
                        "youtube_ws": self.cfg.get("youtube_ws", DEFAULT_YOUTUBE_WS)}
            self.cfg["youtube_ws"] = mode
            config.save(self.cfg)
            if self.enabled:
                self.enable()          # перезапуск winws2 с новым профилем
            _log(f"youtube_ws: режим = {mode}")
            return {**self.get_settings(), "ok": True, "message": f"YouTube WS: {mode}"}
        except Exception as e:  # noqa: BLE001
            _log(f"youtube_ws error: {e}")
            return {"ok": False, "error": str(e)}

    def set_setting(self, key: str, value) -> dict:
        if key not in ("autostart", "monitor", "auto_enable", "game_filter", "doh",
                       "voice_confirm", "voice_watch"):
            return self.get_settings()
        val = bool(value)
        if key == "autostart":
            ok = False
            try:
                from . import autostart
                ok = autostart.set_enabled(val)
            except Exception as e:  # noqa: BLE001
                _log(f"autostart set error: {e}")
            # В cfg пишем ФАКТ: если задачу не удалось создать (нет .exe) — off.
            self.cfg["autostart"] = val and ok
            if val and not ok:
                _log("autostart: задача НЕ создана (нужен собранный .exe)")
        else:
            self.cfg[key] = val
        config.save(self.cfg)
        # GameFilter меняет аргументы winws — если обход включён, перезапускаем,
        # чтобы игровые порты применились сразу.
        if key == "game_filter" and self.enabled:
            _log(f"game_filter -> {val}: перезапуск обхода")
            self.enable()
        # DoH включаем/выключаем сразу (смена DNS адаптера идёт в фоне, чтобы не тормозить UI).
        if key == "doh":
            if val and self.enabled:
                self._start_doh_async()
            elif not val:
                threading.Thread(target=self._stop_doh, daemon=True).start()
        # Детектор голоса включаем/выключаем на лету, если обход уже работает.
        if key == "voice_watch" and self.enabled:
            if val:
                self._start_voicewatch()
            elif self._voicewatch is not None:
                try:
                    self._voicewatch.stop()
                except Exception:  # noqa: BLE001
                    pass
                self._voicewatch = None
        return self.get_settings()

    # ---- Свои сайты в обход (пользовательский hostlist winws) ----
    def _seed_default_sites(self) -> None:
        """Досыпает популярные домены по умолчанию, если набор ещё не засеян (или
        появилась новая версия набора). Пользовательские домены не трогаем."""
        from . import sites
        try:
            if int(self.cfg.get("sites_seed_version", 0)) < sites.SEED_VERSION:
                n = sites.merge_defaults()
                self.cfg["sites_seed_version"] = sites.SEED_VERSION
                config.save(self.cfg)
                _log(f"sites: засеяны популярные домены (всего в списке {n})")
        except Exception as e:  # noqa: BLE001
            _log(f"sites seed failed: {e}")

    def sites_get(self) -> dict:
        """Текущий список своих доменов для окна настроек."""
        from . import sites
        domains = sites.read_domains()
        return {"text": "\n".join(domains), "count": len(domains)}

    def sites_set(self, text: str = "") -> dict:
        """Сохраняет свой список доменов в hostlist и, если обход включён,
        перезапускает winws, чтобы новые сайты сразу попали под обход."""
        from . import sites
        domains = sites.parse(text)
        try:
            sites.write_domains(domains)
        except Exception as e:  # noqa: BLE001
            _log(f"sites: не удалось записать список: {e}")
            return {"ok": False, "error": "Не удалось сохранить список",
                    "text": text, "count": len(domains)}
        _log(f"sites: сохранено своих доменов: {len(domains)}")
        applied = False
        if self.enabled:
            self.enable()            # перечитать hostlist движком
            applied = True
        msg = f"Сохранено сайтов: {len(domains)}"
        if applied:
            msg += " — уже в обходе"
        elif domains:
            msg += " — включи обход, чтобы применить"
        return {"ok": True, "count": len(domains),
                "text": "\n".join(domains), "message": msg}

    # ---- VPN-для-Discord ----
    _VPN_PROTO = {"hysteria2": "Hysteria2", "vless-reality": "VLESS-Reality",
                  "trojan-reality": "Trojan-Reality", "vless-tls": "VLESS-TLS",
                  "trojan-tls": "Trojan-TLS", "vmess": "VMess",
                  "shadowsocks": "Shadowsocks"}

    def _vpn_country_ru(self, country: str) -> str:
        return vpn.COUNTRIES.get(country, ("", "Сервер"))[1]

    _VPN_OTHER = "__other__"   # ключ строки-корзины для серверов без опознанной страны

    def _vpn_server_rows(self) -> list:
        """Список для UI: ПО СТРОКЕ НА СТРАНУ (как в клиентах подписки), а не на
        каждый сервер — иначе из большой подписки вываливаются сотни строк. Внутри
        страны конкретный (живой) сервер выберется при подключении. Серверы без
        опознанной страны собираем в одну строку «Другие»."""
        order, groups = [], {}
        for s in self._vpn_servers:
            key = s.country or self._VPN_OTHER
            if key not in groups:
                groups[key] = []
                order.append(key)
            groups[key].append(s)
        rows = []
        for key in order:
            servs = groups[key]
            best = servs[0]                       # список уже отсортирован по приоритету протокола
            proto = self._VPN_PROTO.get(best.kind, best.kind)
            n = len(servs)
            sub = proto if n == 1 else f"{proto} · {n} серв."
            name = "🌍 Другие" if key == self._VPN_OTHER else self._vpn_country_ru(key)
            rows.append({"id": key,
                         "country": "auto" if key == self._VPN_OTHER else key,
                         "name": name, "sub": sub})
        return rows

    def _vpn_selected(self) -> str:
        """Выбранная страна ('' = авто, слаг страны, или __other__)."""
        return self.cfg.get("vpn_country", "") or ""

    def _vpn_pool_for(self, sel: str) -> list:
        """Серверы-кандидаты под выбор: авто = все; страна = серверы этой страны;
        __other__ = серверы без опознанной страны."""
        if not sel:
            return list(self._vpn_servers)
        if sel == self._VPN_OTHER:
            return [s for s in self._vpn_servers if not s.country]
        return [s for s in self._vpn_servers if s.country == sel]

    def _vpn_title(self, server) -> str:
        return server.name or f"{self._vpn_country_ru(server.country)} · {self._VPN_PROTO.get(server.kind, server.kind)}"

    def vpn_get_state(self) -> dict:
        return {
            "available": self.singbox.available(),   # забандлен ли бинарник sing-box
            "imported": bool(self._vpn_servers),
            "servers": self._vpn_server_rows(),
            "count": len(self._vpn_servers),         # серверов всего (строк может быть меньше)
            "selected": self._vpn_selected() or "auto",
            "enabled": self.singbox.is_running(),
            "sub_url": self.cfg.get("vpn_sub_url", ""),
            "hwid": self.cfg.get("vpn_hwid", ""),
            "panel_title": self.cfg.get("vpn_panel_title", ""),
            "announce": self.cfg.get("vpn_panel_announce", ""),
        }

    # Разные sub-сервисы отдают конфиг ТОЛЬКО «знакомым» клиентам и режут чужой
    # User-Agent (напр. skippnet: наш UA → HTTP 445, а под Streisand отдаёт полный
    # xray-JSON). Перебираем распространённые UA и берём ответ, из которого удалось
    # вытащить больше всего серверов. Streisand первым — под него отдают Happ-JSON.
    _SUB_UAGENTS = ["Streisand", "Happ/1.11.0", "v2rayNG/1.9.5", "clash-verge/1.5",
                    "sing-box", "FreeConnect"]

    def vpn_hwid(self) -> str:
        """ID устройства (HWID) для панелей с привязкой к устройству.

        Это не «слежка»: панели-шлюзы Happ/3x-ui/Remnawave с включённым device-limit
        отдают клиенту БЕЗ HWID заглушку — один нерабочий сервер и remarks вида
        «Данное приложение не поддерживается». Свой ID = своя запись устройства."""
        return str(self.cfg.get("vpn_hwid") or "").strip()

    def _ensure_hwid(self, url: str = "") -> str:
        """HWID из ссылки (параметр HWID) → из настроек → сгенерировать и запомнить.

        Стабильность важна: от ID зависит запись устройства на панели, и он не должен
        меняться от запуска к запуску (иначе копились бы «мёртвые» устройства)."""
        url_hwid = ""
        try:
            src = url or str(self.cfg.get("vpn_sub_url") or "")
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(src).query)
            url_hwid = (qs.get("HWID") or qs.get("hwid") or [""])[0].strip()
        except Exception:  # noqa: BLE001
            url_hwid = ""
        hwid = self.vpn_hwid()
        if url_hwid and url_hwid != hwid:
            self.cfg["vpn_hwid"] = url_hwid        # ссылка сама диктует устройство
            config.save(self.cfg)
            return url_hwid
        if hwid:
            return hwid
        hwid = os.urandom(16).hex()
        self.cfg["vpn_hwid"] = hwid
        config.save(self.cfg)
        return hwid

    def vpn_set_hwid(self, value) -> dict:
        """Задать HWID вручную (напр. скопированный из Happ, чтобы не занимать
        отдельное устройство) и, если ссылка уже есть, сразу перечитать подписку."""
        val = str(value or "").strip()
        self.cfg["vpn_hwid"] = val
        config.save(self.cfg)
        url = str(self.cfg.get("vpn_sub_url") or "").strip()
        if url:
            return self.vpn_import(url=url)
        return {**self.vpn_get_state(), "ok": True,
                "message": "ID устройства сохранён" if val else "ID устройства очищен"}

    def _sub_headers(self, ua: str, url: str = "") -> dict:
        """Заголовки «как у настоящего клиента»: панели с device-limit смотрят на
        X-HWID и на платформу, а не только на User-Agent."""
        headers = {"User-Agent": ua}
        hwid = self._ensure_hwid(url)
        if not hwid:
            return headers
        ver = ua.split("/", 1)[1] if "/" in ua else __version__
        headers.update({
            "X-HWID": hwid,
            "X-Device-OS": "Windows",
            "X-Ver-OS": f"{platform.release()} {platform.version()}".strip() or "Windows",
            "X-Device-model": platform.machine() or "PC",
            "X-App-Version": ver,
            "X-Device-Locale": "ru",
        })
        return headers

    @staticmethod
    def _decode_panel_header(value: str) -> str:
        """Значения заголовков панели (Announce/Profile-Title) бывают base64:…"""
        v = str(value or "").strip()
        if not v:
            return ""
        if v.lower().startswith("base64:"):
            raw = v[7:].strip()
            try:
                import base64 as _b64
                v = _b64.b64decode(raw + "=" * (-len(raw) % 4)).decode("utf-8", "replace")
            except Exception:  # noqa: BLE001
                return raw
        return v.strip()

    def _panel_meta(self, headers) -> dict:
        """Человекочитаемые сообщения панели: без них причина («кончились
        устройства», «подписка истекла») оставалась невидимой для пользователя."""
        get = (lambda k: headers.get(k, "") if headers else "")
        announce = self._decode_panel_header(get("Announce"))
        title = self._decode_panel_header(get("Profile-Title"))
        meta = {
            "title": title,
            "announce": announce,
            "provider": str(get("Providerid") or "").strip(),
            "userinfo": str(get("Subscription-Userinfo") or "").strip(),
            "hint": "",
        }
        low = announce.lower()
        if "устройств" in low and ("макс" in low or "лимит" in low):
            meta["hint"] = ("Подписка упёрлась в лимит устройств: открой бота подписки, "
                            "раздел «Устройства», и удали лишние. Либо вставь в поле ниже "
                            "ID устройства из Happ — тогда FreeConnect будет считаться тем же "
                            "устройством и не займёт отдельный слот.")
        return meta

    def _fetch_subscription_servers(self, url: str):
        """Скачивает подписку, перебирая User-Agent; возвращает (text, servers, meta)
        с максимумом распознанных серверов. Бросает последнюю сетевую ошибку, если
        ни один UA не ответил."""
        import urllib.request
        best_text, best, best_meta = "", [], {}
        last_err = None
        for ua in self._SUB_UAGENTS:
            try:
                req = urllib.request.Request(url, headers=self._sub_headers(ua, url))
                with urllib.request.urlopen(req, timeout=12) as r:  # noqa: S310 (ввод юзера)
                    text = r.read().decode("utf-8", "replace")
                    meta = self._panel_meta(getattr(r, "headers", None))
            except Exception as e:  # noqa: BLE001
                last_err = e
                continue
            try:
                servers = vpn.parse_servers(text)
            except Exception:  # noqa: BLE001
                servers = []
            if len(servers) > len(best):
                best_text, best, best_meta = text, servers, meta
            if len(best) >= 2:   # достаточно — не гоняем остальные UA
                break
        if not best_text and last_err is not None:
            raise last_err
        return best_text, best, best_meta

    def vpn_import(self, url: str = "", json_text: str = "") -> dict:
        """Импорт подписки: скачать по ссылке ИЛИ разобрать вставленный JSON.
        Наполняет список серверов и кэширует его в конфиг."""
        url = (url or "").strip()
        json_text = (json_text or "").strip()
        if json_text:
            text = json_text
            meta: dict = {}
            try:
                servers = vpn.parse_servers(text)
            except Exception as e:  # noqa: BLE001
                _log(f"vpn: не разобрал вставленный конфиг: {e}")
                return {**self.vpn_get_state(), "ok": False, "error": "Не разобрал конфиг — формат не распознан"}
        elif url:
            try:
                text, servers, meta = self._fetch_subscription_servers(url)
            except Exception as e:  # noqa: BLE001
                _log(f"vpn: скачать подписку не вышло: {e}")
                return {**self.vpn_get_state(), "ok": False,
                        "error": "Не удалось скачать подписку — проверь ссылку и интернет"}
        else:
            return {**self.vpn_get_state(), "ok": False, "error": "Вставь ссылку-подписку или конфиг JSON"}

        if not servers:
            return {**self.vpn_get_state(), "ok": False,
                    "error": "В подписке нет подходящих зарубежных серверов (VLESS/Trojan/Hysteria2/SS/VMess)"}

        self._vpn_servers = servers
        self.cfg["vpn_config"] = text
        if url:
            self.cfg["vpn_sub_url"] = url
        self.cfg["vpn_panel_announce"] = meta.get("announce", "")
        self.cfg["vpn_panel_title"] = meta.get("title", "")
        self.cfg["vpn_panel_provider"] = meta.get("provider", "")
        config.save(self.cfg)
        st = self.vpn_get_state()
        st["ok"] = True
        st["message"] = f"Импортировано серверов: {len(servers)}"
        if meta.get("hint"):
            st["warning"] = meta["hint"]
        # Заглушку ищем и в сыром тексте, и в именах серверов: JSON от панели может
        # прийти с экранированной кириллицей (\u0414…), и по тексту её не видно.
        elif vpn.looks_like_stub(text) or any(vpn.looks_like_stub(s.name) for s in servers):
            st["warning"] = ("Панель отдала заглушку вместо списка серверов — она не признала "
                             "клиента. Обычно нужен ID устройства (HWID): либо свой свободный "
                             "слот в боте подписки, либо ID из Happ (см. поле ниже).")
        if st.get("warning"):
            _log("vpn: " + st["warning"])
        return st

    def vpn_select(self, country: str = "") -> dict:
        """Выбор страны-выхода ('auto' = любая, живой по приоритету; '__other__' =
        прочие). Конкретный сервер внутри страны подбирается по живости при включении.
        Если туннель уже поднят — перезапускаем на новый выбор."""
        sel = (country or "").strip()
        if sel == "auto":
            sel = ""
        self.cfg["vpn_country"] = sel
        config.save(self.cfg)
        if self.singbox.is_running():
            return self.vpn_set_enabled(True)
        return {**self.vpn_get_state(), "ok": True}

    def vpn_set_enabled(self, on) -> dict:
        """Включить/выключить туннель.

        Включение идёт В ФОНЕ: подбор рабочего сервера занимает секунды, а раньше он
        выполнялся прямо в вызове из UI — окно подвисало и тумблер «не выключался».
        Итог подключения прилетает событием onVpnResult."""
        on = bool(on)
        if not on:
            self._vpn_cancel.set()          # прервать идущий подбор, если он есть
            for engine in (self._vpn_probe, self.singbox):
                try:
                    engine.stop()
                except Exception as e:  # noqa: BLE001
                    _log(f"vpn stop: {e}")
            self._vpn_winner = None
            self.cfg["vpn_enabled"] = False
            config.save(self.cfg)
            self._push("onVpnState", False)
            return {**self.vpn_get_state(), "ok": True, "message": "VPN для Discord выключен"}

        if not self._vpn_servers:
            return {**self.vpn_get_state(), "ok": False, "error": "Сначала импортируй подписку"}
        if self._vpn_connecting:
            return {**self.vpn_get_state(), "ok": True, "connecting": True,
                    "message": "Подключение уже идёт…"}

        self._vpn_cancel.clear()
        self._vpn_connecting = True
        threading.Thread(target=self._vpn_connect_worker, daemon=True,
                         name="vpn-connect").start()
        return {**self.vpn_get_state(), "ok": True, "connecting": True,
                "message": "Подбираю рабочий сервер…"}

    def _vpn_probe_engine(self, idx: int):
        """Экземпляр sing-box под проверку. Нулевой — общий (его же видят тесты),
        остальные создаются на лету для параллельных проб."""
        if idx == 0:
            return self._vpn_probe
        return SingBox(log=_log, name=f"singbox-probe{idx}", kill_others=False)

    def vpn_check_route(self) -> dict:
        """Показать ЧЕЛОВЕКУ, куда реально идёт трафик (а не просить верить на слово).

        Меряем «кто мы для внешнего мира» двумя путями:
        - напрямую, как это делает браузер (наш процесс — НЕ Discord): должен быть
          домашний IP пользователя;
        - через SOCKS-пробник к тому же VPN-серверу, что стоит в туннеле: IP страны VPN.

        Если первый пункт показывает страну VPN — маршрутизация сломана, и это видно
        сразу, без догадок."""
        if not self.singbox.is_running():
            return {"ok": False, "error": "Сначала включи «Весь Discord через VPN»"}
        out: dict = {"ok": True, "direct": None, "vpn": None}
        try:
            d = vpn.ip_info()
            d["country_ru"] = vpn.country_ru(d.get("country_code", ""), d.get("country", ""))
            out["direct"] = d
        except Exception as e:  # noqa: BLE001
            _log(f"vpn route-check: прямой замер не вышел — {e}")
            out["direct_error"] = str(e)

        winner = self._vpn_winner
        if winner is None:
            out["vpn_error"] = "не помню выбранный сервер — переподключись"
        else:
            port = vpn.free_local_port()
            engine = self._vpn_probe_engine(0)
            try:
                engine.start(vpn.build_probe_config(winner, port), settle=1.0)
                v = vpn.ip_info(socks_port=port)
                v["country_ru"] = vpn.country_ru(v.get("country_code", ""), v.get("country", ""))
                out["vpn"] = v
            except Exception as e:  # noqa: BLE001
                _log(f"vpn route-check: замер через туннель не вышел — {e}")
                out["vpn_error"] = str(e)
            finally:
                try:
                    engine.stop()
                except Exception:  # noqa: BLE001
                    pass
        d_ip = (out.get("direct") or {}).get("ip")
        v_ip = (out.get("vpn") or {}).get("ip")
        out["same"] = bool(d_ip and v_ip and d_ip == v_ip)
        _log(f"vpn route-check: напрямую={d_ip} через VPN={v_ip} same={out['same']}")
        return out

    def _vpn_probe_server(self, cand, idx: int = 0) -> bool:
        """Проверка ОДНОГО сервера без TUN: поднимаем лёгкий socks-конфиг и смотрим,
        реально ли через него ходит трафик. Системную сеть не трогаем."""
        engine = self._vpn_probe_engine(idx)
        port = vpn.free_local_port()
        try:
            engine.start(vpn.build_probe_config(cand, port), settle=1.2)
        except Exception as e:  # noqa: BLE001
            _log(f"vpn: пробник не поднялся для '{self._vpn_title(cand)}' — {e}")
            return False
        try:
            # 7с: цепочка (вход + зарубежный выход) отвечает медленнее прямого сервера,
            # на коротком таймауте рабочие маршруты отбраковывались.
            return vpn.tunnel_works(port, timeout=8.0)
        finally:
            try:
                engine.stop()
            except Exception:  # noqa: BLE001
                pass

    def _vpn_find_working(self, candidates: list, batch: int = 4, limit: int = 24):
        """Ищет сервер, через который РЕАЛЬНО идёт трафик.

        Проверяем пачками параллельно: в этой подписке живых серверов заметно меньше
        половины, и последовательный перебор по одному занимал бы минуты."""
        import concurrent.futures as cf
        pool = candidates[:limit]
        checked = 0
        for start in range(0, len(pool), batch):
            if self._vpn_cancel.is_set():
                return None
            chunk = pool[start:start + batch]
            self._push("onVpnProgress", {"done": checked, "total": len(pool)})
            good: set[str] = set()
            with cf.ThreadPoolExecutor(max_workers=len(chunk)) as ex:
                futs = {ex.submit(self._vpn_probe_server, c, i): c
                        for i, c in enumerate(chunk)}
                for fut in cf.as_completed(futs):
                    cand = futs[fut]
                    try:
                        if fut.result():
                            good.add(cand.uid())
                    except Exception as e:  # noqa: BLE001
                        _log(f"vpn: проба '{self._vpn_title(cand)}' сорвалась — {e}")
            checked += len(chunk)
            for cand in chunk:                 # держим исходный приоритет
                if cand.uid() in good:
                    return cand
            _log(f"vpn: пачка из {len(chunk)} серверов не пропустила трафик — дальше")
        self._push("onVpnProgress", {"done": checked, "total": len(pool)})
        return None

    def _vpn_connect_worker(self) -> None:
        """Фоновый подбор: находим сервер, через который РЕАЛЬНО идёт трафик, и только
        для него поднимаем TUN. Раньше TUN поднимался на каждого кандидата — адаптер не
        успевал освобождаться («file already exists») и рвалась вся сеть."""
        ok, message, error = False, "", ""
        try:
            sel = self._vpn_selected()
            pool = self._vpn_pool_for(sel) or list(self._vpn_servers)
            candidates = vpn.live_candidates(pool)
            if not candidates:
                error = "Нет доступных серверов"
                return

            winner = self._vpn_find_working(candidates)
            if self._vpn_cancel.is_set():
                _log("vpn: подбор отменён пользователем")
                return
            if winner is None:
                checked = min(len(candidates), 24)
                where = "в этой стране" if self._vpn_selected() else "в подписке"
                error = (f"Проверено серверов {where}: {checked} — ни один не отвечает. "
                         f"Попробуй другую страну или «Авто».")
                return
            _log(f"vpn: '{self._vpn_title(winner)}' — трафик идёт, поднимаю туннель")
            if self._vpn_cancel.is_set():
                return

            # TUN поднимаем один раз — уже для проверенного сервера. Адаптер мог
            # остаться занятым от прошлого запуска, поэтому одна повторная попытка.
            last = None
            for attempt in range(2):
                try:
                    self.singbox.start(vpn.build_singbox_config(winner))
                    last = None
                    break
                except Exception as e:  # noqa: BLE001
                    last = e
                    _log(f"vpn: туннель не поднялся ({e}) — попытка {attempt + 1}")
                    try:
                        self.singbox.stop()
                    except Exception:  # noqa: BLE001
                        pass
                    time.sleep(1.5)
            if last is not None:
                error = f"Не удалось поднять туннель: {last}"
                return

            self.cfg["vpn_enabled"] = True
            config.save(self.cfg)
            self._vpn_winner = winner
            ok = True
            message = f"Discord идёт через VPN: {self._vpn_title(winner)}"
            _log(f"vpn: подключено — {self._vpn_title(winner)}")
        except Exception as e:  # noqa: BLE001
            error = f"Ошибка подключения: {e}"
            _log(f"vpn connect worker: {e}")
        finally:
            self._vpn_connecting = False
            if not ok:
                # Не оставляем поднятый TUN с нерабочим выходом: без сети Discord
                # чувствует себя хуже, чем вообще без VPN.
                try:
                    self.singbox.stop()
                except Exception:  # noqa: BLE001
                    pass
                if not self._vpn_cancel.is_set():
                    self.cfg["vpn_enabled"] = False
                    config.save(self.cfg)
            self._push("onVpnState", ok)
            self._push("onVpnResult", {"ok": ok, "message": message, "error": error})

    # ---- Соединение Telegram (локальный MTProto-прокси, см. tgproxy.py) ----
    def _tg_secret(self) -> str:
        """Секрет прокси. Генерируем один раз и храним в конфиге: от него зависит
        ссылка, которую пользователь добавил в Telegram, — она не должна меняться
        от запуска к запуску, иначе придётся добавлять прокси заново."""
        secret = str(self.cfg.get("tg_secret") or "").strip()
        if len(secret) != 32:
            secret = os.urandom(16).hex()
            self.cfg["tg_secret"] = secret
            config.save(self.cfg)
        return secret

    def tg_get_state(self) -> dict:
        st = self.tgproxy.status()
        port = st.get("port") or int(self.cfg.get("tg_port", tgproxy.DEFAULT_PORT))
        link = st.get("link") or tgproxy.deeplink(
            port, tgproxy.LOCAL_HOST, self._tg_secret(),
            str(self.cfg.get("tg_faketls") or ""))
        return {
            "available": st.get("available", False),
            "enabled": st.get("running", False),
            "running": st.get("running", False),
            "port": port,
            "host": tgproxy.LOCAL_HOST,
            "link": link,
            "deeplink": link,           # старое имя поля — чтобы не ломать UI
            "version": st.get("version", ""),
            "core_latest": str(self.cfg.get("tg_core_latest") or ""),
            "cfproxy": bool(self.cfg.get("tg_cfproxy", True)),
            "h2": bool(self.cfg.get("tg_h2", True)),
            "cf_domains": list(self.cfg.get("tg_cf_domains") or []),
            "faketls": str(self.cfg.get("tg_faketls") or ""),
            # Telegram ходит через наш локальный прокси, поэтому без запущенного
            # FreeConnect связи не будет. Если автозапуск выключен — UI предупредит,
            # иначе после перезагрузки человек решит, что сломался Telegram.
            "autostart": bool(self.cfg.get("autostart", False)),
            "error": st.get("error", ""),
        }

    def tg_set_enabled(self, on) -> dict:
        """Включить/выключить соединение Telegram. Ядро при старте само прогревает
        пул WebSocket и подтягивает список резервных доменов. winws/VPN не трогаем."""
        on = bool(on)
        if not on:
            try:
                self.tgproxy.stop()
            except Exception as e:  # noqa: BLE001
                _log(f"tg stop: {e}")
            self.cfg["tg_enabled"] = False
            config.save(self.cfg)
            self._push("onTgState", False)
            return {**self.tg_get_state(), "ok": True, "message": "Соединение Telegram выключено"}

        port = int(self.cfg.get("tg_port", tgproxy.DEFAULT_PORT))
        try:
            actual = self.tgproxy.start(
                port=port,
                secret=self._tg_secret(),
                dc_ips=self.cfg.get("tg_dc_ips") or None,
                cfproxy=bool(self.cfg.get("tg_cfproxy", True)),
                h2=bool(self.cfg.get("tg_h2", True)),
                cf_domains=self.cfg.get("tg_cf_domains") or (),
                fake_tls_domain=str(self.cfg.get("tg_faketls") or ""),
                pool_size=int(self.cfg.get("tg_pool_size", 4)),
            )
        except TgProxyError as e:
            return {**self.tg_get_state(), "ok": False, "error": str(e)}
        except Exception as e:  # noqa: BLE001
            _log(f"tg start: {e}")
            return {**self.tg_get_state(), "ok": False, "error": f"Не удалось запустить прокси: {e}"}
        moved = actual != port
        if moved:
            # Порт был занят (например, у пользователя уже запущен отдельный tg-ws-proxy).
            # Запоминаем фактический, иначе ссылка разойдётся с реальностью.
            self.cfg["tg_port"] = actual
            _log(f"tg: порт {port} занят, слушаю {actual}")
        self.cfg["tg_enabled"] = True
        self.cfg["tg_core_version"] = tgproxy.core_version()
        config.save(self.cfg)
        self._push("onTgState", True)
        message = f"Прокси Telegram слушает {tgproxy.LOCAL_HOST}:{actual}"
        if moved:
            message += " (прежний порт был занят — добавь прокси в Telegram заново)"
        return {**self.tg_get_state(), "ok": True, "message": message}

    def tg_autoconfigure(self) -> dict:
        """«Настроить автоматически»: поднимает прокси (если выключен) и открывает
        tg://-ссылку — Telegram сам предложит добавить прокси."""
        if not self.tgproxy.is_running():
            res = self.tg_set_enabled(True)
            if not res.get("ok"):
                return res
        link = self.tgproxy.link() or self.tg_get_state()["link"]
        try:
            os.startfile(link)  # noqa: S606  зарегистрированный обработчик tg:// = Telegram
        except Exception as e:  # noqa: BLE001
            _log(f"tg deeplink: {e}")
            return {**self.tg_get_state(), "ok": False,
                    "error": "Не удалось открыть Telegram — добавь прокси вручную по ссылке: "
                             f"{link}"}
        return {**self.tg_get_state(), "ok": True,
                "message": "Открыл Telegram — подтверди добавление прокси в приложении"}

    def tg_set_options(self, port=None, cfproxy=None, h2=None, cf_domains=None,
                       faketls=None) -> dict:
        """Меняет настройки соединения Telegram. Если прокси уже работает —
        перезапускаем его, чтобы изменения вступили в силу сразу."""
        changed = False
        if port is not None:
            try:
                new_port = int(port)
            except (TypeError, ValueError):
                new_port = 0
            if 1 <= new_port <= 65535 and new_port != int(self.cfg.get("tg_port", 0)):
                self.cfg["tg_port"] = new_port
                changed = True
        for key, value in (("tg_cfproxy", cfproxy), ("tg_h2", h2)):
            if value is not None and bool(value) != bool(self.cfg.get(key)):
                self.cfg[key] = bool(value)
                changed = True
        if cf_domains is not None:
            domains = [str(d).strip().lower() for d in cf_domains if str(d).strip()]
            if domains != list(self.cfg.get("tg_cf_domains") or []):
                self.cfg["tg_cf_domains"] = domains
                changed = True
        if faketls is not None:
            domain = str(faketls).strip().lower()
            if domain != str(self.cfg.get("tg_faketls") or ""):
                self.cfg["tg_faketls"] = domain
                changed = True
        config.save(self.cfg)
        if changed and self.tgproxy.is_running():
            self.tg_set_enabled(False)
            res = self.tg_set_enabled(True)
            if not res.get("ok"):
                return res
            return {**res, "message": (res.get("message", "") + " Настройки применены.").strip()}
        return {**self.tg_get_state(), "ok": True, "message": "Настройки сохранены"}

    def tg_update_core(self) -> dict:
        """Кнопка «Обновить ядро»: скачивает свежее ядро и применяет без переустановки.

        Если прокси Telegram работает — перезапускаем его на новом ядре, чтобы
        человек сразу увидел эффект.
        """
        from . import tgws_update
        before = tgws_update.tgproxy.core_version()
        info = tgws_update.check()
        if info.get("error"):
            _log(f"tg update core: проверка не удалась: {info['error']}")
            return {**self.tg_get_state(), "ok": False,
                    "error": f"Проверить не удалось: {info['error']}"}
        if not info.get("available"):
            self.cfg["tg_core_latest"] = info.get("latest", "")
            self.cfg["tg_core_checked_at"] = time.time()
            config.save(self.cfg)
            return {**self.tg_get_state(), "ok": True,
                    "message": f"Ядро уже актуально ({before})"}
        _log(f"tg update core: ставим {info.get('latest')} (было {before})")
        res = tgws_update.install(info.get("tag") or "", log=_log)
        if not res.get("ok"):
            return {**self.tg_get_state(), "ok": False,
                    "error": f"Обновить не удалось: {res.get('error')}"}
        self.cfg["tg_core_version"] = res.get("version") or before
        self.cfg["tg_core_latest"] = info.get("latest", "")
        self.cfg["tg_core_checked_at"] = time.time()
        config.save(self.cfg)
        restarted = False
        if self.tgproxy.is_running():
            try:
                self.tg_set_enabled(False)
                restarted = bool(self.tg_set_enabled(True).get("ok"))
            except Exception as e:  # noqa: BLE001
                _log(f"tg update core: прокси не перезапустился: {e}")
        message = f"Ядро обновлено: {before} → {self.cfg['tg_core_version']}"
        if restarted:
            message += " (прокси перезапущен)"
        _log("tg update core: " + message)
        return {**self.tg_get_state(), "ok": True, "message": message}

    def tg_check_core_update(self) -> dict:
        """Ручная проверка: не вышло ли у ядра обхода Telegram новой версии."""
        try:
            from . import tgws_update
            info = tgws_update.check()
        except Exception as e:  # noqa: BLE001
            _log(f"tgws update check: {e}")
            return {**self.tg_get_state(), "ok": False,
                    "error": f"Не удалось проверить обновление ядра: {e}"}
        self.cfg["tg_core_latest"] = info.get("latest", "")
        self.cfg["tg_core_checked_at"] = time.time()
        config.save(self.cfg)
        if info.get("available"):
            message = (f"У ядра вышла версия {info['latest']} (у нас {info['local']}). "
                       "Она попадёт в следующем обновлении FreeConnect.")
        elif info.get("error"):
            message = f"Проверить не удалось: {info['error']}"
        else:
            message = f"Ядро обхода Telegram актуально ({info.get('local')})"
        return {**self.tg_get_state(), "ok": True, "message": message}


    def tg_diagnose(self) -> dict:
        """Проверка соединения Telegram «по ступеням»: ядро, локальный прокси, прямой
        канал до дата-центра, резерв через Cloudflare. Чтобы сбой было видно, а не
        угадывать (сама логика — в tgproxy.diagnose)."""
        try:
            res = tgproxy.diagnose(
                running=self.tgproxy.is_running(),
                port=self.tgproxy.port(),
                dc_ips=self.cfg.get("tg_dc_ips") or None,
            )
        except Exception as e:  # noqa: BLE001
            _log(f"tg diagnose: {e}")
            return {"ok": False, "rows": [],
                    "verdict": f"Не удалось выполнить проверку: {e}", "hint": ""}
        _log(f"tg diagnose: ok={res.get('ok')} — {res.get('verdict')}")
        return res

    def enable(self) -> dict:
        if not self.strategy_name:
            return self._state()
        strat = self._find_strategy(self.strategy_name)
        if not strat:
            return self._state()
        try:
            self.engine.start(strat)
            self.enabled = True
            self._start_monitors()
            self._start_doh_async()
        except EngineError as e:
            self.enabled = False
            self._push("onError", str(e))
        if self.tray:
            self.tray.set_active(self.enabled)
        return self._state()

    def disable(self) -> dict:
        self._stop_monitors()
        threading.Thread(target=self._stop_doh, daemon=True).start()  # откат DNS в фоне
        self.engine.stop()
        self.enabled = False
        if self.tray:
            self.tray.set_active(False)
        return self._state()

    def _start_engine_watch(self) -> None:
        """Сторож winws: если обход «включён», а процесса нет — поднимаем и честно
        сообщаем состояние.

        Раньше никто не смотрел на процесс: winws мог умереть (конфликт WinDivert,
        чужая программа, сбой драйвера), а приложение продолжало показывать
        «включено» — человек оставался без обхода и без объяснения.
        """
        th = getattr(self, "_engine_watch_thread", None)
        if th is not None and th.is_alive():
            return
        # Переиспользуем существующий Event: повторный запуск сторожа не должен
        # терять прежний (иначе старый цикл не остановить).
        stop = getattr(self, "_engine_watch_stop", None)
        if stop is None:
            stop = threading.Event()
        self._engine_watch_stop = stop

        def loop() -> None:
            fails = 0
            last_try = 0.0
            while not self._engine_watch_stop.wait(5.0):
                try:
                    if not self.enabled or self._searching:
                        fails = 0
                        continue
                    if self.engine.is_running():
                        fails = 0
                        continue
                    now = time.time()
                    if now - last_try < 20.0:      # не чаще раза в 20 секунд
                        continue
                    last_try = now
                    _log("watchdog: winws не работает, хотя обход включён — перезапускаю")
                    self.enable()
                    if self.engine.is_running():
                        _log("watchdog: обход восстановлен")
                        fails = 0
                        self._push("onExternalState", self._state())
                        continue
                    fails += 1
                    if fails >= 3:
                        self.enabled = False
                        _log("watchdog: 3 неудачных перезапуска — помечаю обход выключенным")
                        self._push("onError", "Обход остановился и не поднимается. "
                                              "Проверь права администратора и выбранную стратегию.")
                        self._push("onExternalState", self._state())
                        if self.tray:
                            try:
                                self.tray.set_active(False)
                            except Exception:  # noqa: BLE001
                                pass
                except Exception as e:  # noqa: BLE001
                    _log(f"watchdog: ошибка проверки движка: {e}")

        self._engine_watch_thread = threading.Thread(target=loop, daemon=True,
                                                     name="engine-watch")
        self._engine_watch_thread.start()
        _log("watchdog: сторож winws запущен")

    def _stop_engine_watch(self) -> None:
        stop = getattr(self, "_engine_watch_stop", None)
        if stop is not None:
            stop.set()

    def pick_strategy(self, name: str) -> dict:
        self.strategy_name = name
        self._reset_recovery_state(grace=20.0)  # ручной выбор — фора от авто-ремонта
        self._save()
        return self.enable()

    def delete_strategy(self, name: str) -> dict:
        """Убирает стратегию из списка; если она своя (FreeConnect #N) — стирает с диска."""
        try:
            from .custom import load_custom, delete_custom
            for s in load_custom():
                if s.name == name:
                    delete_custom(s.id)
                    break
        except Exception:
            pass
        self.working = [w for w in self.working if w.get("name") != name]
        if self.strategy_name == name:
            self.strategy_name = None
        self._save()
        return self._state()

    def clear_strategies(self) -> dict:
        """Очищает весь список рабочих стратегий и удаляет все свои с диска."""
        try:
            from .custom import load_custom, delete_custom
            for s in load_custom():
                delete_custom(s.id)
        except Exception:
            pass
        self.working = []
        self.strategy_name = None
        self._save()
        return self._state()

    def status(self) -> dict:
        """Лёгкая проверка доступности для индикаторов."""
        if not self.enabled:
            return {"discord": None, "youtube": None, "voice": None}
        # Лёгкая проверка достижимости (без 4-сек теста «заморозки») — чтобы опрос
        # статуса не блокировал вызовы к бэкенду и окно не подвисало.
        with ThreadPoolExecutor(max_workers=2) as ex:
            fd = ex.submit(tester.check_site, "gateway.discord.gg", "/", timeout=2.5, probe_freeze=False)
            fy = ex.submit(tester.check_site, "www.youtube.com", "/", timeout=2.5, probe_freeze=False)
            d, y = fd.result(), fy.result()
        rtt = self.monitor.last_rtt
        return {
            "discord": {"ok": d.ok, "latency": round(d.latency_ms) if d.latency_ms >= 0 else None},
            "youtube": {"ok": y.ok, "latency": round(y.latency_ms) if y.latency_ms >= 0 else None},
            "voice": {"rtt": round(rtt) if rtt is not None else None},
        }

    def start_search(self) -> None:
        if self._searching:
            return
        self._searching = True
        self._cancel.clear()
        threading.Thread(target=self._run_search, daemon=True).start()

    def cancel_search(self) -> None:
        self._cancel.set()
        self._vc_event.set()   # разбудить ожидание гайд-подтверждения голоса

    def voice_confirm_result(self, connected: bool) -> dict:
        """Вердикт человека на текущего кандидата в гайд-проверке голоса:
        True — «в Discord голос подключился», False — «дальше, не подключился»."""
        self._vc_verdict = bool(connected)
        self._vc_event.set()
        return {"ok": True}

    def start_deep_search(self) -> None:
        if self._searching:
            return
        self._searching = True
        self._cancel.clear()
        threading.Thread(target=self._run_deep, daemon=True).start()

    def refresh_strategies(self) -> None:
        """Пере-тест уже сохранённых стратегий (без генерации): поднимаем каждую заново,
        меряем доступность Discord/YouTube и задержку, затем пересортировываем список по
        актуальному состоянию. Нужно, т.к. пинг/доступность у провайдера меняются во
        времени, а список хранит замеры на момент подбора."""
        if self._searching:
            return
        self._searching = True
        self._cancel.clear()
        threading.Thread(target=self._run_refresh, daemon=True).start()

    def _run_refresh(self) -> None:
        from .autosearch import evaluate_strategy
        from .tester import DEFAULT_TARGETS
        self._stop_monitors()
        svcs = list(DEFAULT_TARGETS.keys())
        items = list(self.working)
        total = len(items)
        prev_active = self.strategy_name
        was_enabled = self.enabled
        updated: list[dict] = []
        try:
            _log(f"=== REFRESH: пере-тест {total} стратегий ===")
            for i, w in enumerate(items):
                if self._cancel.is_set():
                    break
                name = w.get("name")
                self._push("onSearchProgress", i, total, name or "?")
                strat = self._find_strategy(name) if name else None
                if not strat:
                    updated.append(w)          # нет объекта стратегии — оставляем как есть
                    continue
                try:
                    sc = evaluate_strategy(self.engine, strat, svcs)
                except Exception as e:  # noqa: BLE001
                    _log(f"refresh: «{name}» ошибка: {e}")
                    updated.append(w)
                    continue
                it = _score_to_item(sc)
                it["name"] = it["id"] = name
                it["custom"] = w.get("custom", False)
                # Подтверждённость голоса человеком сайт-замер не знает — не теряем её.
                if w.get("voice_confirmed"):
                    it["voice_confirmed"] = True
                    it["discord_ok"] = True
                self._push("onSearchResult", i, total, name,
                           {"discord": it["discord"], "youtube": it["youtube"]})
                updated.append(it)
            # После «Стоп» непроверенные стратегии сохраняем как были (не теряем список).
            done = {u.get("name") for u in updated}
            updated += [w for w in items if w.get("name") not in done]
        finally:
            updated.sort(key=lambda w: (-self._strategy_rank(w),
                                        w.get("latency") if w.get("latency") is not None else 10**9))
            self.working = updated
            # Пере-тест гонял движок по всем стратегиям — возвращаем ранее активную.
            restored = False
            if was_enabled and prev_active:
                strat = self._find_strategy(prev_active)
                if strat:
                    try:
                        self.engine.start(strat)
                        self.strategy_name = prev_active
                        self._start_monitors()
                        restored = True
                    except EngineError as e:  # noqa: BLE001
                        _log(f"refresh: не вернуть активную «{prev_active}»: {e}")
            if was_enabled and not restored:
                self.enabled = False       # честно: движок стоит — не показываем «включено»
            self._save()
            self._searching = False
            self._push("onSearchDone", self._state()["working"])

    def _run_deep(self) -> None:
        from . import deepsearch
        self._stop_monitors()
        # База для мутаций: текущая стратегия -> лучшая рабочая -> ALT -> первая встроенная.
        base_name = self.strategy_name or (self.working[0]["name"] if self.working else None)
        base = (self._find_strategy(base_name) if base_name else None) or self._find_strategy("ALT")
        if not base:
            base = load_strategies()[0]

        # Точная проверка голоса: вместо STUN-прокси гайдим человека подтвердить голос
        # в его живом Discord (единственный честный ground truth без залогина).
        if self.cfg.get("voice_confirm", False):
            self._run_deep_guided(base)
            return

        ctx = {"i": 0, "total": 0}

        def on_progress(i, total, cand):
            ctx["i"], ctx["total"] = i, total
            self._push("onSearchProgress", i, total, cand.name)

        def on_found(saved, sc):
            item = _score_to_item(sc)
            item["custom"] = True
            self._push("onSearchFound", item)

        def on_result(sc):
            # Детальный лог для реальной диагностики генерации (почему Discord не прошёл).
            try:
                parts = []
                for s in sc.services:
                    sites = ",".join(f"{x.host.split('.')[0]}={x.status}" for x in s.sites)
                    v = "" if s.voice_ok is None else (
                        f" voice={'ok' if s.voice_ok else 'DEAD'}/{s.voice_conf}[{s.voice_detail}]")
                    parts.append(f"{s.service}[{sites}{v}] ok={s.ok}")
                _log(f"CAND {sc.strategy.name}: working={sc.working} label={sc.result_label()!r} | "
                     + " | ".join(parts))
            except Exception:
                pass
            self._push("onSearchResult", ctx["i"], ctx["total"], sc.strategy.name,
                       {"discord": 0, "youtube": 0})

        results = []
        try:
            _log(f"=== DEEP SEARCH start (base={base.name}) ===")
            results = deepsearch.deep_search(
                base, engine=self.engine, budget=120, stop_on_all=True, min_all=5,
                on_progress=on_progress, on_result=on_result, on_found=on_found,
                cancel=self._cancel,
            )
            _log(f"=== DEEP SEARCH done: кандидатов={len(results)}, "
                 f"рабочих={sum(1 for r in results if r.working)} ===")
        except Exception as e:  # noqa: BLE001
            self._push("onError", f"Ошибка глубокого поиска: {e}")

        cancelled = self._cancel.is_set()
        working = [_score_to_item(r) for r in results if r.working]
        names = {w["name"] for w in working}
        # Найденное всегда добавляем в список (даже при «Стоп» — не сбрасываем перебор).
        self.working = working + [w for w in self.working if w["name"] not in names]
        if working and not cancelled:
            # Полный проход завершён: working отсортирован по баллу (services_ok, затем
            # качество голоса) — working[0] это лучшая All с быстрым/стабильным голосом.
            self.strategy_name = working[0]["name"]
            self._save()
            self.enable()
        else:
            # «Стоп»: сохраняем найденное в списке, но НЕ трогаем активную стратегию —
            # иначе ранняя остановка после одной YouTube-only перекидывала на неё
            # (тот баг: «нашёл одну ютуб-стратегию и переключил на неё»). Пусть человек
            # выберет сам; текущий рабочий обход не рушим.
            self._save()
        self._searching = False
        self._push("onSearchDone", self._state()["working"])

    def _run_deep_guided(self, base) -> None:
        """Гайд-подтверждение голоса: собираем шорт-лист кандидатов (Discord открыт по
        сайтам), затем по очереди включаем каждого и ждём, пока человек подтвердит в
        живом Discord, что голос подключился. Первое «Да» — честно подтверждённая
        стратегия, фиксируем её. winws под подтверждённым кандидатом НЕ перезапускаем,
        чтобы не оборвать уже поднятый голос."""
        from . import custom, deepsearch

        def on_progress(i, total, cand):
            self._push("onSearchProgress", i, total, cand.name)

        # Бутстрап: СРАЗУ поднимаем обход на известной рабочей стратегии, чтобы Discord
        # мог открыться и достучаться до канала ещё ДО того, как мы попросим человека
        # зайти в голосовой (иначе — тот самый тупик: «зайди в канал», а канал не
        # подключается, потому что обход ещё не включён). Стратегию НЕ сохраняем и НЕ
        # фиксируем — это лишь временный обход на время подбора; collect_site_candidates
        # ниже переиспользует этот же движок и продолжит перебор.
        boot = (self._find_strategy(self.strategy_name) if self.strategy_name else None) or base
        try:
            self.engine.start(boot)
            self._push("onGuidedBootstrap", {"name": getattr(boot, "name", "")})
            _log(f"guided: бутстрап-обход «{getattr(boot, 'name', '?')}» — Discord может открыться")
        except EngineError as e:
            _log(f"guided: бутстрап не поднялся: {e}")

        shortlist: list = []
        try:
            _log("=== GUIDED VOICE: сбор шорт-листа (Discord по сайтам) ===")
            shortlist = deepsearch.collect_site_candidates(
                base, engine=self.engine, want=5, budget=120,
                on_progress=on_progress, cancel=self._cancel)
        except Exception as e:  # noqa: BLE001
            self._push("onError", f"Ошибка поиска: {e}")

        if self._cancel.is_set():
            self._searching = False
            self._push("onVoiceConfirmDone", {"confirmed": False, "cancelled": True})
            return
        if not shortlist:
            _log("guided: кандидатов с открытым Discord не нашлось")
            self._searching = False
            self._push("onVoiceConfirmDone", {"confirmed": False, "empty": True})
            return

        # Сохраняем ВЕСЬ шорт-лист как пул своих стратегий сразу. Даже неподтверждённые
        # нужны для ручной кнопки «Сменить стратегию»: раньше сохранялась только
        # подтверждённая — и переключаться при мёртвом голосе было НЕ НА ЧТО.
        # discord_ok=False (голос ещё не подтверждён человеком), но discord_sites_ok=True.
        pool: list[dict] = []
        saved_strats: list = []
        for sc in shortlist:
            label = "All" if _sc_all_sites_ok(sc) else "Discord"
            saved = custom.add_custom(sc.strategy.args,
                                      base_name=(base.name if base else "auto"),
                                      label=label)
            saved_strats.append(saved)
            item = _score_to_item(sc)
            item["name"] = item["id"] = saved.name
            item["custom"] = True
            item["discord_ok"] = False
            item["discord_sites_ok"] = True
            pool.append(item)
        names = {p["name"] for p in pool}
        self.working = pool + [w for w in self.working if w["name"] not in names]
        self._save()

        confirmed = None
        total = len(shortlist)
        for idx, sc in enumerate(shortlist):
            if self._cancel.is_set():
                break
            saved = saved_strats[idx]
            strat = self._find_strategy(saved.name) or sc.strategy
            try:
                self.engine.start(strat)  # поднимаем winws; застрявший Discord доберётся
            except EngineError as e:
                _log(f"guided: не поднять кандидата «{saved.name}»: {e}")
                continue
            self._vc_verdict = None
            self._vc_event.clear()
            self._push("onVoiceConfirmProbe", {"index": idx + 1, "total": total,
                                               "name": saved.name})
            lat = pool[idx].get("latency")
            _log(f"guided: кандидат {idx + 1}/{total} «{saved.name}» ({lat}мс) — жду вердикт")
            got = self._vc_event.wait(timeout=90)   # даём человеку время увидеть и нажать
            if self._cancel.is_set():
                break
            if got and self._vc_verdict:
                # Человек подтвердил живой голос — метим этого кандидата и делаем активным.
                for p in self.working:
                    if p["name"] == saved.name:
                        p["discord_ok"] = True        # человек подтвердил живой голос
                        p["voice_confirmed"] = True
                        confirmed = p
                        break
                self.strategy_name = saved.name
                self.working = ([confirmed] +
                                [w for w in self.working if w["name"] != saved.name])
                self._save()
                _log(f"guided: ПОДТВЕРЖДЁН голос на «{saved.name}»")
                break

        if confirmed:
            # winws уже крутит подтверждённого кандидата — не перезапускаем, только
            # доводим состояние до «включено» и поднимаем мониторы/DoH.
            self.enabled = True
            self._start_monitors()
            self._start_doh_async()
            self._push("onExternalState", self._state())
        else:
            # Никого не подтвердили — гасим движок, но пул сохранён: пользователь может
            # запустить любую из стратегий вручную (кнопкой «Сменить стратегию»).
            try:
                self.engine.stop()
            except Exception:  # noqa: BLE001
                pass

        self._searching = False
        self._push("onVoiceConfirmDone", {
            "confirmed": bool(confirmed),
            "name": confirmed["name"] if confirmed else "",
            "working": self._state()["working"],
        })

    # ---- внутреннее: поиск ----
    def _run_search(self) -> None:
        # На время поиска гасим мониторы/обход.
        self._stop_monitors()
        counter = {"i": 0}

        def on_progress(i, total, strat):
            counter["i"] = i
            self._push("onSearchProgress", i, total, strat.name)

        def on_result(sc: StrategyScore):
            item = _score_to_item(sc)
            i = counter["i"]
            total = len(load_strategies())
            self._push("onSearchResult", i, total, sc.strategy.name,
                       {"discord": item["discord"], "youtube": item["youtube"]})
            # Показываем стратегию, если она строго рабочая ИЛИ реально открывает
            # Discord по сайтам — не прячем от юзера кандидата вроде ALT9 только из-за
            # отрицательного (косвенного) UDP-замера голоса.
            if sc.working or item["discord_sites_ok"]:
                self._push("onSearchFound", item)

        try:
            results = search(
                engine=self.engine,
                on_progress=on_progress,
                on_result=on_result,
                cancel=self._cancel,
            )
        except Exception as e:  # noqa: BLE001
            self._push("onError", f"Ошибка поиска: {e}")
            results = []

        items = [_score_to_item(r) for r in results]
        # «Предлагаемые» = строго рабочие (с живым голосом) ЛИБО те, где Discord открыт
        # по сайтам. Второе — чтобы не прятать стратегию, которую юзер потом включает
        # руками (кейс ALT9): наш UDP-замер голоса косвенный и может ошибиться в минус.
        offerable = [it for it in items if _is_offerable(it)]
        self.working = offerable
        # Авто-включаем только строго проверенную лучшую (голос подтверждён); если такой
        # нет — не навязываем, показываем список, юзер выберет (напр. тот же ALT9).
        working = [it for it in offerable if it["working"]]
        if working:
            self.strategy_name = working[0]["name"]
            self._save()
            self.enable()
        self._searching = False
        self._push("onSearchDone", offerable)

    # ---- мониторы (голос по UDP + доступность сервисов по TCP/TLS) ----
    def _start_monitors(self) -> None:
        if not self.cfg.get("monitor", True):
            return
        # STUN-монитор голоса запускаем ТОЛЬКО когда точная проверка голоса выключена:
        # его сигнал (пинг Google STUN) ненадёжен и на части сетей STUN мёртв вовсе —
        # тогда он ложно «роняет» и переключает даже стратегию, где голос реально живой
        # (в т.ч. подтверждённую человеком). С voice_confirm доверяем человеку + watchdog.
        if not self.cfg.get("voice_confirm", False):
            self.monitor.start()
        self.watchdog.start()
        # Пассивный SNIFF-детектор голоса (эксперим.). Работает и вместе с voice_confirm:
        # там STUN-монитор выключен, а этот видит реальный медиапоток. Best-effort.
        if self.cfg.get("voice_watch", False):
            self._start_voicewatch()

    def _start_voicewatch(self) -> None:
        if self._voicewatch is not None:
            return
        try:
            from .voicewatch import VoiceWatch
            self._voicewatch = VoiceWatch(on_dead=self._on_voice_dead, log=_log)
            self._voicewatch.start()
        except Exception as e:  # noqa: BLE001
            _log(f"voicewatch: не поднять (ок): {e}")
            self._voicewatch = None

    def _stop_monitors(self) -> None:
        self.monitor.stop()
        self.watchdog.stop()
        if self._voicewatch is not None:
            try:
                self._voicewatch.stop()
            except Exception:  # noqa: BLE001
                pass
            self._voicewatch = None

    def _on_voice_dead(self, reason: str) -> None:
        # Детектор голоса увидел односторонний/мёртвый поток. Сообщаем UI (с подсказкой
        # про регион — часть таких смертей это RTC-сервер, а не стратегия) и запускаем
        # тот же авто-ремонт, что и STUN-всплеск/watchdog (общий cooldown/счётчик).
        self._push("onVoiceDead", {"reason": reason})
        self._trigger_recovery(f"voicewatch: {reason}")

    def _start_doh_async(self) -> None:
        """Поднять DoH в фоне (смена DNS через PowerShell занимает ~1с — не тормозим UI)."""
        if not self.cfg.get("doh", False):
            return
        def go() -> None:
            try:
                ok = self.doh.start()
                self._push("onDohState", bool(ok))
                if not ok:
                    _log("DoH не удалось включить (см. выше)")
            except Exception as e:  # noqa: BLE001
                _log(f"doh start error: {e}")
                self._push("onDohState", False)
        threading.Thread(target=go, daemon=True).start()

    def _stop_doh(self) -> None:
        try:
            self.doh.stop()
        except Exception as e:  # noqa: BLE001
            _log(f"doh stop error: {e}")

    def _on_voice_update(self, rtt) -> None:
        self._push("onVoiceUpdate", rtt)

    def _on_voice_spike(self) -> None:
        # Пинг голосового скакнул / потеря пакетов — уведомляем UI и восстанавливаем.
        self._push("onVoiceSpike")
        self._trigger_recovery("voice spike")

    def _on_watchdog_degraded(self, service: str, status: str) -> None:
        # Сервис (Discord/YouTube) устойчиво не открывается по TCP/TLS — тот же авто-ремонт.
        self._push("onServiceDegraded", {"service": service, "status": status})
        self._trigger_recovery(f"watchdog: {service} {status}")

    def _trigger_recovery(self, reason: str) -> None:
        """Единая точка авто-восстановления для голосового монитора и watchdog:
        общий cooldown и счётчик попыток, чтобы источники не били одновременно."""
        if not (self.enabled and self.cfg.get("monitor", True)):
            _log(f"{reason}, но восстановление off (enabled/monitor)")
            return
        now = time.monotonic()
        if now < self._recovery_paused_until:
            return   # только что перебрали весь пул — держим паузу, не дребезжим
        if self._recovering or (now - self._last_recovery) < self.recovery_cooldown:
            return
        # Если проблем давно не было — считаем путь здоровым, сбрасываем счётчик и
        # список опробованных (следующая серия начнётся с чистого перебора).
        if now - self._last_recovery > self.recover_reset_after:
            self._recover_count = 0
            self._recover_tried = set()
        self._recovering = True
        self._last_recovery = now
        self._recover_count += 1
        _log(f"{reason} -> recovery attempt #{self._recover_count}")
        threading.Thread(target=self._recover, daemon=True).start()

    def _recover(self) -> None:
        """Эскалация восстановления голоса:
        1-2 попытки — перезапуск текущей стратегии (аналог «перезайти в канал»);
        дальше — переключение на следующую рабочую стратегию (текущую душит ТСПУ)."""
        try:
            if self._recover_count <= self.restart_before_switch:
                strat = self._find_strategy(self.strategy_name) if self.strategy_name else None
                if strat:
                    _log(f"recovery: перезапуск текущей «{self.strategy_name}»")
                    self._push("onRecovering")
                    self.engine.start(strat)
            else:
                self._switch_to_next_working()
        except EngineError as e:
            _log(f"recovery error: {e}")
            self._push("onError", str(e))
        finally:
            self._recovering = False

    def _switch_to_next_working(self) -> None:
        """Переключиться на следующую Discord-способную стратегию — ПО КРУГУ и по ВСЕМУ
        пулу, включая встроенные (ALT9, FAKE TLS AUTO ALT3 и т.п.).

        Раньше брали «первую с discord_ok, кроме текущей» — а discord_ok=True только у
        подтверждённых человеком, поэтому восстановление вечно билось между двумя
        сгенерированными (#13↔#11) и НЕ добиралось до встроенной FAKE TLS AUTO ALT3,
        которая реально держала голос. Теперь идём циклически (_pick_switch_candidate,
        широкий _is_discord_capable) и запоминаем опробованные: перебрав весь пул без
        успеха, сообщаем юзеру (проблема, похоже, на стороне RTC-сервера — сменить регион)
        и держим паузу, чтобы не молотить бесконечно."""
        caps = [w.get("name") for w in self.working
                if w.get("name") and _is_discord_capable(w)]
        nxt = _pick_switch_candidate(self.working, self.strategy_name)
        if not nxt:
            strat = self._find_strategy(self.strategy_name) if self.strategy_name else None
            if strat:
                _log("recovery: нет альтернатив с живым Discord — перезапуск текущей")
                self._push("onRecovering")
                self.engine.start(strat)
            return
        strat = self._find_strategy(nxt)
        if not strat:
            return
        _log(f"recovery: ПЕРЕКЛЮЧЕНИЕ «{self.strategy_name}» -> «{nxt}» (Discord-способная)")
        self._push("onRecovering")
        self.engine.start(strat)
        if self.strategy_name:
            self._recover_tried.add(self.strategy_name)
        self._recover_tried.add(nxt)
        self.strategy_name = nxt
        # Перебрали весь пул Discord-способных и голос так и не поднялся — это уже не
        # стратегия, а путь/сервер. Сообщаем и берём паузу (антидребезг).
        if caps and self._recover_tried.issuperset(caps):
            _log("recovery: перебран весь пул, голос не держится — пауза + подсказка про регион")
            self._push("onRecoveryExhausted")
            self._recover_tried = set()
            self._recovery_paused_until = time.monotonic() + self.recovery_exhaust_pause
        self._save()
        self._push("onExternalState", self._state())

    def manual_voice_switch(self) -> dict:
        """Ручное переключение по кнопке «Голос лагает — сменить стратегию».

        Надёжный автодетект смерти именно Discord-голоса без залогина невозможен
        (нет IP RTC-сервера/SSRC; STUN до Google ≠ голос Discord). Поэтому источник
        правды — уши человека: один клик переключает на следующую Discord-способную
        стратегию (по кругу), не заставляя заново проходить весь подбор.

        Возвращает {'switched': bool, 'name': str, 'reason': str}.
        """
        # Берём полный список (свои + встроенные), как его видит UI.
        working = self._state()["working"]
        nxt = _pick_switch_candidate(working, self.strategy_name)
        if not nxt:
            _log("manual switch: нет других Discord-способных стратегий")
            return {"switched": False, "name": "", "reason": "no_candidates"}
        strat = self._find_strategy(nxt)
        if not strat:
            return {"switched": False, "name": "", "reason": "not_found"}
        _log(f"MANUAL SWITCH: «{self.strategy_name}» -> «{nxt}»")
        try:
            self.engine.start(strat)
        except EngineError as e:
            self._push("onError", str(e))
            return {"switched": False, "name": "", "reason": "engine"}
        self.strategy_name = nxt
        self.enabled = True
        self._reset_recovery_state(grace=20.0)  # ручной выбор — не сбивать его авто-ремонтом
        self._start_monitors()
        if self.tray:
            self.tray.set_active(True)
        self._save()
        self._push("onExternalState", self._state())
        return {"switched": True, "name": nxt, "reason": ""}

    def _reset_recovery_state(self, grace: float = 0.0) -> None:
        """Сброс авто-восстановления (при ручном выборе стратегии). grace — короткая
        фора, чтобы залётное «голос мёртв» от ПРЕДЫДУЩЕЙ стратегии сразу не сбило только
        что выбранную."""
        self._recover_tried = set()
        self._recover_count = 0
        self._recovery_paused_until = time.monotonic() + grace if grace else 0.0


_SINGLE_INSTANCE_HANDLE = None


_SHOW_EVENT_NAME = "Local\\FreeConnect_ShowWindow_v1"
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


_RTSS_PROFILE = """[OSD]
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
        pf86 = os.environ.get("ProgramFiles(x86)") or r"C:\Program Files (x86)"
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


def _release_single_instance() -> None:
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


def _boot_recovery_watchdog(api) -> None:
    """Сторож старта: если интерфейс не подтвердил загрузку (JS не прислал boot_ok —
    например, WebView2 упал) — перезагружаем страницу, а если не помогло —
    перезапускаем приложение (новый процесс, текущий выходит и освобождает мьютекс)."""
    try:
        time.sleep(12)
        if getattr(api, "_boot_ok", False):
            return
        _log("boot recovery: интерфейс не подтвердил загрузку за 12с — перезагружаю страницу")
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
            pass
    except Exception as e:  # noqa: BLE001
        _log(f"boot recovery error: {e}")


def _recenter_window() -> None:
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
        _log(f"recenter: hwnd={hwnd} окно {w}x{h} -> ({x},{y}) ok={bool(res)} err={ctypes.GetLastError()}")
    except Exception as e:  # noqa: BLE001
        _log(f"recenter failed: {e}")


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


def _acquire_single_instance() -> bool:
    """True — мы единственная копия; False — уже запущена другая (надо выйти).

    Ручка мьютекса держится в глобале, чтобы жила всё время работы процесса
    (иначе GC закроет её и защита пропадёт). Нужна и сама по себе (winws/WinDivert
    не терпят второй копии), и при автообновлении: установщик и трамплин из старой
    версии могут одновременно попытаться открыть приложение — второй запуск тихо выйдет.
    """
    global _SINGLE_INSTANCE_HANDLE
    try:
        import ctypes
        ERROR_ALREADY_EXISTS = 183
        h = ctypes.windll.kernel32.CreateMutexW(None, False, "Global\\FreeConnect_SingleInstance_v1")
        if not h:
            return True  # не смогли создать мьютекс — не блокируем запуск
        if ctypes.windll.kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
            return False
        _SINGLE_INSTANCE_HANDLE = h
        return True
    except Exception:
        return True  # на всякий случай не мешаем запуску


def run(argv: list[str] | None = None) -> None:
    args = argv if argv is not None else sys.argv[1:]

    # Одна копия на систему. При автообновлении старая версия уже вышла (мьютекс
    # освобождён), поэтому новая копия спокойно стартует; лишний параллельный запуск
    # (установщик + трамплин) — тихо завершится, без второго окна.
    global _RUN_T0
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

    paths.ensure_dirs()
    # НЕ затираем прошлый лог: сохраняем его в debug.prev.log. Иначе перезапуск (в т.ч.
    # авто-восстановление/переоткрытие после апдейта) стирал улики предыдущей сессии —
    # именно из-за этого баги «после обновления» приходилось диагностировать вслепую.
    try:
        cur = paths.LOG_DIR / "debug.log"
        if cur.exists():
            prev = paths.LOG_DIR / "debug.prev.log"
            try:
                prev.unlink()
            except FileNotFoundError:
                pass
            cur.replace(prev)
    except Exception:
        pass
    _log(f"=== run start (v{__version__}, args={args}) ===")
    _provision_runtime()  # первый запуск .exe: развернуть рантайм в ASCII-путь
    _ensure_game()        # игровой фильтр: STUN-фейк + список ipset (как в zapret)
    _ensure_steam()       # Steam/Dota: исключить Valve/Akamai из обхода
    _sanitize_lists()     # снять BOM со списков (иначе winws не грузит ipset)
    _ensure_rtss_exclusion()  # RTSS/Afterburner хукает WebView2 и роняет его — исключаем

    # Страховка: без WebView2 Runtime окно не создастся. Проверяем/ставим ДО окна.
    try:
        from . import webview2
        if not webview2.is_installed():
            _log("WebView2 отсутствует — пробую установить")
            if not webview2.ensure(_log):
                _log("WebView2 поставить не удалось — показываю сообщение и выходю")
                webview2.show_missing_message()
                return
            _log("WebView2 установлен")
    except Exception as e:  # noqa: BLE001
        _log(f"WebView2 check error: {e}")
    api = Api()
    api._migrate_zapret2()   # почистить список стратегий после перехода на zapret2
    # Флаги (по умолчанию — максимально стабильная конфигурация):
    #  трей (pystray) и своя рамка (frameless) ОТКЛЮЧЕНЫ — они вызывали зависания
    #  инициализации WebView2. Включаются явными флагами для отладки.
    # Баг зависания (рекурсия pywebview по нативному окну) исправлен — трей и своя
    # рамка снова включены по умолчанию. Отключить при отладке: --no-tray / --no-frameless.
    api.tray_enabled = "--no-tray" not in args
    api.frameless = "--no-frameless" not in args
    minimized = api.tray_enabled and (("--tray" in args) or ("--minimized" in args))
    api.autostart_mode = minimized
    index = _ui_dir() / "index.html"

    # Аварийный режим: отключить аппаратное ускорение WebView2 (флаг --safe).
    if "--safe" in args:
        os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = "--disable-gpu"
        _log("safe mode: --disable-gpu")

    geo = _centered_geometry()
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
    threading.Thread(target=_boot_recovery_watchdog, args=(api,), daemon=True,
                     name="boot-recovery").start()
    if api.tray_enabled:
        try:
            window.events.closing += api.on_closing
        except Exception as e:  # noqa: BLE001
            _log(f"closing subscribe failed: {e}")
    _log("webview.start")
    # Простой запуск (как в стабильной версии): без своей папки данных WebView2 —
    # постоянная папка вызывала зависание init (блокировка от прошлого запуска).
    # Колбэк готовности передаём ВСЕГДА — чтобы в лог попадала метка «GUI READY»
    # (диагностика: поднялся ли вообще WebView2-мост).
    _recover_doh_dns()           # вернуть DNS, если прошлый запуск оставил DoH-адрес
    try:
        _secure_secret_files()   # config.json/custom_strategies.json — только для своих
    except Exception as e:  # noqa: BLE001
        _log(f"acl: {e}")
    api._start_engine_watch()    # следить, что winws жив, пока обход «включён»
    webview.start(api.on_gui_ready)
    _log("=== webview.start returned (exit) ===")
    # Страховка на любой путь выхода (в т.ч. закрытие окна без трея): не осиротить
    # VPN-туннель — снять TUN и маршруты sing-box.
    try:
        api._stop_engine_watch()
        api.singbox.stop()
        api.tgproxy.stop()
        api.engine.stop()   # winws не должен остаться сиротой ни на одном пути выхода
    except Exception:
        pass


if __name__ == "__main__":
    try:
        run()
    except Exception as e:  # noqa: BLE001
        import traceback
        _log("FATAL: " + repr(e) + "\n" + traceback.format_exc())
        raise
