# -*- coding: utf-8 -*-
"""UI: выбор режима YouTube WS в настройках."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

html = ROOT / "ui" / "index.html"
h = html.read_text(encoding="utf-8")
ANCHOR = '''      <div class="settings-row">
        <div class="settings-label">Фейк игрового трафика'''
ROW = '''      <!-- YouTube WS (zapret 2.0.0): отдельный профиль wssize для googlevideo.
           Помогает, когда видео на YouTube долго грузится или встаёт на середине. -->
      <div class="settings-row">
        <div class="settings-label">YouTube WS
          <small>профиль wssize для googlevideo — если видео долго грузится или встаёт</small>
        </div>
        <select class="select" id="selYoutubeWs">
          <option value="ws-disorder">ws-disorder</option>
          <option value="ws-disorder2">ws-disorder2</option>
          <option value="ws-fake">ws-fake</option>
          <option value="disabled">выключен</option>
        </select>
      </div>
'''
if "selYoutubeWs" not in h and ANCHOR in h:
    h = h.replace(ANCHOR, ROW + ANCHOR, 1)
    html.write_text(h, encoding="utf-8", newline="")
    print("index.html: добавлен выбор YouTube WS")
else:
    print("index.html: не найден якорь или уже есть")

js_path = ROOT / "ui" / "app.js"
j = js_path.read_text(encoding="utf-8")

# мок API
MOCK = "  async steam_set_enabled(v){ this._steam=!!v; return {...await this.get_settings(), ok:true}; },"
MOCK_ADD = MOCK + "\n  async set_youtube_ws(m){ this._ytws=m; return {...await this.get_settings(), ok:true, youtube_ws:m}; },"
if "set_youtube_ws" not in j and MOCK in j:
    j = j.replace(MOCK, MOCK_ADD, 1)
    print("app.js: мок set_youtube_ws")

# загрузка значения
LOAD = '''    if($("#optSteamPassthrough")) $("#optSteamPassthrough").checked=(s.steam_passthrough!==false);'''
LOAD_ADD = LOAD + '''
    if($("#selYoutubeWs")) $("#selYoutubeWs").value=s.youtube_ws||"ws-disorder";'''
if "selYoutubeWs" not in j and LOAD in j:
    j = j.replace(LOAD, LOAD_ADD, 1)
    print("app.js: загрузка youtube_ws")

# обработчик
WIRE = 'if($("#optSteamPassthrough")) $("#optSteamPassthrough").onchange=async(e)=>{'
HANDLER = '''if($("#selYoutubeWs")) $("#selYoutubeWs").onchange=async(e)=>{
  try{
    const r=await api().set_youtube_ws(e.target.value);
    if(r && r.ok===false){ toast(r.error||"Не удалось переключить YouTube WS","warn"); }
    else { toast("YouTube WS: "+e.target.value, "ok"); }
  }catch(err){ toast("Не удалось переключить YouTube WS","warn"); }
};
''' + WIRE
if 'selYoutubeWs").onchange' not in j and WIRE in j:
    j = j.replace(WIRE, HANDLER, 1)
    print("app.js: обработчик YouTube WS")

js_path.write_text(j, encoding="utf-8", newline="")
