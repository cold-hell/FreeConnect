# -*- coding: utf-8 -*-
"""Подключение игрового фильтра к 0.5.0 + быстрый выход из трея.

Что делаем:
  * app.py: на старте вызываем game.ensure_all (STUN-фейк + ipset) и запускаем
    фоновое обновление ipset; отдаём статус в настройки; добавляем API update_ipset;
  * config.py: game_filter включён по умолчанию (как Game Filter в zapret);
  * FreeConnect.spec: кладём data/ в сборку (там встроенный ipset);
  * выход из трея: winws гасим первым, остальное — с ограничением по времени,
    чтобы «Выход» не висел 15-20 секунд.
"""
from pathlib import Path

root = Path(__file__).resolve().parents[1]

# ---------------------------------------------------------------- app.py
p = root / "freeconnect" / "app.py"
t = p.read_text(encoding="utf-8")

# 1) вызов на старте — сразу после провайжининга рантайма
OLD_START = "    _provision_runtime()  # первый запуск .exe: развернуть рантайм в ASCII-путь\n"
NEW_START = OLD_START + (
    "    _ensure_game()        # игровой фильтр: STUN-фейк + список ipset (как в zapret)\n")
if "_ensure_game()" not in t:
    if OLD_START not in t:
        raise SystemExit("не найден вызов _provision_runtime()")
    t = t.replace(OLD_START, NEW_START, 1)

# 2) сама функция + фон обновления (рядом с другими модульными функциями)
ANCHOR = "def _sanitize_lists("
HELPERS = '''def _ensure_game() -> None:
    """Готовит игровой фильтр: STUN-пакет в ACTIVE_GAME_UDP.bin и непустой ipset.

    Без этого игровая секция стратегий либо не срабатывает (пустой ipset), либо
    не помогает (QUIC-фейк вместо STUN). Проверено на zapret: помогает именно STUN.
    """
    try:
        from . import game
        st = game.ensure_all(_bundle_base() / "data", _log)
        if st.get("fake_stun") and st.get("ipset_ready"):
            _log("game filter готов: STUN-фейк + ipset")
        import threading
        threading.Thread(target=lambda: game.update_ipset(log=_log), daemon=True).start()
    except Exception as e:  # noqa: BLE001
        _log(f"game filter setup failed: {e}")


def _sanitize_lists('''
if "def _ensure_game(" not in t:
    if ANCHOR not in t:
        raise SystemExit("не найден _sanitize_lists")
    t = t.replace(ANCHOR, HELPERS, 1)

# 3) статус в настройках
OLD_SET = '''            "game_filter": self.cfg.get("game_filter", False),'''
NEW_SET = '''            "game_filter": self.cfg.get("game_filter", False),
            "game_status": _game_status(),'''
if '"game_status"' not in t:
    if OLD_SET not in t:
        raise SystemExit("не найден game_filter в get_settings")
    t = t.replace(OLD_SET, NEW_SET, 1)

# 4) helper статуса
OLD_HELPER = "def _score_to_item("
NEW_HELPER = '''def _game_status() -> dict:
    """Состояние игрового фильтра для интерфейса."""
    try:
        from . import game
        return game.status()
    except Exception as e:  # noqa: BLE001
        return {"fake_stun": False, "entries": 0, "ipset_ready": False,
                "updated": "", "error": str(e)}


def _score_to_item('''
if "def _game_status(" not in t:
    if OLD_HELPER not in t:
        raise SystemExit("не найден _score_to_item")
    t = t.replace(OLD_HELPER, NEW_HELPER, 1)

# 5) API-метод «Обновить ipset»
OLD_API = "    def set_setting(self, key: str, value) -> dict:"
NEW_API = '''    def update_ipset(self) -> dict:
        """Кнопка «Обновить списки»: тянет свежий ipset из репозитория zapret."""
        try:
            from . import game
            res = game.update_ipset(log=_log, force=True)
        except Exception as e:  # noqa: BLE001
            res = {"changed": False, "entries": 0, "error": str(e), "skipped": False}
        return {"result": res, "settings": self.get_settings()}

    def set_setting(self, key: str, value) -> dict:'''
if "def update_ipset(self)" not in t:
    if OLD_API not in t:
        raise SystemExit("не найден set_setting")
    t = t.replace(OLD_API, NEW_API, 1)

# 6) быстрый выход из трея
OLD_QUIT = '''    def _tray_quit(self) -> None:
        self._really_quit = True
        try:
            self._stop_monitors()
            self._stop_doh()   # синхронно: вернуть DNS адаптера ДО выхода
            self.engine.stop()
            self.singbox.stop()  # снять TUN и маршруты VPN, не осиротить туннель
            self.tgproxy.stop()  # закрыть локальный прокси Telegram
        except Exception:
            pass
        if self.tray:
            self.tray.stop()
        try:
            (self._win or self._window()).destroy()
        except Exception:
            pass'''
NEW_QUIT = '''    def _tray_quit(self) -> None:
        """Выход из трея: сначала быстро гасим обход, остальное — с лимитом времени.

        Раньше здесь последовательно шли остановка мониторов, возврат DNS (DoH),
        sing-box и Telegram-прокси — в сумме это давало 15-20 секунд «зависания».
        Теперь winws убивается сразу (обход не остаётся сиротой), а остальное
        выполняется с общим лимитом, чтобы выход был мгновенным.
        """
        self._really_quit = True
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
            pass'''
if OLD_QUIT in t:
    t = t.replace(OLD_QUIT, NEW_QUIT, 1)
else:
    print("ВНИМАНИЕ: блок _tray_quit не найден — выход не менял")

p.write_text(t, encoding="utf-8", newline="")
print("app.py обновлён")

# ---------------------------------------------------------------- config.py
c = root / "freeconnect" / "config.py"
ct = c.read_text(encoding="utf-8")
old_cfg = '"game_filter": False,   # покрывать игровой трафик (порты 1024-65535) — для игр'
new_cfg = ('"game_filter": True,    # игровой фильтр: UDP 1024-65535 + ipset + STUN-фейк.\n'
           '                        # Включён по умолчанию — так же, как «Game Filter» в zapret,\n'
           '                        # иначе EU-серверы (FACEIT и любые европейские) не открываются')
if old_cfg in ct:
    c.write_text(ct.replace(old_cfg, new_cfg, 1), encoding="utf-8", newline="")
    print("config.py: game_filter = True")
else:
    print("ВНИМАНИЕ: строка game_filter в config.py не найдена")

# ---------------------------------------------------------------- spec
s = root / "FreeConnect.spec"
st = s.read_text(encoding="utf-8")
if "('data', 'data')" not in st:
    OLD_D = "datas = [\n    ('ui', 'ui'),\n"
    NEW_D = "datas = [\n    ('ui', 'ui'),\n    # встроенный ipset для игрового фильтра (как «Update IPSet List» в zapret)\n    ('data', 'data'),\n"
    if OLD_D in st:
        s.write_text(st.replace(OLD_D, NEW_D, 1), encoding="utf-8", newline="")
        print("spec: data/ добавлен в сборку")
    else:
        print("ВНИМАНИЕ: не нашёл datas в spec")
else:
    print("spec: data/ уже есть")
