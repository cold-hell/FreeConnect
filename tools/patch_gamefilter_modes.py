# -*- coding: utf-8 -*-
"""Game Filter modes (all/tcp/udp + свои диапазоны) — как service.bat → Game Filter."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
changed = []

# ---------------------------------------------------------------- config.py
c = ROOT / "freeconnect" / "config.py"
ct = c.read_text(encoding="utf-8")
if '"game_filter_mode"' not in ct:
    old = '    "doh": False,           # DNS-over-HTTPS'
    new = '''    # Game Filter (zapret 2.0.0): какие протоколы покрывать, когда game_filter включён.
    # all — TCP и UDP; tcp — только TCP; udp — только UDP. Диапазоны — как в service.bat
    # (формат: 1024-65535 или 1024-1934,1936-65535).
    "game_filter_mode": "all",
    "game_filter_tcp_range": "1024-65535",
    "game_filter_udp_range": "1024-65535",
''' + old
    if old in ct:
        ct = ct.replace(old, new, 1)
        c.write_text(ct, encoding="utf-8", newline="")
        changed.append("config.py: game_filter_mode/range")
    else:
        print("ВНИМАНИЕ: якорь doh в config.py не найден")

# ---------------------------------------------------------------- strategies.py
s = ROOT / "freeconnect" / "strategies.py"
t = s.read_text(encoding="utf-8")

HELPERS = '''

# ------------------------------------------------------------ Game Filter ---
# Как service.bat → Game Filter в zapret 2.0.0: mode = all / tcp / udp + свои диапазоны.
DEFAULT_GAME_RANGE = "1024-65535"
GAME_FILTER_MODES = ("all", "tcp", "udp")


def valid_port_range(text: str) -> str:
    """Проверяет диапазон портов вида '1024-65535' или '1024-1934,1936-65535'.

    Возвращает нормализованную строку или '' — если формат неверный
    (тот же контракт, что validate_game_filter_range в service.bat).
    """
    s = (text or "").replace(" ", "").strip()
    if not s:
        return ""
    for part in s.split(","):
        if not part:
            return ""
        a, sep, b = part.partition("-")
        if not sep:
            a = b = a
        if not (a.isdigit() and b.isdigit()):
            return ""
        if a.startswith("0") or b.startswith("0"):
            return ""
        ia, ib = int(a), int(b)
        if not (1 <= ia <= 65535 and 1 <= ib <= 65535 and ia <= ib):
            return ""
    return s


def game_filter_ports(cfg: dict, force_on: bool | None = None) -> tuple[str, str]:
    """(GAME_TCP, GAME_UDP) для стратегии с учётом режима Game Filter."""
    on = bool(cfg.get("game_filter", False)) if force_on is None else bool(force_on)
    if not on:
        return "12", "12"
    mode = str(cfg.get("game_filter_mode") or "all")
    if mode not in GAME_FILTER_MODES:
        mode = "all"
    tcp = valid_port_range(str(cfg.get("game_filter_tcp_range") or "")) or DEFAULT_GAME_RANGE
    udp = valid_port_range(str(cfg.get("game_filter_udp_range") or "")) or DEFAULT_GAME_RANGE
    if mode == "tcp":
        return tcp, "12"
    if mode == "udp":
        return "12", udp
    return tcp, udp


'''
anchor = "def _sanitize_args(args: list[str]) -> list[str]:"
if "def game_filter_ports(" not in t and anchor in t:
    t = t.replace(anchor, HELPERS.lstrip("\n") + anchor, 1)
    changed.append("strategies.py: game_filter_ports + valid_port_range")

OLD1 = '''        if game_filter is None:
            game_filter = bool(cfg.get("game_filter", False))
        if youtube_ws is None:
            youtube_ws = str(cfg.get("youtube_ws") or DEFAULT_YOUTUBE_WS)
        ws_options, ws_profile = youtube_ws_tokens(str(youtube_ws), lua_dir)
        game_ports = "1024-65535" if game_filter else "12"
'''
NEW1 = '''        if youtube_ws is None:
            youtube_ws = str(cfg.get("youtube_ws") or DEFAULT_YOUTUBE_WS)
        ws_options, ws_profile = youtube_ws_tokens(str(youtube_ws), lua_dir)
        game_tcp, game_udp = game_filter_ports(cfg, force_on=game_filter)
'''
if OLD1 in t:
    t = t.replace(OLD1, NEW1, 1)
    changed.append("strategies.py: resolve_args -> game_filter_ports")
else:
    print("ВНИМАНИЕ: OLD1 не найден")

OLD2 = '''                  .replace("{GAME_TCP}", game_ports)
                  .replace("{GAME_UDP}", game_ports))'''
NEW2 = '''                  .replace("{GAME_TCP}", game_tcp)
                  .replace("{GAME_UDP}", game_udp))'''
if OLD2 in t:
    t = t.replace(OLD2, NEW2, 1)
    changed.append("strategies.py: подстановка GAME_TCP/GAME_UDP")
else:
    print("ВНИМАНИЕ: OLD2 не найден")
s.write_text(t, encoding="utf-8", newline="")

# ---------------------------------------------------------------- app.py
a = ROOT / "freeconnect" / "app.py"
at = a.read_text(encoding="utf-8")

OLD_GS = '            "game_filter": self.cfg.get("game_filter", False),'
NEW_GS = OLD_GS + '''
            "game_filter_mode": self.cfg.get("game_filter_mode", "all"),
            "game_filter_tcp_range": self.cfg.get("game_filter_tcp_range", "1024-65535"),
            "game_filter_udp_range": self.cfg.get("game_filter_udp_range", "1024-65535"),'''
if '"game_filter_mode"' not in at and OLD_GS in at:
    at = at.replace(OLD_GS, NEW_GS, 1)
    changed.append("app.py: get_settings -> game_filter_mode/ranges")

API_ANCHOR = '    def set_ipset_mode(self, mode: str = "loaded") -> dict:'
API = '''    def set_game_filter_mode(self, mode: str = "all") -> dict:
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

    def set_ipset_mode(self, mode: str = "loaded") -> dict:'''
if "def set_game_filter_mode(self)" not in at and API_ANCHOR in at:
    at = at.replace(API_ANCHOR, API, 1)
    changed.append("app.py: API set_game_filter_mode / range")

a.write_text(at, encoding="utf-8", newline="")

# ---------------------------------------------------------------- UI (index.html)
h = ROOT / "ui" / "index.html"
ht = h.read_text(encoding="utf-8")
ANCHOR = '        <!-- IPSet-фильтр (zapret 2.0.0): loaded / none / any — как service.bat → IPSet Filter.'
ROW = '''        <!-- Режим Game Filter (zapret 2.0.0): TCP и UDP / только UDP / только TCP + свои диапазоны -->
        <div class="settings-row">
          <div class="settings-label">Режим игрового фильтра
            <small>какие порты покрывать, когда «Покрывать игровой трафик» включён</small>
          </div>
          <select class="select" id="selGameFilterMode">
            <option value="all">TCP и UDP</option>
            <option value="udp">только UDP</option>
            <option value="tcp">только TCP</option>
          </select>
        </div>
        <div class="settings-row">
          <div class="settings-label">Диапазоны портов
            <small>через запятую: 1024-65535 или 1024-1934,1936-65535</small>
          </div>
          <div style="display:flex;gap:6px;flex-wrap:wrap">
            <input class="input" id="inpGameTcpRange" placeholder="TCP: 1024-65535" style="width:130px" inputmode="numeric">
            <input class="input" id="inpGameUdpRange" placeholder="UDP: 1024-65535" style="width:130px" inputmode="numeric">
          </div>
        </div>
''' + ANCHOR
if "selGameFilterMode" not in ht and ANCHOR in ht:
    ht = ht.replace(ANCHOR, ROW, 1)
    h.write_text(ht, encoding="utf-8", newline="")
    changed.append("index.html: Game Filter mode + ranges")
else:
    print("ВНИМАНИЕ: UI-якорь IPSet не найден")

# ---------------------------------------------------------------- UI (app.js)
j = ROOT / "ui" / "app.js"
jt = j.read_text(encoding="utf-8")
LOAD_ANCHOR = '    if($("#selIpsetMode")) $("#selIpsetMode").value=s.ipset_mode||"loaded";'
if "selGameFilterMode" not in jt and LOAD_ANCHOR in jt:
    add = LOAD_ANCHOR + '''
    if($("#selGameFilterMode")) $("#selGameFilterMode").value=s.game_filter_mode||"all";
    if($("#inpGameTcpRange")) $("#inpGameTcpRange").value=s.game_filter_tcp_range||"1024-65535";
    if($("#inpGameUdpRange")) $("#inpGameUdpRange").value=s.game_filter_udp_range||"1024-65535";'''
    jt = jt.replace(LOAD_ANCHOR, add, 1)
    changed.append("app.js: загрузка game_filter_mode/ranges")

HANDLER_ANCHOR = '  if($("#selIpsetMode")) $("#selIpsetMode").onchange=async(e)=>{'
HANDLER = '''  if($("#selGameFilterMode")) $("#selGameFilterMode").onchange=async(e)=>{
    try{
      const r=await api().set_game_filter_mode(e.target.value);
      if(r && r.ok===false){ toast(r.error||"Не удалось переключить Game Filter","warn"); }
      else { toast("Game Filter: "+e.target.value, "ok"); }
    }catch(err){ toast("Не удалось переключить Game Filter","warn"); }
  };
  function wireGameRange(id, proto){
    const el=$(id); if(!el) return;
    el.addEventListener("change", async ()=>{
      try{
        const r=await api().set_game_filter_range(proto, el.value);
        if(r && r.ok===false){ toast(r.error||"Неверный диапазон","warn"); el.value=(proto==="tcp"?"1024-65535":"1024-65535"); }
        else { el.value=(r.game_filter_tcp_range&&proto==="tcp")?r.game_filter_tcp_range:(r.game_filter_udp_range&&proto==="udp"?r.game_filter_udp_range:el.value); toast(proto.toUpperCase()+": "+el.value,"ok"); }
      }catch(err){ toast("Не удалось сохранить диапазон","warn"); }
    });
  }
  wireGameRange("#inpGameTcpRange","tcp");
  wireGameRange("#inpGameUdpRange","udp");
''' + HANDLER_ANCHOR
if 'selGameFilterMode").onchange' not in jt and HANDLER_ANCHOR in jt:
    jt = jt.replace(HANDLER_ANCHOR, HANDLER, 1)
    changed.append("app.js: обработчики Game Filter mode/ranges")

MOCK = "  async set_ipset_mode(m){ this._ipset=m; return {...await this.get_settings(), ok:true, ipset_mode:m}; },"
MOCK_ADD = MOCK + '''
  async set_game_filter_mode(m){ this._gfMode=m; return {...await this.get_settings(), ok:true, game_filter_mode:m}; },
  async set_game_filter_range(p,v){ return {...await this.get_settings(), ok:true}; },'''
if "set_game_filter_mode" not in jt and MOCK in jt:
    jt = jt.replace(MOCK, MOCK_ADD, 1)
    changed.append("app.js: моки Game Filter")

j.write_text(jt, encoding="utf-8", newline="")
print("изменено:", changed or "ничего")
