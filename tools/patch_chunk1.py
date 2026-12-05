# -*- coding: utf-8 -*-
"""Куск 1: сторож winws, защита секретов, честное состояние, остановка на выходе.

Правки:
  1. app.py — модульные хелперы `_sanitized_config` и `_secure_secret_files`;
  2. Api — сторож движка `_start_engine_watch` / `_stop_engine_watch`;
  3. collect_logs — в архив кладём конфиг БЕЗ секретов;
  4. run() — запускаем сторожа и гарантированно гасим winws на выходе.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "freeconnect" / "app.py"
text = APP.read_text(encoding="utf-8")
changed: list[str] = []

# ---------------------------------------------------------------- 1. хелперы
ANCHOR_HELPERS = "def _sanitize_lists("
HELPERS = '''def _sanitized_config(cfg: dict) -> str:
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
    """Закрывает config.json и custom_strategies.json от ДРУГИХ пользователей ПК.

    По умолчанию C:\\FreeConnect наследует ACL корня диска: любой локальный
    пользователь может прочитать vpn_config (ключи серверов), vpn_sub_url (токен)
    и tg_secret. Оставляем доступ только Administrators, SYSTEM и текущему
    пользователю (чтобы приложение работало и без админа).
    """
    from .engine import is_admin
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
                "/grant:r", "*S-1-5-32-544:F",   # BUILTIN\\Administrators (SID, не зависит от языка)
                "*S-1-5-18:F"]                    # NT AUTHORITY\\SYSTEM
        if user:
            args.append(f"{user}:F")
        try:
            subprocess.run(args, capture_output=True, timeout=15,
                           creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0)
        except Exception as e:  # noqa: BLE001
            _log(f"acl: не удалось защитить {Path(path).name}: {e}")


def _sanitize_lists('''
if ANCHOR_HELPERS in text and "def _secured_secret_files" not in text and "_secure_secret_files" not in text:
    text = text.replace(ANCHOR_HELPERS, HELPERS, 1)
    changed.append("хелперы _sanitized_config/_secure_secret_files")

# ---------------------------------------------------------------- 2. сторож движка
ANCHOR_WATCH = "    def pick_strategy(self, name: str) -> dict:"
WATCH = '''    def _start_engine_watch(self) -> None:
        """Сторож winws: если обход «включён», а процесса нет — поднимаем и честно
        сообщаем состояние.

        Раньше никто не смотрел на процесс: winws мог умереть (конфликт WinDivert,
        чужая программа, сбой драйвера), а приложение продолжало показывать
        «включено» — человек оставался без обхода и без объяснения.
        """
        th = getattr(self, "_engine_watch_thread", None)
        if th is not None and th.is_alive():
            return
        self._engine_watch_stop = threading.Event()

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

    def pick_strategy(self, name: str) -> dict:'''
if ANCHOR_WATCH in text and "_start_engine_watch" not in text:
    text = text.replace(ANCHOR_WATCH, WATCH, 1)
    changed.append("Api._start_engine_watch/_stop_engine_watch")

# ---------------------------------------------------------------- 3. collect_logs без секретов
OLD_FILES = '''                paths.RUNTIME_DIR / "singbox.json",  # какой именно конфиг подняли
                paths.CONFIG_PATH,
            ]'''
NEW_FILES = '''                paths.RUNTIME_DIR / "singbox.json",  # какой именно конфиг подняли
            ]'''
if OLD_FILES in text:
    text = text.replace(OLD_FILES, NEW_FILES, 1)
    changed.append("collect_logs: config.json больше не копируется как есть")

OLD_WRITE = '''                z.writestr("info.txt", "\\n".join(info))'''
NEW_WRITE = '''                z.writestr("info.txt", "\\n".join(info))
                # конфиг — БЕЗ секретов (токен подписки, ключи серверов, tg_secret)
                z.writestr("config.json", _sanitized_config(self.cfg))'''
if OLD_WRITE in text:
    text = text.replace(OLD_WRITE, NEW_WRITE, 1)
    changed.append("collect_logs: в архив кладётся обеззараженный config.json")

# ---------------------------------------------------------------- 4. запуск сторожа и выход
OLD_START = '''    webview.start(api.on_gui_ready)'''
NEW_START = '''    try:
        _secure_secret_files()   # config.json/custom_strategies.json — только для своих
    except Exception as e:  # noqa: BLE001
        _log(f"acl: {e}")
    api._start_engine_watch()    # следить, что winws жив, пока обход «включён»
    webview.start(api.on_gui_ready)'''
if OLD_START in text and "api._start_engine_watch()" not in text:
    text = text.replace(OLD_START, NEW_START, 1)
    changed.append("run(): защита ACL + запуск сторожа")

OLD_EXIT = '''    try:
        api.singbox.stop()
        api.tgproxy.stop()
    except Exception:
        pass'''
NEW_EXIT = '''    try:
        api._stop_engine_watch()
        api.singbox.stop()
        api.tgproxy.stop()
        api.engine.stop()   # winws не должен остаться сиротой ни на одном пути выхода
    except Exception:
        pass'''
if OLD_EXIT in text:
    text = text.replace(OLD_EXIT, NEW_EXIT, 1)
    changed.append("выход: гасим сторожа и winws")

# в _tray_quit тоже остановить сторожа
OLD_QUIT = '''        self._really_quit = True
        try:
            self.hide_to_tray()'''
NEW_QUIT = '''        self._really_quit = True
        self._stop_engine_watch()
        try:
            self.hide_to_tray()'''
if OLD_QUIT in text:
    text = text.replace(OLD_QUIT, NEW_QUIT, 1)
    changed.append("_tray_quit: остановка сторожа")

APP.write_text(text, encoding="utf-8", newline="")
print("изменено:")
for c in changed:
    print("  -", c)
if not changed:
    print("  (ничего — якоря не найдены)")
