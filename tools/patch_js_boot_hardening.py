# -*- coding: utf-8 -*-
"""app.js: устойчивый старт (таймауты, watchdog), ранний frameless, boot_ok."""
from pathlib import Path

p = Path(r"C:\Users\Pavel Durov\Desktop\work\deepseek\FreeConnect\ui\app.js")
t = p.read_text(encoding="utf-8")
changed = []

# ---------- 1) заменить afterStartup целиком
start = t.find("async function afterStartup(){")
end = t.find("// Реальный старт: диагностика")
assert start > 0 and end > start, "якоря afterStartup не найдены"
OLD_BLOCK = t[start:end]

NEW_BLOCK = '''let _afterStarted=false;
let _bootWatchdog=null;
function withTimeout(p, ms, fb){
  return Promise.race([
    Promise.resolve(p).catch(()=>fb),
    new Promise(r=>setTimeout(()=>r(fb), ms)),
  ]);
}

async function afterStartup(){
  if(_afterStarted) return;
  _afterStarted=true;
  fmark("afterStartup begin");
  try{ fmark("call is_frameless"); if(api().is_frameless && await withTimeout(api().is_frameless(), 2500, false)) document.body.classList.add("frameless"); fmark("is_frameless done"); }catch(e){}
  try{ fmark("call get_state"); state=await withTimeout(api().get_state(), 4000, state||{}); fmark("get_state done"); }catch(e){}
  try{ fmark("call loadSettings"); await withTimeout(loadSettings(), 5000, null); fmark("loadSettings done"); }catch(e){}
  try{ renderPower(); }catch(e){}
  fmark("renderPower done");
  try{ renderUpdate(); }catch(e){}
  try{ refreshStatus(); }catch(e){}
  fmark("refreshStatus kicked");
  startEventPump();               // забираем события бэкенда (поиск/голос/восстановление)
  setInterval(()=>{ if(state.enabled && !busy) refreshStatus(); }, 5000);
  // Проверка версии приложения идёт в фоне и появляется в state.update позже —
  // перечитываем состояние несколько раз в первые ~минуту, чтобы поймать баннер.
  let upTries=0;
  const upTimer=setInterval(async()=>{
    if(++upTries>6){ clearInterval(upTimer); return; }
    try{ const st=await withTimeout(api().get_state(), 4000, null); if(st){ state.update=st.update; state.version=st.version; renderUpdate();
      if(st.update && st.update.available) clearInterval(upTimer); } }catch(e){}
  }, 10000);
  // Авто-обучение только при первом запуске (флаг onboarded из config.json —
  // переживает перезапуск/перезагрузку, в отличие от localStorage WebView2).
  if(!isOnboarded()) setTimeout(()=>startTour(false), 700);
  window.__fcBootDone=true;
  if(_bootWatchdog){ clearTimeout(_bootWatchdog); _bootWatchdog=null; }
  fmark("afterStartup done");
  try{ if(api().boot_ok) api().boot_ok(); }catch(e){}
}

'''
t = t[:start] + NEW_BLOCK + t[end:]
changed.append("afterStartup: таймауты + boot_ok + ранний frameless")

# ---------- 2) realStartup
OLD_RS = '''async function realStartup(){
  fmark("realStartup begin -> start_diagnostics");
  try{ await api().start_diagnostics(); }catch(e){}
  fmark("start_diagnostics returned");
  const t0=Date.now();
  for(;;){
    let p;
    try{ p=await api().get_startup_progress(); }catch(e){ break; }
    if(p && p.label) window.onStartupStep(p.pct, p.label, p.status, p.detail);
    if(!p || p.done) break;                       // диагностика закончилась раньше — отлично
    if(Date.now()-t0 > SPLASH_MAX_MS) break;      // ещё идёт — но НЕ ждём её, пускаем в приложение
    await new Promise(r=>setTimeout(r, 120));
  }
  window.onStartupDone([]);   // прячет сплэш и открывает интерфейс; фон продолжит диагностику сам
}

(async function boot(){
  fmark("boot begin -> waitReady");
  await waitReady();
  fmark("waitReady done (bridge ready="+!!(window.pywebview&&window.pywebview.api)+")");
  fflush();   // как только мост готов — сразу сливаем всё накопленное в debug.log
  if(window.pywebview && window.pywebview.api && api().start_diagnostics){
    realStartup();                // реальная стартовая автоматизация (фон + опрос)
  }else{
    mockStartup();                // браузерный превью-режим
  }
})();'''
NEW_RS = '''async function realStartup(){
  fmark("realStartup begin -> start_diagnostics");
  // start_diagnostics НЕ ждём: если вызов не вернётся (гонка бриджа) — не виснем на сплэше.
  try{ const sd=api().start_diagnostics(); if(sd && sd.then) sd.then(()=>fmark("start_diagnostics returned")).catch(()=>{}); }catch(e){}
  const t0=Date.now();
  for(;;){
    let p;
    try{ p=await withTimeout(api().get_startup_progress(), 1200, null); }catch(e){ break; }
    if(p && p.label) window.onStartupStep(p.pct, p.label, p.status, p.detail);
    if(!p || p.done) break;                       // диагностика закончилась раньше — отлично
    if(Date.now()-t0 > SPLASH_MAX_MS) break;      // ещё идёт — но НЕ ждём её, пускаем в приложение
    await new Promise(r=>setTimeout(r, 120));
  }
  window.onStartupDone([]);   // прячет сплэш и открывает интерфейс; фон продолжит диагностику сам
}

(async function boot(){
  fmark("boot begin -> waitReady");
  // Аварийный сторож: если за 9 с старт не завершился — показываем интерфейс принудительно
  // (пусть работает, даже если какой-то вызов API завис). Метка останется в debug.log.
  _bootWatchdog=setTimeout(()=>{
    if(window.__fcBootDone) return;
    try{ if(window.pywebview&&window.pywebview.api&&window.pywebview.api.js_log) window.pywebview.api.js_log("BOOT WATCHDOG: старт не завершился за 9с — показываю UI"); }catch(e){}
    try{ $("#splash").classList.add("hide"); }catch(e){}
    try{ afterStartup(); }catch(e){}
  }, 9000);
  await waitReady();
  fmark("waitReady done (bridge ready="+!!(window.pywebview&&window.pywebview.api)+")");
  fflush();   // как только мост готов — сразу сливаем всё накопленное в debug.log
  // Ранний frameless: полоса перетаскивания (.titlebar-drag) работает уже ВО ВРЕМЯ загрузки.
  try{
    if(window.pywebview && window.pywebview.api && api().is_frameless){
      if(await withTimeout(api().is_frameless(), 1500, false)) document.body.classList.add("frameless");
      fmark("early frameless set");
    }
  }catch(e){}
  if(window.pywebview && window.pywebview.api && api().start_diagnostics){
    realStartup();                // реальная стартовая автоматизация (фон + опрос)
  }else{
    mockStartup();                // браузерный превью-режим
  }
})();'''
if OLD_RS in t:
    t = t.replace(OLD_RS, NEW_RS, 1)
    changed.append("realStartup + boot: таймауты, watchdog, ранний frameless")
else:
    print("ВНИМАНИЕ: блок realStartup/boot не найден")

p.write_text(t, encoding="utf-8", newline="")
print("изменено:", changed or "ничего")
