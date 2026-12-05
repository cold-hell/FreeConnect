# -*- coding: utf-8 -*-
"""Подключение режима «Steam/Dota без обхода»: старт, API, настройка, UI."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
done: list[str] = []

# ---------------------------------------------------------------- config
cfg = ROOT / "freeconnect" / "config.py"
t = cfg.read_text(encoding="utf-8")
OLD_CFG = '    "fake_game_udp": "",    # --dpi-desync-fake-unknown-udp в игровой секции'
NEW_CFG = OLD_CFG + '''
    # Steam/Dota без обхода: трафик Valve и Akamai исключается из десинка,
    # иначе Dota теряет связь со Steam. FACEIT не затрагивается (Hetzner/Datacamp).
    "steam_passthrough": True,'''
if "steam_passthrough" not in t and OLD_CFG in t:
    t = t.replace(OLD_CFG, NEW_CFG, 1)
    done.append("config: steam_passthrough")
cfg.write_text(t, encoding="utf-8", newline="")

# ---------------------------------------------------------------- app.py: старт + API + настройка
app = ROOT / "freeconnect" / "app.py"
a = app.read_text(encoding="utf-8")

# 1) применяем на старте (рядом с игровым фильтром)
OLD_START = "    _ensure_game()        # игровой фильтр: STUN-фейк + список ipset (как в zapret)\n"
NEW_START = OLD_START + (
    "    _ensure_steam()       # Steam/Dota: исключить Valve/Akamai из обхода\n")
if "_ensure_steam()" not in a and OLD_START in a:
    a = a.replace(OLD_START, NEW_START, 1)
    done.append("старт: _ensure_steam()")

# 2) функция _ensure_steam рядом с _ensure_game
OLD_FN = "def _sanitize_lists("
NEW_FN = '''def _ensure_steam() -> None:
    """Приводит исключения Valve/Akamai в соответствие с настройкой."""
    try:
        from . import steam
        n = steam.ensure(log=_log)
        if n:
            _log(f"steam: режим «без обхода» применён ({n} диапазонов)")
    except Exception as e:  # noqa: BLE001
        _log(f"steam: не удалось применить исключения: {e}")


def _sanitize_lists('''
if "def _ensure_steam(" not in a and OLD_FN in a:
    a = a.replace(OLD_FN, NEW_FN, 1)
    done.append("функция _ensure_steam")

# 3) API + настройка
ANCHOR = "    def set_setting(self, key: str, value) -> dict:"
API = '''    def steam_set_enabled(self, enabled: bool = True) -> dict:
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

    def set_setting(self, key: str, value) -> dict:'''
if "def steam_set_enabled(self)" not in a and ANCHOR in a:
    a = a.replace(ANCHOR, API, 1)
    done.append("API steam_set_enabled")

# 4) отдаём состояние в настройки
OLD_SET = '''            "voice_watch": self.cfg.get("voice_watch", False),'''
NEW_SET = '''            "voice_watch": self.cfg.get("voice_watch", False),
            "steam_passthrough": self.cfg.get("steam_passthrough", True),'''
if '"steam_passthrough": self.cfg.get' not in a and OLD_SET in a:
    a = a.replace(OLD_SET, NEW_SET, 1)
    done.append("get_settings: steam_passthrough")

app.write_text(a, encoding="utf-8", newline="")

# ---------------------------------------------------------------- UI
html = ROOT / "ui" / "index.html"
h = html.read_text(encoding="utf-8")
ANCHOR_HTML = '''      <div class="settings-row">
        <div class="settings-label">Фейк игрового трафика'''
ROW = '''      <!-- Steam/Dota без обхода: Valve и Akamai исключаются из десинка.
           Иначе Dota теряет связь со Steam (SDR-релеи) и не грузит историю/гайды. -->
      <label class="toggle-row">
        <span>Steam и Dota без обхода<small class="toggle-sub">если Dota теряет связь со Steam или не грузит историю — оставь включённым; FACEIT это не затрагивает</small></span>
        <span class="switch"><input type="checkbox" id="optSteamPassthrough" checked><span class="slider"></span></span>
      </label>
'''
if "optSteamPassthrough" not in h and ANCHOR_HTML in h:
    h = h.replace(ANCHOR_HTML, ROW + ANCHOR_HTML, 1)
    done.append("UI: тумблер Steam/Dota")
html.write_text(h, encoding="utf-8", newline="")

# ---------------------------------------------------------------- JS
js = ROOT / "ui" / "app.js"
j = js.read_text(encoding="utf-8")

MOCK_ANCHOR = "  async sites_get(){"
MOCK_ADD = '''  async steam_set_enabled(v){ this._steam=!!v; return {...await this.get_settings(), ok:true}; },
'''
if "steam_set_enabled" not in j and MOCK_ANCHOR in j:
    j = j.replace(MOCK_ANCHOR, MOCK_ADD + MOCK_ANCHOR, 1)
    done.append("JS: мок API")

LOAD_ANCHOR = '''    if($("#optGameFilter")) $("#optGameFilter").checked=!!s.game_filter;'''
LOAD_ADD = LOAD_ANCHOR + '''
    if($("#optSteamPassthrough")) $("#optSteamPassthrough").checked=(s.steam_passthrough!==false);'''
if "optSteamPassthrough" not in j and LOAD_ANCHOR in j:
    j = j.replace(LOAD_ANCHOR, LOAD_ADD, 1)
    done.append("JS: загрузка состояния")

WIRE_ANCHOR = 'wireSetting("#optGameFilter","game_filter");'
WIRE_ADD = WIRE_ANCHOR + '''
// Steam/Dota без обхода: сохраняем и перезапускаем обход, чтобы список исключений
// перечитался winws.
if($("#optSteamPassthrough")) $("#optSteamPassthrough").onchange=async(e)=>{
  try{
    const r=await api().steam_set_enabled(e.target.checked);
    toast(e.target.checked ? "Steam и Dota выведены из обхода" : "Steam и Dota снова под обходом", "ok");
    if(r && r.steam_passthrough!==undefined) e.target.checked=!!r.steam_passthrough;
  }catch(err){ toast("Не удалось переключить режим Steam","warn"); }
};'''
if 'optSteamPassthrough").onchange' not in j and WIRE_ANCHOR in j:
    j = j.replace(WIRE_ANCHOR, WIRE_ADD, 1)
    done.append("JS: обработчик тумблера")

js.write_text(j, encoding="utf-8", newline="")

print("сделано:")
for item in done:
    print("  -", item)
