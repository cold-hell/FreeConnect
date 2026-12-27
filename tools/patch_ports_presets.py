# -*- coding: utf-8 -*-
"""Правки: hosts-описание, понятные диапазоны портов + кнопки-пресеты (Порты игр / Все порты)."""
from pathlib import Path

ROOT = Path(r"C:\Users\Pavel Durov\Desktop\work\deepseek\FreeConnect")
changed = []

# ================================================================ app.py: батч-API
a = ROOT / "freeconnect" / "app.py"
t = a.read_text(encoding="utf-8")
ANCHOR = "    def set_ipset_mode(self, mode: str = \"loaded\") -> dict:"
API = '''    def set_game_filter_ranges(self, tcp: str = "", udp: str = "") -> dict:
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

    def set_ipset_mode(self, mode: str = "loaded") -> dict:'''
if "def set_game_filter_ranges" not in t and ANCHOR in t:
    t = t.replace(ANCHOR, API, 1)
    a.write_text(t, encoding="utf-8", newline="")
    changed.append("app.py: set_game_filter_ranges")
else:
    print("ВНИМАНИЕ: якорь set_ipset_mode не найден")

# ================================================================ index.html
h = ROOT / "ui" / "index.html"
ht = h.read_text(encoding="utf-8")

OLD_HOSTS = '<small>прописать рабочие IP (как «Update Hosts File» в zapret) — помогает веб-Телеграму и голосовому чату</small>'
NEW_HOSTS = '<small>прописать рабочие IP — помогает веб-Телеграму и голосовому чату</small>'
if OLD_HOSTS in ht:
    ht = ht.replace(OLD_HOSTS, NEW_HOSTS, 1)
    changed.append("hosts: убрано «как в Update Hosts File в zapret»")

OLD_SUB = '<small class="toggle-sub">обход и для игр (порты 1024-65535). Включай, если играешь</small>'
NEW_SUB = '<small class="toggle-sub">обход и для игр (какие порты — в «Диапазонах портов»). Включай, если играешь</small>'
if OLD_SUB in ht:
    ht = ht.replace(OLD_SUB, NEW_SUB, 1)
    changed.append("game filter: подпись про порты")

OLD_RANGE = '''          <div class="settings-row">
            <div class="settings-label">Диапазоны портов
              <small>через запятую: 1024-65535 или 1024-1934,1936-65535</small>
            </div>
            <div class="settings-ctl">
              <input class="input" id="inpGameTcpRange" placeholder="TCP-порты" inputmode="numeric">
              <input class="input" id="inpGameUdpRange" placeholder="UDP-порты" inputmode="numeric">
            </div>
          </div>'''
NEW_RANGE = '''          <div class="settings-row">
            <div class="settings-label">Диапазоны портов
              <small>порты, которые идут через игровой обход. <b>1024-65535</b> — все порты выше 1023: это значение по умолчанию, поэтому оба поля одинаковые — так и должно быть. Можно сузить до портов игры (кнопка «Порты игр»).</small>
            </div>
            <div class="settings-ctl">
              <input class="input" id="inpGameTcpRange" placeholder="TCP-порты" inputmode="numeric">
              <input class="input" id="inpGameUdpRange" placeholder="UDP-порты" inputmode="numeric">
              <div class="settings-ctl-btns">
                <button class="btn ghost small" id="btnGamePortsPreset"
                        title="Dota 2, CS2, Steam: TCP 27015-27050; UDP 27000-27250 и голос 3478, 4379, 4380">Порты игр</button>
                <button class="btn ghost small" id="btnGamePortsReset"
                        title="Вернуть все порты выше 1023">Все порты</button>
              </div>
            </div>
          </div>'''
if OLD_RANGE in ht and "btnGamePortsPreset" not in ht:
    ht = ht.replace(OLD_RANGE, NEW_RANGE, 1)
    changed.append("диапазоны: пояснение + кнопки Порты игр / Все порты")
else:
    print("ВНИМАНИЕ: блок Диапазоны портов не найден")
h.write_text(ht, encoding="utf-8", newline="")

# ================================================================ style.css
c = ROOT / "ui" / "style.css"
ct = c.read_text(encoding="utf-8")
OLD_CSS = ".settings-ctl .btn.small{width:100%;padding:10px 14px;transform:translateY(-2px)}"
ADD_CSS = OLD_CSS + '''
.settings-ctl-btns{display:flex;gap:6px}
.settings-ctl-btns .btn.small{width:auto;flex:1 1 0;min-width:0;padding:8px 6px;font-size:11px;transform:none}'''
if ".settings-ctl-btns" not in ct and OLD_CSS in ct:
    ct = ct.replace(OLD_CSS, ADD_CSS, 1)
    c.write_text(ct, encoding="utf-8", newline="")
    changed.append("css: кнопки-пресеты")
else:
    print("ВНИМАНИЕ: css .settings-ctl .btn.small не найден")

# ================================================================ app.js
j = ROOT / "ui" / "app.js"
jt = j.read_text(encoding="utf-8")

OLD_WIRE = 'wireGameRange("#inpGameUdpRange","udp");'
NEW_WIRE = OLD_WIRE + '''
const GAME_PORTS_PRESET={tcp:"27015-27050",udp:"27000-27250,3478,4379,4380"};
function setGamePortRanges(tcp, udp, note){
  const apply=(r)=>{
    if(r && r.ok!==false){
      if($("#inpGameTcpRange")) $("#inpGameTcpRange").value=r.game_filter_tcp_range||tcp;
      if($("#inpGameUdpRange")) $("#inpGameUdpRange").value=r.game_filter_udp_range||udp;
      toast(note,"ok");
    } else { toast((r&&r.error)||"Не удалось применить порты","warn"); }
    return r;
  };
  try{
    if(api().set_game_filter_ranges) return Promise.resolve(api().set_game_filter_ranges(tcp,udp)).then(apply).catch(()=>{});
    // старый бэкенд без батч-метода — два одиночных вызова
    return Promise.resolve(api().set_game_filter_range("tcp",tcp))
      .then(()=>api().set_game_filter_range("udp",udp)).then(apply).catch(()=>{});
  }catch(e){ return Promise.resolve(); }
}
if($("#btnGamePortsPreset")) $("#btnGamePortsPreset").onclick=()=>setGamePortRanges(
  GAME_PORTS_PRESET.tcp, GAME_PORTS_PRESET.udp,
  "Порты игр: TCP 27015-27050 · UDP 27000-27250 + голос (Dota 2 / CS2 / Steam)");
if($("#btnGamePortsReset")) $("#btnGamePortsReset").onclick=()=>setGamePortRanges(
  "1024-65535", "1024-65535", "Все порты: 1024-65535 (по умолчанию)");'''
if "btnGamePortsPreset" not in jt and OLD_WIRE in jt:
    jt = jt.replace(OLD_WIRE, NEW_WIRE, 1)
    changed.append("app.js: обработчики кнопок-пресетов")
else:
    print("ВНИМАНИЕ: wireGameRange Udp не найден")

MOCK_ANCHOR = "  async set_game_filter_range(p,v){ return {...await this.get_settings(), ok:true}; },"
MOCK_ADD = MOCK_ANCHOR + "\n  async set_game_filter_ranges(t,u){ return {...await this.get_settings(), ok:true, game_filter_tcp_range:t, game_filter_udp_range:u}; },"
if "set_game_filter_ranges" not in jt and MOCK_ANCHOR in jt:
    jt = jt.replace(MOCK_ANCHOR, MOCK_ADD, 1)
    changed.append("app.js: мок set_game_filter_ranges")
j.write_text(jt, encoding="utf-8", newline="")

print("изменено:", changed or "ничего")
