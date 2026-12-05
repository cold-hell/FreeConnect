# -*- coding: utf-8 -*-
"""Срочные правки: строка игрового тумблера + «Replace active fakes».

1) HTML: кнопка обновления вынесена ИЗ <label> (иначе клик по ней переключал тумблер),
   тумблер снова доступен; строка перестроена на div + отдельные label.
2) CSS: стили для новой строки и для выпадающих списков.
3) JS: загрузка/сохранение выбранных фейков.
4) Бэкенд: подмена фейков в аргументах winws + API fakes_get/fakes_set.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
done: list[str] = []

# ============================================================ HTML
html_path = ROOT / "ui" / "index.html"
html = html_path.read_text(encoding="utf-8")

pattern = re.compile(
    r'      <label class="toggle-row">\s*'
    r'<span>Покрывать игровой трафик.*?</label>\n',
    re.S,
)
NEW_ROW = '''      <!-- Игровой фильтр. Кнопка обновления списков стоит ОТДЕЛЬНО от <label>:
           внутри label любой клик по ней переключал тумблер, и выключить игровой
           фильтр было невозможно. -->
      <div class="toggle-row toggle-row-with-btn">
        <label class="toggle-text" for="optGameFilter">
          <span>Покрывать игровой трафик</span>
          <small class="toggle-sub">обход и для игр (порты 1024-65535). Включай, если играешь</small>
        </label>
        <button class="strat-refresh" id="btnGameUpdate" aria-label="Обновить списки"
                title="Обновить списки подсетей для игрового обхода"><svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor"><path d="M12 4V1L8 5l4 4V6c3.31 0 6 2.69 6 6 0 1.01-.25 1.97-.7 2.8l1.46 1.46C19.54 15.03 20 13.57 20 12c0-4.42-3.58-8-8-8zm0 14c-3.31 0-6-2.69-6-6 0-1.01.25-1.97.7-2.8L5.24 7.74C4.46 8.97 4 10.43 4 12c0 4.42 3.58 8 8 8v3l4-4-4-4v3z"/></svg></button>
        <label class="switch"><input type="checkbox" id="optGameFilter"><span class="slider"></span></label>
      </div>
      <!-- Замена активных фейков: аналог пункта «Replace active fakes» в zapret 1.10.4.
           Если DPI распознал конкретный пакет-обманку (симптом — пинг 5000 в Discord
           или не открываются игры), человек меняет фейк сам, не дожидаясь обновления. -->
      <div class="settings-row">
        <div class="settings-label">Фейк Discord
          <small>пакет-обманка для голоса и медиа. Скачет пинг — смени на другой</small>
        </div>
        <select class="select" id="selFakeDiscord"></select>
      </div>
      <div class="settings-row">
        <div class="settings-label">Фейк игрового трафика
          <small>подставляется в игровую секцию обхода (как в zapret)</small>
        </div>
        <select class="select" id="selFakeGame"></select>
      </div>
'''
if pattern.search(html):
    html = pattern.sub(NEW_ROW, html, count=1)
    done.append("index.html: строка игрового тумблера перестроена + списки фейков")
else:
    done.append("index.html: ЯКОРЬ НЕ НАЙДЕН — строка не тронута")
html_path.write_text(html, encoding="utf-8", newline="")

# ============================================================ CSS
css_path = ROOT / "ui" / "style.css"
css = css_path.read_text(encoding="utf-8")
ADD_CSS = """
/* --- Строка игрового тумблера: кнопка обновления ОТДЕЛЬНО от label ----------
   Раньше кнопка лежала внутри <label> и перекрывала тумблер: клик по иконке
   переключал игровой фильтр, из-за чего выключить его было невозможно. */
.toggle-row-with-btn{justify-content:flex-start;gap:12px}
.toggle-row-with-btn .toggle-text{display:flex;flex-direction:column;gap:3px;
  flex:1 1 auto;min-width:0;cursor:pointer}
.toggle-row-with-btn .strat-refresh{width:30px;height:30px;flex:0 0 auto}
.toggle-row-with-btn .switch{flex:0 0 auto;margin-left:2px}

/* --- Строка настройки с выпадающим списком --- */
.settings-row{display:flex;align-items:center;justify-content:space-between;gap:14px;
  padding:12px 0;font-size:14px}
.settings-row .settings-label{display:flex;flex-direction:column;gap:3px;flex:1 1 auto;min-width:0}
.settings-row .settings-label small{font-size:11px;color:var(--txt-dim);line-height:1.4;font-weight:400}
.select{flex:0 0 auto;max-width:200px;padding:8px 10px;border-radius:10px;
  background:rgba(255,255,255,.05);border:1px solid var(--panel-brd);color:var(--txt);
  font:inherit;font-size:13px;cursor:pointer;outline:none;transition:.18s}
.select:hover,.select:focus{border-color:var(--accent)}
.select option{background:#111726;color:var(--txt)}
"""
if ".toggle-row-with-btn" not in css:
    css = css + ADD_CSS
    done.append("style.css: стили строки и списков добавлены")
css_path.write_text(css, encoding="utf-8", newline="")

# ============================================================ JS
js_path = ROOT / "ui" / "app.js"
js = js_path.read_text(encoding="utf-8")

FAKES_JS = '''
// ---------- Замена активных фейков (как «Replace active fakes» в zapret) ----------
function fillFakes(st){
  const d=$("#selFakeDiscord"), g=$("#selFakeGame");
  if(!d||!g) return;
  const items=(st&&st.items)||[];
  const fill=(sel,cur)=>{
    sel.innerHTML="";
    const auto=document.createElement("option");
    auto.value=""; auto.textContent="как в стратегии";
    sel.appendChild(auto);
    items.forEach(it=>{
      const o=document.createElement("option");
      o.value=it.name; o.textContent=it.label;
      sel.appendChild(o);
    });
    sel.value=cur||"";
  };
  fill(d, st&&st.discord);
  fill(g, st&&st.game);
}
async function loadFakes(){
  try{
    if(window.pywebview&&window.pywebview.api&&api().fakes_get) fillFakes(await api().fakes_get());
  }catch(e){}
}
async function saveFakes(){
  try{
    const r=await api().fakes_set($("#selFakeDiscord").value, $("#selFakeGame").value);
    fillFakes(r);
    toast(r&&r.restarted ? "Фейк заменён — обход перезапущен" : "Фейк сохранён", "ok");
  }catch(e){
    toast("Не удалось сохранить фейк", "warn");
  }
}
$("#selFakeDiscord").onchange=saveFakes;
$("#selFakeGame").onchange=saveFakes;
'''
if "function fillFakes" not in js:
    js = js + FAKES_JS
    done.append("app.js: логика выбора фейков")

if 'loadFakes()' in js and "loadFakes();" not in js:
    pass

OLD_OPEN = '$("#settingsBtn").onclick=()=>$("#settingsModal").classList.add("show");'
NEW_OPEN = ('$("#settingsBtn").onclick=()=>{$("#settingsModal").classList.add("show");'
            ' loadFakes();};')
if OLD_OPEN in js and "loadFakes();" not in js:
    js = js.replace(OLD_OPEN, NEW_OPEN, 1)
    done.append("app.js: загрузка фейков при открытии настроек")

js_path.write_text(js, encoding="utf-8", newline="")

print("HTML/CSS/JS:")
for d in done:
    print("  -", d)
