# -*- coding: utf-8 -*-
"""app.py + UI: кнопка «Обновить hosts» (Telegram web + голос Discord)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
changed = []

# ---------------------------------------------------------------- app.py
a = ROOT / "freeconnect" / "app.py"
t = a.read_text(encoding="utf-8")
ANCHOR = '    def set_game_filter_mode(self, mode: str = "all") -> dict:'
API = '''    def apply_hosts(self) -> dict:
        """Обновляет hosts (как service.bat → Update Hosts File): веб-Телеграм + голос Discord.

        Сначала свежий список из репозитория zapret (.service/hosts), при неудаче —
        встроенный из data/hosts-zapret.txt. Свои записи не трогаем, добавляем блок
        между маркерами; перед первой правкой — бэкап hosts.fc-backup.
        """
        try:
            from . import hosts
            entries: list[str] = []
            src = ""
            try:
                entries = hosts.fetch()
                src = "github"
            except Exception as e:  # noqa: BLE001
                _log(f"hosts: не скачался свежий список ({type(e).__name__}) — беру встроенный")
            if not entries:
                entries = hosts.bundled(_bundle_base() / "data")
                src = "bundle"
            if not entries:
                return {"ok": False, "error": "не удалось получить список hosts"}
            res = hosts.apply(entries, log=_log)
            res["source"] = src
            if res.get("ok"):
                _log(f"hosts: применено {res['entries']} записей (источник: {src})")
            return res
        except Exception as e:  # noqa: BLE001
            _log(f"hosts apply error: {e}")
            return {"ok": False, "error": str(e)}

    def hosts_status(self) -> dict:
        try:
            from . import hosts
            return hosts.state()
        except Exception as e:  # noqa: BLE001
            return {"applied": False, "entries": 0, "error": str(e)}

    def remove_hosts(self) -> dict:
        try:
            from . import hosts
            return hosts.remove(log=_log)
        except Exception as e:  # noqa: BLE001
            _log(f"hosts remove error: {e}")
            return {"ok": False, "error": str(e)}

    def set_game_filter_mode(self, mode: str = "all") -> dict:'''
if "def apply_hosts(self)" not in t and ANCHOR in t:
    t = t.replace(ANCHOR, API, 1)
    changed.append("app.py: apply_hosts/hosts_status/remove_hosts")
a.write_text(t, encoding="utf-8", newline="")

# ---------------------------------------------------------------- index.html
h = ROOT / "ui" / "index.html"
ht = h.read_text(encoding="utf-8")
if "btnHostsApply" not in ht:
    lines = ht.splitlines(keepends=True)
    idx = None
    for i, l in enumerate(lines):
        if "Режим Game Filter (zapret 2.0.0)" in l:
            idx = i
            break
    if idx is None:
        print("ВНИМАНИЕ: якорь Game Filter не найден")
    else:
        ind = lines[idx][:len(lines[idx]) - len(lines[idx].lstrip())]
        rows = [
            f"{ind}<!-- hosts (как service.bat → Update Hosts File): веб-Телеграм + голос Discord -->\n",
            f"{ind}<div class=\"settings-row\">\n",
            f"{ind}  <div class=\"settings-label\">Hosts: Telegram и голос Discord\n",
            f"{ind}    <small>прописать рабочие IP (как «Update Hosts File» в zapret) — помогает веб-Телеграму и голосовому чату</small>\n",
            f"{ind}  </div>\n",
            f"{ind}  <button class=\"btn ghost small\" id=\"btnHostsApply\">Обновить hosts</button>\n",
            f"{ind}</div>\n",
        ]
        lines[idx:idx] = rows
        h.write_text("".join(lines), encoding="utf-8", newline="")
        changed.append("index.html: кнопка hosts")

# ---------------------------------------------------------------- app.js
j = ROOT / "ui" / "app.js"
jt = j.read_text(encoding="utf-8")
ANCN = '  if($("#selGameFilterMode")) $("#selGameFilterMode").onchange=async(e)=>{'
HND = '''  if($("#btnHostsApply")) $("#btnHostsApply").onclick=async()=>{
    const btn=$("#btnHostsApply"); if(btn) btn.disabled=true;
    try{
      const r=await api().apply_hosts();
      if(r && r.ok===false){ toast(r.error||"Не удалось обновить hosts","warn"); }
      else { toast("hosts обновлён: "+r.entries+" записей ("+(r.source||"")+")","ok"); }
    }catch(err){ toast("Не удалось обновить hosts","warn"); }
    finally{ if(btn) btn.disabled=false; }
  };
''' + ANCN
if "btnHostsApply" not in jt and ANCN in jt:
    jt = jt.replace(ANCN, HND, 1)
    changed.append("app.js: обработчик hosts")
MOCK = "  async set_game_filter_mode(m){ this._gfMode=m; return {...await this.get_settings(), ok:true, game_filter_mode:m}; },"
MOCK_ADD = MOCK + "\n  async apply_hosts(){ return {ok:true, entries:59, source:'bundle'}; },"
if "apply_hosts" not in jt and MOCK in jt:
    jt = jt.replace(MOCK, MOCK_ADD, 1)
    changed.append("app.js: мок apply_hosts")
j.write_text(jt, encoding="utf-8", newline="")
print("изменено:", changed or "ничего")
