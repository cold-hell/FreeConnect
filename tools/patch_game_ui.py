# -*- coding: utf-8 -*-
"""UI: строка статуса игрового фильтра + кнопка «Обновить списки»."""
from pathlib import Path

root = Path(__file__).resolve().parents[1]

# ---------- index.html ----------
h = root / "ui" / "index.html"
t = h.read_text(encoding="utf-8")
ANCHOR = '''      <label class="toggle-row">
        <span>Покрывать игровой трафик<small class="toggle-sub">обход и для игр (порты 1024-65535). Включай, если играешь</small></span>
        <span class="switch"><input type="checkbox" id="optGameFilter"><span class="slider"></span></span>
      </label>'''
if 'id="gameStatus"' not in t:
    if ANCHOR not in t:
        raise SystemExit("не найдена строка Game Filter в index.html")
    add = ANCHOR + '''
      <!-- Игровой фильтр: без STUN-фейка и списка ipset европейские серверы не
           открываются. Показываем состояние и даём обновить списки. -->
      <div class="settings-row" id="gameRow">
        <div class="settings-label">Игровой фильтр<small id="gameStatus">проверяю…</small></div>
        <button class="btn ghost small" id="btnGameUpdate" title="Обновить список подсетей (как Update IPSet List в zapret)">Обновить списки</button>
      </div>'''
    t = t.replace(ANCHOR, add, 1)
    h.write_text(t, encoding="utf-8", newline="")
    print("index.html: блок игрового фильтра добавлен")
else:
    print("index.html: уже есть")

# ---------- app.js ----------
j = root / "ui" / "app.js"
js = j.read_text(encoding="utf-8")

OLD_LOAD = '''    if($("#optGameFilter")) $("#optGameFilter").checked=!!s.game_filter;'''
NEW_LOAD = OLD_LOAD + '''
    renderGameStatus(s.game_status);'''
if "renderGameStatus" not in js:
    if OLD_LOAD not in js:
        raise SystemExit("не найден блок game_filter в app.js")
    js = js.replace(OLD_LOAD, NEW_LOAD, 1)

HELPER = '''// Состояние игрового фильтра: STUN-фейк и список подсетей.
function renderGameStatus(st){
  const el=$("#gameStatus"); if(!el) return;
  if(!st){ el.textContent="состояние неизвестно"; return; }
  const parts=[];
  parts.push(st.fake_stun ? "фейк: STUN" : "фейк: НЕ STUN");
  parts.push(st.ipset_ready ? ("подсетей: "+st.entries) : "список подсетей пуст — нажми «Обновить списки»");
  if(st.updated) parts.push("обновлён "+st.updated);
  el.textContent=parts.join(" · ");
}
async function loadSettings(){'''
if "function renderGameStatus(" not in js:
    if "async function loadSettings(){" not in js:
        raise SystemExit("не найден loadSettings")
    js = js.replace("async function loadSettings(){", HELPER, 1)

WIRE = '''wireSetting("#optGameFilter","game_filter");'''
WIRE_ADD = WIRE + '''
// Обновление ipset из репозитория zapret (аналог «Update IPSet List»).
if($("#btnGameUpdate")) $("#btnGameUpdate").addEventListener("click",async()=>{
  const btn=$("#btnGameUpdate"), old=btn.textContent;
  btn.disabled=true; btn.textContent="Обновляю…";
  try{
    if(api().update_ipset){
      const r=await api().update_ipset();
      const res=(r&&r.result)||{};
      if(res.error) toast("ipset: "+res.error, "warn");
      else if(res.changed) toast("ipset обновлён: "+res.entries+" подсетей", "ok");
      else toast("ipset: без изменений", "info");
      if(r&&r.settings) renderGameStatus(r.settings.game_status);
    }
  }catch(e){ toast("ipset: не удалось обновить", "warn"); }
  finally{ btn.disabled=false; btn.textContent=old; }
});'''
if "btnGameUpdate" not in js:
    if WIRE not in js:
        raise SystemExit("не найден wireSetting для game_filter")
    js = js.replace(WIRE, WIRE_ADD, 1)

j.write_text(js, encoding="utf-8", newline="")
print("app.js: статус и кнопка добавлены")
