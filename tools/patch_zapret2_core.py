# -*- coding: utf-8 -*-
"""Перевод резолвера на формат zapret 2.0.0 (winws2): YouTube WS, {LUA}, новые плейсхолдеры."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# ---------------------------------------------------------------- paths.py
p = ROOT / "freeconnect" / "paths.py"
t = p.read_text(encoding="utf-8")
t = t.replace('WINWS_EXE: Path = BIN_DIR / "winws.exe"',
              'WINWS_EXE: Path = BIN_DIR / "winws2.exe"      # ядро zapret2 (2.0.0)', 1)
t = t.replace("Ключевая идея: winws.exe и списки", "Ключевая идея: winws2.exe и списки", 1)
p.write_text(t, encoding="utf-8", newline="")
print("paths.py: WINWS_EXE -> winws2.exe")

# ---------------------------------------------------------------- engine.py
e = ROOT / "freeconnect" / "engine.py"
et = e.read_text(encoding="utf-8")
OLD_KILL = '''def kill_winws() -> None:
    """Останавливает все процессы winws.exe."""
    if not _IS_WIN:
        return
    try:
        _run_hidden(["taskkill", "/F", "/IM", "winws.exe", "/T"])
    except Exception:
        pass'''
NEW_KILL = '''def kill_winws() -> None:
    """Останавливает все процессы обхода (winws2 — zapret2, winws — старый)."""
    if not _IS_WIN:
        return
    for image in ("winws2.exe", "winws.exe"):
        try:
            _run_hidden(["taskkill", "/F", "/IM", image, "/T"])
        except Exception:
            pass'''
if OLD_KILL in et:
    et = et.replace(OLD_KILL, NEW_KILL, 1)
    e.write_text(et, encoding="utf-8", newline="")
    print("engine.py: kill_winws гасит winws2.exe и winws.exe")
else:
    print("engine.py: блок kill_winws не найден (уже изменён?)")

# ---------------------------------------------------------------- strategies.py
s = ROOT / "freeconnect" / "strategies.py"
st = s.read_text(encoding="utf-8")

start = st.find("    def resolve_args(")
end = st.find("def _sanitize_args(")
assert start > 0 and end > start
NEW = '''    def resolve_args(self, game_filter: bool | None = None,
                     youtube_ws: str | None = None) -> list[str]:
        """Аргументы winws2 (zapret 2.0.0) с подставленными путями и настройками.

        game_filter: покрывать ли игровой трафик (None -> config).
        youtube_ws:  режим YouTube WS (None -> config; по умолчанию ws-disorder).
        """
        bin_dir = str(paths.BIN_DIR).replace("\\\\", "/")
        lists_dir = str(paths.LISTS_DIR).replace("\\\\", "/")
        root_dir = str(paths.RUNTIME_DIR).replace("\\\\", "/")
        lua_dir = str(paths.RUNTIME_DIR / "lua").replace("\\\\", "/")
        cfg: dict = {}
        try:
            from . import config
            cfg = config.load()
        except Exception:  # noqa: BLE001
            cfg = {}
        if game_filter is None:
            game_filter = bool(cfg.get("game_filter", False))
        if youtube_ws is None:
            youtube_ws = str(cfg.get("youtube_ws") or DEFAULT_YOUTUBE_WS)
        ws_options, ws_profile = youtube_ws_tokens(str(youtube_ws), lua_dir)
        game_ports = "1024-65535" if game_filter else "12"

        out: list[str] = []
        for a in self.args:
            if a == "{YT_WS_OPTIONS}":
                out.extend(ws_options)
                continue
            if a == "{YT_WS_PROFILE}":
                out.extend(ws_profile)
                continue
            a = (a.replace("{BIN}", bin_dir)
                  .replace("{LISTS}", lists_dir)
                  .replace("{ROOT}", root_dir)
                  .replace("{LUA}", lua_dir)
                  .replace("{GAME_TCP}", game_ports)
                  .replace("{GAME_UDP}", game_ports))
            out.append(a)
        return out


# --------------------------------------------------------------- YouTube WS ---
# Режимы из service.bat zapret 2.0.0 (пункт «YouTube WS»): отдельный профиль
# GooglevideoWS с wssize — «помогает починить прогрузку видео ценой скорости».
YOUTUBE_WS_MODES = ("disabled", "ws-disorder", "ws-disorder2", "ws-fake")
DEFAULT_YOUTUBE_WS = "ws-disorder"

_YT_WS_ACTIONS = {
    "ws-fake": [
        "--lua-desync=fake:blob=gz:tcp_seq=-10000:tcp_ack=-66000:ip_id=zero:repeats=5",
        "--lua-desync=multidisorder:pos=1,midsld:ip_id=zero",
    ],
    "ws-disorder": ["--lua-desync=multidisorder:pos=1,midsld-1:ip_id=zero"],
    "ws-disorder2": ["--lua-desync=multidisorder:pos=1,sld+2,midsld+2,endhost-3:ip_id=zero"],
}
_YT_WS_EXTRA = {"ws-fake": ["--blob=gz:0x00000000"]}


def youtube_ws_tokens(mode: str, lua_dir: str) -> tuple[list[str], list[str]]:
    """(глобальные опции, профиль GooglevideoWS) для выбранного режима."""
    if mode not in YOUTUBE_WS_MODES:
        mode = DEFAULT_YOUTUBE_WS
    if mode == "disabled":
        return [], []
    options = ["--wf-tcp-empty=1", "--ipcache-hostname=1",
               f"--lua-init=@{lua_dir}/wssize-compensate.lua",
               f"--lua-init=@{lua_dir}/wssize-retry.lua"]
    options += _YT_WS_EXTRA.get(mode, [])
    profile = [
        "--name=GooglevideoWS", "--filter-tcp=443",
        "--hostlist-domains=googlevideo.com", "--payload=all",
        "--in-range=-s1", "--lua-desync=wssize_first_retry",
        "--lua-desync=wssize_compensate", "--in-range=x",
        "--lua-desync=wssize:wsize=1:scale=1", "--payload=tls_client_hello",
    ] + list(_YT_WS_ACTIONS.get(mode, [])) + ["--new"]
    return options, profile


'''
st = st[:start] + NEW + st[end:]

# load_strategies: формат + отбраковка старых custom-стратегий (winws 1.x)
old_load = '''    data = json.loads(Path(p).read_text(encoding="utf-8"))
    strategies = []
    for s in data["strategies"]:
        st = Strategy(**s)
        st.args = _sanitize_args(st.args)
        strategies.append(st)
    if include_custom and path is None:
        try:
            from .custom import load_custom  # ленивый импорт: избегаем цикла
            strategies += load_custom()
        except Exception:
            pass
    return strategies'''
new_load = '''    data = json.loads(Path(p).read_text(encoding="utf-8"))
    is_zapret2 = str(data.get("format") or "") == "zapret2"
    strategies = []
    for s in data["strategies"]:
        st = Strategy(**s)
        st.args = _sanitize_args(st.args)
        strategies.append(st)
    if include_custom and path is None:
        try:
            from .custom import load_custom  # ленивый импорт: избегаем цикла
            for st in load_custom():
                # свои стратегии, сохранённые при winws 1.x (--dpi-desync=...), с winws2
                # несовместимы — не подсовываем их в список, чтобы не ломать подбор
                if is_zapret2 and any(a.startswith("--dpi-desync=") for a in st.args):
                    continue
                strategies.append(st)
        except Exception:
            pass
    return strategies'''
if old_load in st:
    st = st.replace(old_load, new_load, 1)
    print("strategies.py: отбраковка legacy custom-стратегий добавлена")
else:
    print("ВНИМАНИЕ: load_strategies не найден для правки")

s.write_text(st, encoding="utf-8", newline="")
print("strategies.py: resolve_args переписан под zapret2 + YouTube WS")
