# -*- coding: utf-8 -*-
"""index.html: новая вёрстка настроек (группы, единая колонка контролов) + CSS."""
from pathlib import Path

ROOT = Path(r"C:\Users\Pavel Durov\Desktop\work\deepseek\FreeConnect")
html = ROOT / "ui" / "index.html"
t = html.read_text(encoding="utf-8")

start = t.find('<!-- Модалка настроек -->')
end = t.find('<!-- Окно VPN для Discord')
assert start > 0 and end > start, "не найдены границы модалки настроек"

NEW = '''  <!-- Модалка настроек -->
  <div class="modal" id="settingsModal">
    <div class="modal-card">
      <div class="modal-head">
        <div class="modal-title">Настройки</div>
        <button class="icon-btn" id="closeSettings">✕</button>
      </div>
      <div class="modal-body">

        <!-- ============ Обход и игры ============ -->
        <div class="settings-group">
          <div class="settings-group-title">Обход и игры</div>
          <label class="toggle-row">
            <span>Запускать при старте Windows</span>
            <span class="switch"><input type="checkbox" id="optAutostart"><span class="slider"></span></span>
          </label>
          <!-- Игровой фильтр. Кнопка обновления списков стоит ОТДЕЛЬНО от <label>:
               внутри label любой клик по ней переключал тумблер. -->
          <div class="toggle-row toggle-row-with-btn">
            <label class="toggle-text" for="optGameFilter">
              <span>Покрывать игровой трафик</span>
              <small class="toggle-sub">обход и для игр (порты 1024-65535). Включай, если играешь</small>
            </label>
            <button class="strat-refresh" id="btnGameUpdate" aria-label="Обновить списки"
                    title="Обновить списки подсетей для игрового обхода"><svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor"><path d="M12 4V1L8 5l4 4V6c3.31 0 6 2.69 6 6 0 1.01-.25 1.97-.7 2.8l1.46 1.46C19.54 15.03 20 13.57 20 12c0-4.42-3.58-8-8-8zm0 14c-3.31 0-6-2.69-6-6 0-1.01.25-1.97.7-2.8L5.24 7.74C4.46 8.97 4 10.43 4 12c0 4.42 3.58 8 8 8v3l4-4-4-4v3z"/></svg></button>
            <label class="switch"><input type="checkbox" id="optGameFilter"><span class="slider"></span></label>
          </div>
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
            <div class="settings-ctl">
              <input class="input" id="inpGameTcpRange" placeholder="TCP-порты" inputmode="numeric">
              <input class="input" id="inpGameUdpRange" placeholder="UDP-порты" inputmode="numeric">
            </div>
          </div>
          <!-- IPSet-фильтр (zapret 2.0.0): loaded / none / any — как service.bat → IPSet Filter -->
          <div class="settings-row">
            <div class="settings-label">IPSet-фильтр
              <small>loaded — по списку; none — не трогать IP (если игры ломаются); any — все IP (временно)</small>
            </div>
            <select class="select" id="selIpsetMode">
              <option value="loaded">loaded</option>
              <option value="none">none</option>
              <option value="any">any</option>
            </select>
          </div>
          <!-- Steam/Dota без обхода: Valve и Akamai исключаются из десинка. -->
          <label class="toggle-row">
            <span>Steam и Dota без обхода<small class="toggle-sub">если Dota теряет связь со Steam или не грузит историю — оставь включённым; FACEIT это не затрагивает</small></span>
            <span class="switch"><input type="checkbox" id="optSteamPassthrough" checked><span class="slider"></span></span>
          </label>
        </div>

        <!-- ============ YouTube ============ -->
        <div class="settings-group">
          <div class="settings-group-title">YouTube</div>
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
        </div>

        <!-- ============ Фейки ============ -->
        <div class="settings-group">
          <div class="settings-group-title">Фейки — замена пакетов-обманок</div>
          <!-- Замена активных фейков: аналог «Replace active fakes» в zapret. -->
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
        </div>

        <!-- ============ Стабильность и сеть ============ -->
        <div class="settings-group">
          <div class="settings-group-title">Стабильность и сеть</div>
          <label class="toggle-row">
            <span>Авто-восстановление связи<small class="toggle-sub">следит за Discord, YouTube и живостью голоса в звонке — при обрыве сам переключит стратегию</small></span>
            <span class="switch"><input type="checkbox" id="optMonitor" checked><span class="slider"></span></span>
          </label>
          <label class="toggle-row">
            <span>Точная проверка голоса<small class="toggle-sub">при создании своей стратегии попросит зайти в голосовой канал Discord и подтвердить, что голос реально подключился — без ложных «работает»</small></span>
            <span class="switch"><input type="checkbox" id="optVoiceConfirm"><span class="slider"></span></span>
          </label>
          <label class="toggle-row">
            <span>Шифровать DNS (DNS-over-HTTPS)<small class="toggle-sub">провайдер не видит и не подменяет DNS-запросы. Включи, если сайт не открывается даже с обходом</small></span>
            <span class="switch"><input type="checkbox" id="optDoh"><span class="slider"></span></span>
          </label>
          <div class="settings-note" id="dohNote" style="display:none;color:#ff8a6a">Не удалось включить DNS-over-HTTPS — проверь интернет и что порт 53 свободен.</div>
          <!-- hosts (как service.bat → Update Hosts File): веб-Телеграм + голос Discord -->
          <div class="settings-row">
            <div class="settings-label">Hosts: Telegram и голос Discord
              <small>прописать рабочие IP (как «Update Hosts File» в zapret) — помогает веб-Телеграму и голосовому чату</small>
            </div>
            <div class="settings-ctl">
              <button class="btn ghost small" id="btnHostsApply">Обновить hosts</button>
            </div>
          </div>
        </div>

        <!-- ============ Дополнительно ============ -->
        <div class="settings-group">
          <div class="settings-group-title">Дополнительно</div>
          <!-- Продвинутое: вход в отдельное окно VPN-для-Discord -->
          <button class="settings-entry" id="openVpn">
            <span class="se-main">VPN для Discord<small class="toggle-sub">гнать весь Discord через твой VPN (VLESS/Hysteria2) — когда провайдер душит голос и обход не держит</small></span>
            <span class="se-arrow">›</span>
          </button>
          <!-- Продвинутое: вход в отдельное окно соединения Telegram -->
          <button class="settings-entry" id="openTg">
            <span class="se-main">Соединение Telegram<small class="toggle-sub">стабильная связь без VPN — локальный прокси через веб-канал Telegram, с резервом Cloudflare</small></span>
            <span class="se-arrow">›</span>
          </button>
          <!-- Продвинутое: свои сайты в обход (пользовательский hostlist) -->
          <button class="settings-entry" id="openSites">
            <span class="se-main">Свои сайты в обход<small class="toggle-sub">добавь домены, которые режет провайдер — они попадут под обход наравне с Discord/YouTube</small></span>
            <span class="se-arrow">›</span>
          </button>

          <button class="btn ghost" id="replayTour" style="width:100%;margin-top:10px">Показать обучение снова</button>
          <button class="btn ghost" id="sendLogs" style="width:100%;margin-top:8px">Собрать логи для поддержки</button>
          <div class="settings-note" id="logsNote">winws.exe часто ложно определяется антивирусом — это нормально для обхода блокировок.</div>
          <div class="settings-foot">
            <span id="appVersion">FreeConnect</span>
            <button class="link-btn" id="checkUpdate">Проверить обновления</button>
          </div>
        </div>
      </div>
    </div>
  </div>

'''
t = t[:start] + NEW + t[end:]
html.write_text(t, encoding="utf-8", newline="")
print("index.html: настройки перевёрстаны")

# ------------------------------------------------------------------ CSS
css = ROOT / "ui" / "style.css"
c = css.read_text(encoding="utf-8")

# 1) hero: не сжимать меньше контента (иначе бейджи наезжают на чипы)
OLD_HERO = ".hero{flex:1;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:26px}"
NEW_HERO = ".hero{flex:1 0 auto;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:20px;padding:4px 0}"
if OLD_HERO in c:
    c = c.replace(OLD_HERO, NEW_HERO, 1)
    print("css: hero flex:1 0 auto")
else:
    print("ВНИМАНИЕ: .hero не найден")

# 2) группы настроек + единая колонка контролов (вставляем после .select-правил)
ANCHOR = ".select:hover,.select:focus{border-color:var(--accent)}"
ADD = ANCHOR + '''
/* --- Настройки: группы и единая колонка контролов (селекты/поля/кнопки) --- */
.settings-group{padding:1px 0 5px}
.settings-group + .settings-group{margin-top:8px;padding-top:13px;border-top:1px solid rgba(255,255,255,.07)}
.settings-group-title{font-size:10.5px;font-weight:700;letter-spacing:1.1px;text-transform:uppercase;
  color:var(--accent2);opacity:.85;margin:0 0 3px}
.settings-group .toggle-row:last-child,
.settings-group .settings-row:last-child{padding-bottom:5px}
.settings-ctl{flex:0 0 auto;width:200px;display:flex;flex-direction:column;gap:6px;align-items:stretch}
.settings-ctl .input{width:100%;box-sizing:border-box;height:34px;padding:7px 10px}
.settings-row .select{width:200px;max-width:200px;height:34px;padding:7px 10px}
.settings-row .settings-label small{max-width:230px}
.settings-ctl .btn.small{width:100%;padding:10px 14px;transform:translateY(-2px)}'''
if ".settings-group{" not in c and ANCHOR in c:
    c = c.replace(ANCHOR, ADD, 1)
    print("css: группы настроек добавлены")
else:
    print("ВНИМАНИЕ: css-якорь .select:hover не найден или уже есть")
css.write_text(c, encoding="utf-8", newline="")
