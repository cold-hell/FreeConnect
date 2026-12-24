# -*- coding: utf-8 -*-
"""app.js: загрузка и обработчик selIpsetMode."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
p = ROOT / "ui" / "app.js"
t = p.read_text(encoding="utf-8")

if "selIpsetMode" not in t:
    load_old = '    if($("#selYoutubeWs")) $("#selYoutubeWs").value=s.youtube_ws||"ws-disorder";'
    if load_old in t:
        t = t.replace(load_old, load_old
                      + '\n    if($("#selIpsetMode")) $("#selIpsetMode").value=s.ipset_mode||"loaded";', 1)
        print("load ok")
    else:
        print("load anchor NOT FOUND")
    handler = '''if($("#selIpsetMode")) $("#selIpsetMode").onchange=async(e)=>{
  try{
    const r=await api().set_ipset_mode(e.target.value);
    if(r && r.ok===false){ toast(r.error||"Не удалось переключить IPSet","warn"); }
    else { toast("IPSet-фильтр: "+e.target.value, "ok"); }
  }catch(err){ toast("Не удалось переключить IPSet","warn"); }
};
'''
    h_old = 'if($("#selYoutubeWs")) $("#selYoutubeWs").onchange=async(e)=>{'
    if h_old in t:
        t = t.replace(h_old, handler + h_old, 1)
        print("handler ok")
    else:
        print("handler anchor NOT FOUND")
    p.write_text(t, encoding="utf-8", newline="")
else:
    print("already patched")
