# -*- coding: utf-8 -*-
"""Инструментируем старт JS: fmark -> js_log (debug.log) + детектор FRAME_GAP."""
from pathlib import Path

p = Path(r"C:\Users\Pavel Durov\Desktop\work\deepseek\FreeConnect\ui\app.js")
t = p.read_text(encoding="utf-8")

OLD = '''function fmark(_m){}   // диагностика зависания снята (баг найден и исправлен)
function fflush(){}'''
NEW = '''const FC_MARKS=[]; let _fcSent=0; let _fcLastFrame=0;
function fmark(m){
  try{
    const t=Math.round(performance.now());
    FC_MARKS.push(t+"ms "+m);
    if(window.pywebview&&window.pywebview.api&&window.pywebview.api.js_log){
      try{ window.pywebview.api.js_log("BOOT "+t+"ms "+m); _fcSent=FC_MARKS.length; }catch(_){}
    }
  }catch(_){}
}
function fflush(){
  try{
    if(window.pywebview&&window.pywebview.api&&window.pywebview.api.js_log){
      for(let i=_fcSent;i<FC_MARKS.length;i++) window.pywebview.api.js_log("BOOT "+FC_MARKS[i]);
      _fcSent=FC_MARKS.length;
    }
  }catch(_){}
}
(function frameWatch(){
  function tick(ts){
    try{
      if(_fcLastFrame && ts-_fcLastFrame>1500){
        const g=Math.round(ts-_fcLastFrame);
        if(window.pywebview&&window.pywebview.api&&window.pywebview.api.js_log)
          window.pywebview.api.js_log("FRAME_GAP "+g+"ms");
      }
      _fcLastFrame=ts;
    }catch(_){}
    try{ requestAnimationFrame(tick); }catch(_){}
  }
  try{ requestAnimationFrame(tick); }catch(_){}
})();'''
if OLD in t:
    t = t.replace(OLD, NEW, 1)
    print("fmark включён")
else:
    print("ВНИМАНИЕ: стаб fmark не найден")

# метка завершения afterStartup: после блока авто-обучения (конец функции)
OLD_END = '''    if(!isOnboarded()) setTimeout(()=>startTour(false), 700);
  }'''
NEW_END = '''    if(!isOnboarded()) setTimeout(()=>startTour(false), 700);
    fmark("afterStartup done");
  }'''
if 'fmark("afterStartup done")' not in t and OLD_END in t:
    t = t.replace(OLD_END, NEW_END, 1)
    print("метка afterStartup done добавлена")

p.write_text(t, encoding="utf-8", newline="")
