# -*- coding: utf-8 -*-
"""app.js: обработчики Game Filter mode/ranges и hosts (якоря без отступа)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
p = ROOT / "ui" / "app.js"
t = p.read_text(encoding="utf-8")
changed = []

ANCHOR = 'if($("#selIpsetMode")) $("#selIpsetMode").onchange=async(e)=>{'

GF = '''if($("#selGameFilterMode")) $("#selGameFilterMode").onchange=async(e)=>{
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
      if(r && r.ok===false){ toast(r.error||"Неверный диапазон","warn"); }
      else { toast(proto.toUpperCase()+": "+el.value,"ok"); }
    }catch(err){ toast("Не удалось сохранить диапазон","warn"); }
  });
}
wireGameRange("#inpGameTcpRange","tcp");
wireGameRange("#inpGameUdpRange","udp");
'''
if 'selGameFilterMode").onchange' not in t and ANCHOR in t:
    t = t.replace(ANCHOR, GF + ANCHOR, 1)
    changed.append("game filter handlers")

HOSTS = '''if($("#btnHostsApply")) $("#btnHostsApply").onclick=async()=>{
  const btn=$("#btnHostsApply"); if(btn) btn.disabled=true;
  try{
    const r=await api().apply_hosts();
    if(r && r.ok===false){ toast(r.error||"Не удалось обновить hosts","warn"); }
    else { toast("hosts обновлён: "+r.entries+" записей ("+(r.source||"")+")","ok"); }
  }catch(err){ toast("Не удалось обновить hosts","warn"); }
  finally{ if(btn) btn.disabled=false; }
};
'''
if 'btnHostsApply").onclick' not in t and ANCHOR in t:
    t = t.replace(ANCHOR, HOSTS + ANCHOR, 1)
    changed.append("hosts handler")

p.write_text(t, encoding="utf-8", newline="")
print("изменено:", changed or "ничего")
