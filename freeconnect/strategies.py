"""
Загрузка и разрешение стратегий обхода.

Стратегия в strategies.json хранится с плейсхолдерами {BIN}/{LISTS}/{ROOT}.
resolve_args() подставляет реальные абсолютные пути рантайма — получается готовый
список аргументов для winws.exe.
"""
from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from . import paths

# Фолбэк-блобы. winws ПАДАЕТ на старте, если стратегия ссылается на несуществующий
# .bin («could not read ...»), и тогда ВСЕ стратегии становятся «нерабочими». Апстрим
# (Flowseal) перешёл на ЖИВОЙ захват пакетов — ACTIVE_DISCORD_UDP.bin/ACTIVE_GAME_UDP.bin
# создаёт его батник на лету, а ещё ссылается на stun2.bin/quic_initial_4pda.to.bin,
# которых в нашем наборе нет. Наш strategy_update тянет эти ссылки дословно → winws
# не находит файлы. Чтобы не зависеть от того, что напишет апстрим, для КАЖДОГО
# недостающего блоба кладём копию подходящего имеющегося (см. ensure_referenced_blobs).
_FALLBACK_TLS = "tls_clienthello_www_google_com.bin"   # для *tls*-фейков
_FALLBACK_DEFAULT = "quic_initial_dbankcloud_ru.bin"   # для discord/quic/stun/udp-фейков


def _referenced_blobs(*json_paths: Path) -> set[str]:
    """Имена всех .bin, на которые ссылаются стратегии ({BIN}/имя.bin)."""
    refs: set[str] = set()
    for p in json_paths:
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        refs |= set(re.findall(r"\{BIN\}/([A-Za-z0-9_.\-]+\.bin)", text))
    return refs


def ensure_referenced_blobs(log=None) -> int:
    """Создаёт фолбэк-копии для блобов, на которые ссылаются стратегии, но которых нет
    в bin/. Без этого winws не может прочитать файл и падает на старте — и подбор бракует
    ВСЕ стратегии подряд. Возвращает число созданных файлов. Идемпотентно и безопасно:
    существующие блобы не трогаем."""
    log = log or (lambda *_: None)
    bin_dir = paths.BIN_DIR
    if not bin_dir.is_dir():
        return 0
    have = {p.name for p in bin_dir.glob("*.bin")}
    if not have:
        return 0
    custom_json = paths.APP_HOME / "custom_strategies.json"
    made = 0
    for name in sorted(_referenced_blobs(paths.STRATEGIES_JSON, custom_json)):
        if name in have:
            continue
        src = _FALLBACK_TLS if "tls" in name.lower() else _FALLBACK_DEFAULT
        if src not in have:
            src = sorted(have)[0]           # хоть что-то читаемое, лишь бы winws не падал
        try:
            shutil.copy2(bin_dir / src, bin_dir / name)
            have.add(name)
            made += 1
            log(f"blob fallback: {name} <- {src}")
        except OSError as e:
            log(f"blob fallback failed {name}: {e}")
    return made


@dataclass
class Strategy:
    id: str
    name: str
    source_bat: str
    args: list[str] = field(default_factory=list)

    def resolve_args(self, game_filter: bool | None = None,
                     youtube_ws: str | None = None) -> list[str]:
        """Аргументы winws2 (zapret 2.0.0) с подставленными путями и настройками.

        game_filter: покрывать ли игровой трафик (None -> config).
        youtube_ws:  режим YouTube WS (None -> config; по умолчанию ws-disorder).
        """
        bin_dir = str(paths.BIN_DIR).replace("\\", "/")
        lists_dir = str(paths.LISTS_DIR).replace("\\", "/")
        root_dir = str(paths.RUNTIME_DIR).replace("\\", "/")
        lua_dir = str(paths.RUNTIME_DIR / "lua").replace("\\", "/")
        cfg: dict = {}
        try:
            from . import config
            cfg = config.load()
        except Exception:  # noqa: BLE001
            cfg = {}
        if youtube_ws is None:
            youtube_ws = str(cfg.get("youtube_ws") or DEFAULT_YOUTUBE_WS)
        ws_options, ws_profile = youtube_ws_tokens(str(youtube_ws), lua_dir)
        game_tcp, game_udp = game_filter_ports(cfg, force_on=game_filter)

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
                  .replace("{GAME_TCP}", game_tcp)
                  .replace("{GAME_UDP}", game_udp))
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
    # main после 2.0.0 (zapret2 v1.0.9): wssize_fixer вместо wssize-compensate.lua
    options = ["--wf-tcp-empty=1", "--ipcache-hostname=1",
               f"--lua-init=@{lua_dir}/wssize-retry.lua"]
    options += _YT_WS_EXTRA.get(mode, [])
    profile = [
        "--name=GooglevideoWS", "--filter-tcp=443",
        "--hostlist-domains=googlevideo.com", "--payload=all",
        "--lua-desync=wssize_first_retry",
        "--lua-desync=wssize_fixer:wsize=1:scale=1",
        "--payload=tls_client_hello",
    ] + list(_YT_WS_ACTIONS.get(mode, [])) + ["--new"]
    return options, profile


# ------------------------------------------------------------ Game Filter ---
# Как service.bat → Game Filter в zapret 2.0.0: mode = all / tcp / udp + свои диапазоны.
DEFAULT_GAME_RANGE = "1024-65535"
GAME_FILTER_MODES = ("all", "tcp", "udp")


def valid_port_range(text: str) -> str:
    """Проверяет диапазон портов вида '1024-65535' или '1024-1934,1936-65535'.

    Возвращает нормализованную строку или '' — если формат неверный
    (тот же контракт, что validate_game_filter_range в service.bat).
    """
    s = (text or "").replace(" ", "").strip()
    if not s:
        return ""
    for part in s.split(","):
        if not part:
            return ""
        a, sep, b = part.partition("-")
        if not sep:
            a = b = a
        if not (a.isdigit() and b.isdigit()):
            return ""
        if a.startswith("0") or b.startswith("0"):
            return ""
        ia, ib = int(a), int(b)
        if not (1 <= ia <= 65535 and 1 <= ib <= 65535 and ia <= ib):
            return ""
    return s


def game_filter_ports(cfg: dict, force_on: bool | None = None) -> tuple[str, str]:
    """(GAME_TCP, GAME_UDP) для стратегии с учётом режима Game Filter."""
    on = bool(cfg.get("game_filter", False)) if force_on is None else bool(force_on)
    if not on:
        return "12", "12"
    mode = str(cfg.get("game_filter_mode") or "all")
    if mode not in GAME_FILTER_MODES:
        mode = "all"
    tcp = valid_port_range(str(cfg.get("game_filter_tcp_range") or "")) or DEFAULT_GAME_RANGE
    udp = valid_port_range(str(cfg.get("game_filter_udp_range") or "")) or DEFAULT_GAME_RANGE
    if mode == "tcp":
        return tcp, "12"
    if mode == "udp":
        return "12", udp
    return tcp, udp


def _sanitize_args(args: list[str]) -> list[str]:
    """Выкидывает битые токены (артефакты парсинга .bat: каретка ^, неразвёрнутый
    %VAR%). Такой токен winws читает как файл и падает («could not read ^!»).
    Токены самостоятельные (--key=value), поэтому удаление безопасно."""
    out = []
    for a in args:
        if "^" in a or "%" in a:
            continue  # артефакты batch-экранирования (^!) и неразвёрнутые %VAR%
        if a == "--dpi-desync-fake-tls=0x00000000":
            continue  # нулевой fake-tls ломает --dpi-desync-fake-tls-mod (could not mod tls)
        out.append(a)
    return out


def is_zapret2() -> bool:
    """Загружены ли стратегии формата zapret 2.0.0 (winws2)."""
    try:
        return str(json.loads(Path(paths.STRATEGIES_JSON).read_text(encoding="utf-8"))
                   .get("format") or "") == "zapret2"
    except Exception:  # noqa: BLE001
        return False


def load_strategies(path: Path | None = None, include_custom: bool = True) -> list[Strategy]:
    p = path or paths.STRATEGIES_JSON
    data = json.loads(Path(p).read_text(encoding="utf-8"))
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
    return strategies


def get_strategy(strategy_id: str, path: Path | None = None) -> Strategy | None:
    for s in load_strategies(path):
        if s.id == strategy_id:
            return s
    return None
