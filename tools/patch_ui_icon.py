# -*- coding: utf-8 -*-
"""UI: убрать текст статуса и кнопку «Обновить списки», поставить иконку обновления.

Иконка — та же, что в модалке «Выбрать вручную» (класс .strat-refresh), только
рядом с тумблером «Покрывать игровой трафик».
"""
from pathlib import Path

root = Path(__file__).resolve().parents[1]

SVG = ('<svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor"><path '
       'd="M12 4V1L8 5l4 4V6c3.31 0 6 2.69 6 6 0 1.01-.25 1.97-.7 2.8l1.46 1.46'
       'C19.54 15.03 20 13.57 20 12c0-4.42-3.58-8-8-8zm0 14c-3.31 0-6-2.69-6-6 '
       '0-1.01.25-1.97.7-2.8L5.24 7.74C4.46 8.97 4 10.43 4 12c0 4.42 3.58 8 8 8v3'
       'l4-4-4-4v3z"/></svg>')

# ---------- index.html ----------
h = root / "ui" / "index.html"
t = h.read_text(encoding="utf-8")

# 1) убрать блок со статусом и кнопкой
OLD_BLOCK = '''
      <!-- Игровой фильтр: без STUN-фейка и списка ipset европейские серверы не
           открываются. Показываем состояние и даём обновить списки. -->
      <div class="settings-row" id="gameRow">
        <div class="settings-label">Игровой фильтр<small id="gameStatus">проверяю…</small></div>
        <button class="btn ghost small" id="btnGameUpdate" title="Обновить список подсетей (как Update IPSet List в zapret)">Обновить списки</button>
      </div>'''
if OLD_BLOCK in t:
    t = t.replace(OLD_BLOCK, "", 1)
    print("index.html: блок статуса убран")
else:
    print("index.html: блока статуса нет")

# 2) иконка обновления в строке игрового тумблера
OLD_ROW = '''      <label class="toggle-row">
        <span>Покрывать игровой трафик<small class="toggle-sub">обход и для игр (порты 1024-65535). Включай, если играешь</small></span>
        <span class="switch"><input type="checkbox" id="optGameFilter"><span class="slider"></span></span>
      </label>'''
NEW_ROW = '''      <label class="toggle-row">
        <span>Покрывать игровой трафик<small class="toggle-sub">обход и для игр (порты 1024-65535). Включай, если играешь</small></span>
        <span class="row-controls">
          <button class="strat-refresh" id="btnGameUpdate" aria-label="Обновить списки" title="Обновить списки подсетей для игрового обхода">''' + SVG + '''</button>
          <span class="switch"><input type="checkbox" id="optGameFilter"><span class="slider"></span></span>
        </span>
      </label>'''
if 'id="btnGameUpdate"' not in t or 'class="row-controls"' not in t:
    if OLD_ROW not in t:
        raise SystemExit("не найдена строка игрового тумблера")
    t = t.replace(OLD_ROW, NEW_ROW, 1)
    print("index.html: иконка добавлена в строку тумблера")
else:
    print("index.html: иконка уже на месте")

h.write_text(t, encoding="utf-8", newline="")

# ---------- app.js: убрать рендер статуса ----------
j = root / "ui" / "app.js"
js = j.read_text(encoding="utf-8")

js = js.replace('''    renderGameStatus(s.game_status);
''', "")
# выкинуть функцию целиком
start = js.find("// Состояние игрового фильтра")
if start != -1:
    end = js.find("async function loadSettings(){", start)
    if end != -1:
        js = js[:start] + js[end:]
print("app.js: рендер статуса убран:", "renderGameStatus" not in js)
# в обработчике кнопки убрать вызов renderGameStatus
js = js.replace('      if(r&&r.settings) renderGameStatus(r.settings.game_status);\n', "")
j.write_text(js, encoding="utf-8", newline="")

# ---------- style.css ----------
c = root / "ui" / "style.css"
css = c.read_text(encoding="utf-8")
if ".row-controls" not in css:
    css += """
/* Иконка обновления рядом с тумблером в строке настроек */
.row-controls{display:flex;align-items:center;gap:10px;flex:none}
"""
    c.write_text(css, encoding="utf-8", newline="")
    print("style.css: .row-controls добавлен")
else:
    print("style.css: .row-controls уже есть")
