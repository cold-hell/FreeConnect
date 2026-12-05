# -*- coding: utf-8 -*-
"""Авто-обновление ядра Telegram при запуске + API и кнопка ручного обновления."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
app = ROOT / "freeconnect" / "app.py"
t = app.read_text(encoding="utf-8")
done = []

# ---------------------------------------------------------------- 1) авто-обновление при старте
OLD = '''            # Обход Telegram: поднимаем прокси при старте, если пользователь его не выключал.
            if self.cfg.get("tg_enabled") and self.tgproxy.available():'''
NEW = '''            # Обход Telegram: сначала обновляем ЯДРО (при запуске, а не в фоне посреди
            # работы), затем поднимаем прокси — чтобы стартовало уже свежее ядро.
            if self.cfg.get("tg_enabled"):
                try:
                    from . import tgws_update
                    up = tgws_update.auto_update(log=_log)
                    if up.get("updated"):
                        _log(f"autoconnect tg: ядро обновлено до {up.get('local')}")
                    elif up.get("error"):
                        _log(f"autoconnect tg: ядро не обновлено — {up.get('error')}")
                except Exception as e:  # noqa: BLE001
                    _log(f"autoconnect tg: авто-обновление ядра сорвалось: {e}")
            # Обход Telegram: поднимаем прокси при старте, если пользователь его не выключал.
            if self.cfg.get("tg_enabled") and self.tgproxy.available():'''
if OLD in t:
    t = t.replace(OLD, NEW, 1)
    done.append("авто-обновление ядра перед стартом прокси")

# ---------------------------------------------------------------- 2) API ручного обновления
ANCHOR = "    def tg_check_core_update(self) -> dict:"
API = '''    def tg_update_core(self) -> dict:
        """Кнопка «Обновить ядро»: скачивает свежее ядро и применяет без переустановки.

        Если прокси Telegram работает — перезапускаем его на новом ядре, чтобы
        человек сразу увидел эффект.
        """
        from . import tgws_update
        before = tgws_update.tgproxy.core_version()
        info = tgws_update.check()
        if info.get("error"):
            _log(f"tg update core: проверка не удалась: {info['error']}")
            return {**self.tg_get_state(), "ok": False,
                    "error": f"Проверить не удалось: {info['error']}"}
        if not info.get("available"):
            self.cfg["tg_core_latest"] = info.get("latest", "")
            self.cfg["tg_core_checked_at"] = time.time()
            config.save(self.cfg)
            return {**self.tg_get_state(), "ok": True,
                    "message": f"Ядро уже актуально ({before})"}
        _log(f"tg update core: ставим {info.get('latest')} (было {before})")
        res = tgws_update.install(info.get("tag") or "", log=_log)
        if not res.get("ok"):
            return {**self.tg_get_state(), "ok": False,
                    "error": f"Обновить не удалось: {res.get('error')}"}
        self.cfg["tg_core_version"] = res.get("version") or before
        self.cfg["tg_core_latest"] = info.get("latest", "")
        self.cfg["tg_core_checked_at"] = time.time()
        config.save(self.cfg)
        restarted = False
        if self.tgproxy.is_running():
            try:
                self.tg_set_enabled(False)
                restarted = bool(self.tg_set_enabled(True).get("ok"))
            except Exception as e:  # noqa: BLE001
                _log(f"tg update core: прокси не перезапустился: {e}")
        message = f"Ядро обновлено: {before} → {self.cfg['tg_core_version']}"
        if restarted:
            message += " (прокси перезапущен)"
        _log("tg update core: " + message)
        return {**self.tg_get_state(), "ok": True, "message": message}

    def tg_check_core_update(self) -> dict:'''
if "def tg_update_core(self)" not in t and ANCHOR in t:
    t = t.replace(ANCHOR, API, 1)
    done.append("API tg_update_core")

app.write_text(t, encoding="utf-8", newline="")

# ---------------------------------------------------------------- 3) UI: кнопка
html = ROOT / "ui" / "index.html"
h = html.read_text(encoding="utf-8")
OLD_BTN = ('<button class="btn" id="tgCoreBtn" style="width:100%;margin-top:8px">'
           'Проверить обновление ядра</button>')
NEW_BTN = (OLD_BTN + '\n        <button class="btn ghost" id="tgCoreUpdateBtn" '
           'style="width:100%;margin-top:8px">Обновить ядро</button>')
if "tgCoreUpdateBtn" not in h and OLD_BTN in h:
    h = h.replace(OLD_BTN, NEW_BTN, 1)
    done.append("кнопка «Обновить ядро»")
html.write_text(h, encoding="utf-8", newline="")

# ---------------------------------------------------------------- 4) JS: обработчик + мок
js = ROOT / "ui" / "app.js"
j = js.read_text(encoding="utf-8")
MOCK = '''  async tg_check_core_update(){ return {...await this.tg_get_state(), ok:true,
    message:"Ядро обхода Telegram актуально (мок)"}; },'''
MOCK_NEW = MOCK + '''
  async tg_update_core(){ return {...await this.tg_get_state(), ok:true,
    message:"Ядро обновлено (мок)"}; },'''
if "tg_update_core(){" not in j and MOCK in j:
    j = j.replace(MOCK, MOCK_NEW, 1)
    done.append("мок API обновления ядра")

HANDLER_ANCHOR = '''$("#tgCheckBtn").onclick=async()=>{'''
HANDLER = '''// Ручное обновление ядра Telegram (скачать и применить без переустановки).
$("#tgCoreUpdateBtn").onclick=async()=>{
  const btn=$("#tgCoreUpdateBtn"), old=btn.textContent;
  btn.disabled=true; btn.textContent="Обновляю ядро…";
  try{
    const r=await api().tg_update_core();
    if(r && r.ok===false){ toast(r.error||"Не удалось обновить ядро","warn"); }
    else if(r){ toast(r.message||"Ядро обновлено","ok"); }
    tgApplyState(r);
  }catch(e){ toast("Не удалось обновить ядро","warn"); }
  finally{ btn.disabled=false; btn.textContent=old; }
};

$("#tgCheckBtn").onclick=async()=>{'''
if 'tgCoreUpdateBtn").onclick' not in j and HANDLER_ANCHOR in j:
    j = j.replace(HANDLER_ANCHOR, HANDLER, 1)
    done.append("JS-обработчик кнопки")
js.write_text(j, encoding="utf-8", newline="")

print("сделано:")
for d in done:
    print("  -", d)
