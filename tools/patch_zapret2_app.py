# -*- coding: utf-8 -*-
"""app.py + config.py: настройка YouTube WS, защита от старого автообновления."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# ---------------------------------------------------------------- config.py
c = ROOT / "freeconnect" / "config.py"
ct = c.read_text(encoding="utf-8")
OLD_CFG = '    "fake_game_udp": "",    # --dpi-desync-fake-unknown-udp в игровой секции'
NEW_CFG = OLD_CFG + '''
    # YouTube WS (zapret 2.0.0): отдельный профиль wssize для googlevideo —
    # помогает прогрузке видео. Режимы: disabled / ws-disorder / ws-disorder2 / ws-fake
    "youtube_ws": "ws-disorder",'''
if '"youtube_ws"' not in ct and OLD_CFG in ct:
    c.write_text(ct.replace(OLD_CFG, NEW_CFG, 1), encoding="utf-8", newline="")
    print("config.py: youtube_ws добавлен")
else:
    print("config.py: youtube_ws уже есть или якорь не найден")

# ---------------------------------------------------------------- app.py
a = ROOT / "freeconnect" / "app.py"
t = a.read_text(encoding="utf-8")

# 1) get_settings
OLD_SET = '''            "steam_passthrough": self.cfg.get("steam_passthrough", True),'''
NEW_SET = '''            "steam_passthrough": self.cfg.get("steam_passthrough", True),
            "youtube_ws": self.cfg.get("youtube_ws", "ws-disorder"),'''
if '"youtube_ws"' not in t and OLD_SET in t:
    t = t.replace(OLD_SET, NEW_SET, 1)
    print("app.py: youtube_ws в get_settings")

# 2) API set_youtube_ws — перед set_setting
ANCHOR = "    def set_setting(self, key: str, value) -> dict:"
API = '''    def set_youtube_ws(self, mode: str = "ws-disorder") -> dict:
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

    def set_setting(self, key: str, value) -> dict:'''
if "def set_youtube_ws(self)" not in t and ANCHOR in t:
    t = t.replace(ANCHOR, API, 1)
    print("app.py: API set_youtube_ws")

# 3) отключаем автообновление стратегий для формата zapret2
OLD_BG = '''    def _bg_update_strategies(self) -> None:
        try:
            from . import strategy_update
            n, err = strategy_update.maybe_update()'''
NEW_BG = '''    def _bg_update_strategies(self) -> None:
        try:
            from . import strategy_update
            # Стратегии формата zapret 2.0.0 (winws2) парсер 1.10.4 не понимает:
            # пока нет поддержки нового формата — автообновление пропускаем.
            try:
                import json as _json
                _fmt = _json.loads(paths.STRATEGIES_JSON.read_text(encoding="utf-8")).get("format")
            except Exception:  # noqa: BLE001
                _fmt = ""
            if _fmt == "zapret2":
                _log("strategy update: пропуск (стратегии zapret2)")
                return
            n, err = strategy_update.maybe_update()'''
if OLD_BG in t:
    t = t.replace(OLD_BG, NEW_BG, 1)
    print("app.py: автообновление стратегий отключено для zapret2")
else:
    print("ВНИМАНИЕ: _bg_update_strategies не найден")

# 4) _ensure_game: лог без «STUN-фейк» (фейк теперь выбирается вручную)
OLD_LOG = '''        st = game.ensure_all(_bundle_base() / "data", _log)
        if st.get("fake_stun") and st.get("ipset_ready"):
            _log("game filter готов: STUN-фейк + ipset")'''
NEW_LOG = '''        st = game.ensure_all(_bundle_base() / "data", _log)
        if st.get("ipset_ready"):
            _log(f"game filter готов: ipset {st.get('entries')} подсетей")'''
if OLD_LOG in t:
    t = t.replace(OLD_LOG, NEW_LOG, 1)
    print("app.py: лог game filter обновлён")
else:
    print("app.py: лог game filter не найден (проверь вручную)")

a.write_text(t, encoding="utf-8", newline="")
