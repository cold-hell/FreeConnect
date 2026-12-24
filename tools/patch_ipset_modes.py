# -*- coding: utf-8 -*-
"""IPSet Filter modes (loaded / none / any) — как service.bat → IPSet Filter в zapret 2.0.0.

В upstream это реализовано через содержимое lists/ipset-all.txt:
  loaded — полный список; none — заглушка 203.0.113.113/32; any — пустой файл.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# ------------------------------------------------------------------ game.py
g = ROOT / "freeconnect" / "game.py"
t = g.read_text(encoding="utf-8")
changed = []

ANCHOR = '''def ipset_path() -> Path:
    return paths.LISTS_DIR / "ipset-all.txt"
'''
NEW = ANCHOR + '''

# Режимы IPSet-фильтра (service.bat → IPSet Filter):
#   loaded — проверять IP по списку ipset-all.txt (обычный режим);
#   none   — одна заглушка TEST-NET: ни один IP не попадает под фильтр;
#   any    — пустой файл: под фильтр попадает ЛЮБОЙ IP (может ломать сайты).
IPSET_MODES = ("loaded", "none", "any")
IPSET_NONE_LINE = "203.0.113.113/32"


def backup_path() -> Path:
    return paths.LISTS_DIR / "ipset-all.txt.backup"


def ipset_mode() -> str:
    try:
        from . import config
        m = str(config.load().get("ipset_mode") or "loaded")
    except Exception:  # noqa: BLE001
        m = "loaded"
    return m if m in IPSET_MODES else "loaded"


def _count_text(text: str) -> int:
    return sum(1 for line in text.splitlines()
               if line.strip() and not line.strip().startswith("#")
               and _valid(line.strip()))


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\\n")
    tmp.replace(path)


def apply_ipset_mode(mode: str | None = None, bundle_dir: Path | None = None, log=None) -> str:
    """Применяет режим IPSet-фильтра к lists/ipset-all.txt.

    Полный список всегда сохраняем в ipset-all.txt.backup — чтобы вернуться в loaded.
    """
    m = mode if mode in IPSET_MODES else ipset_mode()
    if m == "loaded":
        b = backup_path()
        try:
            if b.is_file():
                txt = b.read_text(encoding="utf-8", errors="replace")
                if _count_text(txt) >= MIN_ENTRIES:
                    _write_text(ipset_path(), txt)
                    return m
        except OSError:
            pass
        ensure_ipset(bundle_dir, log)
        return m

    # none / any: сначала сохраняем полный список, чтобы было что вернуть
    try:
        if backup_path().is_file():
            cur = backup_path().read_text(encoding="utf-8", errors="replace")
        else:
            cur = ""
    except OSError:
        cur = ""
    if _count_text(cur) < MIN_ENTRIES and count_entries() >= MIN_ENTRIES:
        try:
            backup_path().write_bytes(ipset_path().read_bytes())
        except OSError:
            pass
    if m == "none":
        _write_text(ipset_path(), IPSET_NONE_LINE + "\\n")
    else:
        _write_text(ipset_path(), "")
    if log:
        log(f"game: IPSet-фильтр -> {m}")
    return m
'''
if "def apply_ipset_mode(" not in t and ANCHOR in t:
    t = t.replace(ANCHOR, NEW, 1)
    changed.append("game.py: IPSET_MODES + apply_ipset_mode")

OLD_COUNT = '''def count_entries() -> int:
    try:
        text = ipset_path().read_text(encoding="utf-8", errors="replace")
    except OSError:
        return 0
    return sum(1 for line in text.splitlines()
               if line.strip() and not line.strip().startswith("#")
               and _valid(line.strip()))'''
NEW_COUNT = '''def count_entries() -> int:
    try:
        text = ipset_path().read_text(encoding="utf-8", errors="replace")
    except OSError:
        return 0
    return _count_text(text)'''
if OLD_COUNT in t:
    t = t.replace(OLD_COUNT, NEW_COUNT, 1)
    changed.append("game.py: count_entries -> _count_text")

OLD_WRITE_END = '''    tmp.write_text("\\n".join(header + entries) + "\\n", encoding="utf-8", newline="\\n")
    tmp.replace(p)'''
NEW_WRITE_END = '''    tmp.write_text("\\n".join(header + entries) + "\\n", encoding="utf-8", newline="\\n")
    tmp.replace(p)
    try:                       # эталон для режима loaded — держим в .backup
        backup_path().write_bytes(p.read_bytes())
    except OSError:
        pass'''
if OLD_WRITE_END in t:
    t = t.replace(OLD_WRITE_END, NEW_WRITE_END, 1)
    changed.append("game.py: _write_ipset пишет и .backup")

OLD_ENSURE = '''def ensure_ipset(bundle_dir: Path | None = None, log=None) -> int:
    """Если списка нет — кладём встроенный. Возвращает число подсетей."""
    if count_entries() >= MIN_ENTRIES:
        return count_entries()'''
NEW_ENSURE = '''def ensure_ipset(bundle_dir: Path | None = None, log=None) -> int:
    """Если списка нет — кладём встроенный. Возвращает число подсетей."""
    if ipset_mode() != "loaded":
        return count_entries()        # none/any: список намеренно «пустой»
    if count_entries() >= MIN_ENTRIES:
        return count_entries()'''
if OLD_ENSURE in t:
    t = t.replace(OLD_ENSURE, NEW_ENSURE, 1)
    changed.append("game.py: ensure_ipset уважает режим")

OLD_UPD = '''    if not force:
        age_h = (time.time() - last_check()) / 3600.0'''
NEW_UPD = '''    if ipset_mode() != "loaded":
        return {"skipped": True, "changed": False, "entries": count_entries(),
                "error": ""}
    if not force:
        age_h = (time.time() - last_check()) / 3600.0'''
if OLD_UPD in t:
    t = t.replace(OLD_UPD, NEW_UPD, 1)
    changed.append("game.py: update_ipset уважает режим")

OLD_STATUS = '''        "entries": count_entries(),
        "ipset_ready": count_entries() >= MIN_ENTRIES,'''
NEW_STATUS = '''        "entries": count_entries(),
        "ipset_ready": count_entries() >= MIN_ENTRIES,
        "ipset_mode": ipset_mode(),'''
if OLD_STATUS in t:
    t = t.replace(OLD_STATUS, NEW_STATUS, 1)
    changed.append("game.py: status -> ipset_mode")

OLD_ALL = '''    ensure_ipset(bundle_dir, log)
    st = status()
    if log:
        log(f"game: ipset={st['entries']} подсетей")
    return st'''
NEW_ALL = '''    if ipset_mode() == "loaded":
        ensure_ipset(bundle_dir, log)
    else:
        apply_ipset_mode(None, bundle_dir, log)
    st = status()
    if log:
        log(f"game: ipset={st['entries']} подсетей, режим={st.get('ipset_mode')}")
    return st'''
if OLD_ALL in t:
    t = t.replace(OLD_ALL, NEW_ALL, 1)
    changed.append("game.py: ensure_all применяет режим")

g.write_text(t, encoding="utf-8", newline="")

# ------------------------------------------------------------------ config.py
c = ROOT / "freeconnect" / "config.py"
ct = c.read_text(encoding="utf-8")
if '"ipset_mode"' not in ct:
    OLD = '    "game_filter": False,'
    NEWC = OLD + '''
    # IPSet-фильтр (zapret 2.0.0): loaded — по списку; none — не трогать IP;
    # any — обходить все IP (может ломать сайты, включать временно)
    "ipset_mode": "loaded",'''
    if OLD in ct:
        ct = ct.replace(OLD, NEWC, 1)
        c.write_text(ct, encoding="utf-8", newline="")
        changed.append("config.py: ipset_mode")
    else:
        print("ВНИМАНИЕ: якорь game_filter в config.py не найден")

# ------------------------------------------------------------------ app.py
a = ROOT / "freeconnect" / "app.py"
at = a.read_text(encoding="utf-8")

OLD_GS = '            "game_filter": self.cfg.get("game_filter", False),'
NEW_GS = OLD_GS + '''
            "ipset_mode": self.cfg.get("ipset_mode", "loaded"),'''
if '"ipset_mode"' not in at and OLD_GS in at:
    at = at.replace(OLD_GS, NEW_GS, 1)
    changed.append("app.py: get_settings -> ipset_mode")

API_ANCHOR = "    def set_youtube_ws(self, mode: str = \"ws-disorder\") -> dict:"
API = '''    def set_ipset_mode(self, mode: str = "loaded") -> dict:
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

    def set_youtube_ws(self, mode: str = "ws-disorder") -> dict:'''
if "def set_ipset_mode(self)" not in at and API_ANCHOR in at:
    at = at.replace(API_ANCHOR, API, 1)
    changed.append("app.py: API set_ipset_mode")

a.write_text(at, encoding="utf-8", newline="")

# ------------------------------------------------------------------ UI
html = ROOT / "ui" / "index.html"
h = html.read_text(encoding="utf-8")
ROW_ANCHOR = '''        <!-- Замена активных фейков: аналог пункта «Replace active fakes» в zapret 1.10.4.'''
ROW = '''        <!-- IPSet-фильтр (zapret 2.0.0): loaded / none / any — как service.bat → IPSet Filter.
             none помогает, если игры/приложения ломаются с игровым фильтром;
             any — «обход всех IP» (временно, может ломать сайты). -->
        <div class="settings-row">
          <div class="settings-label">IPSet-фильтр
            <small>loaded — по списку; none — не трогать IP (если игры ломаются); any — все IP (временно)</small>
          </div>
          <select class="select" id="selIpsetMode">
            <option value="loaded">loaded</option>
            <option value="none">none</option>
            <option value="any">any</option>
          </select>
        </div>
''' + ROW_ANCHOR
if "selIpsetMode" not in h and ROW_ANCHOR in h:
    h = h.replace(ROW_ANCHOR, ROW, 1)
    html.write_text(h, encoding="utf-8", newline="")
    changed.append("index.html: выбор IPSet-режима")

js = ROOT / "ui" / "app.js"
j = js.read_text(encoding="utf-8")
LOAD_ANCHOR = '      if($("#selYoutubeWs")) $("#selYoutubeWs").value=s.youtube_ws||"ws-disorder";'
if "selIpsetMode" not in j and LOAD_ANCHOR in j:
    j = j.replace(LOAD_ANCHOR, LOAD_ANCHOR + '\n      if($("#selIpsetMode")) $("#selIpsetMode").value=s.ipset_mode||"loaded";', 1)
    changed.append("app.js: загрузка ipset_mode")

HANDLER_ANCHOR = '  if($("#selYoutubeWs")) $("#selYoutubeWs").onchange=async(e)=>{'
HANDLER = '''  if($("#selIpsetMode")) $("#selIpsetMode").onchange=async(e)=>{
    try{
      const r=await api().set_ipset_mode(e.target.value);
      if(r && r.ok===false){ toast(r.error||"Не удалось переключить IPSet","warn"); }
      else { toast("IPSet-фильтр: "+e.target.value, "ok"); }
    }catch(err){ toast("Не удалось переключить IPSet","warn"); }
  };
''' + HANDLER_ANCHOR
if 'selIpsetMode").onchange' not in j and HANDLER_ANCHOR in j:
    j = j.replace(HANDLER_ANCHOR, HANDLER, 1)
    changed.append("app.js: обработчик ipset_mode")

MOCK = "  async set_youtube_ws(m){ this._ytws=m; return {...await this.get_settings(), ok:true, youtube_ws:m}; },"
MOCK_ADD = MOCK + "\n  async set_ipset_mode(m){ this._ipset=m; return {...await this.get_settings(), ok:true, ipset_mode:m}; },"
if "set_ipset_mode" not in j and MOCK in j:
    j = j.replace(MOCK, MOCK_ADD, 1)
    changed.append("app.js: мок set_ipset_mode")

js.write_text(j, encoding="utf-8", newline="")
print("изменено:", changed or "ничего")
