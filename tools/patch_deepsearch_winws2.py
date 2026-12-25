# -*- coding: utf-8 -*-
"""Порт deepsearch (мутации стратегий) на zapret 2.0.0 (winws2 / --lua-desync)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
p = ROOT / "freeconnect" / "deepsearch.py"
t = p.read_text(encoding="utf-8")

start = t.find("# Значения «ручек» для перебора.")
end = t.find("# Разнообразные базы-структуры")
assert start > 0 and end > start, "якоря KNOBS не найдены"

NEW = '''# ------------------------------------------------------------------ zapret 2.0.0
# Ручки мутации для winws2 (--lua-desync=...). Значения — из стратегий 2.0.0.
#   repeats — сколько раз повторять fake-пакет (--lua-desync=fake:...:repeats=N);
#   pos     — точки разрыва multidisorder (--lua-desync=multidisorder:pos=...);
#   urepeats — то же для голосовой UDP-секции Discord;
#   ufake   — blob-имя фейка в голосовой секции (ACTIVE_DISCORD → другой блоб).
KNOBS: dict[str, list[str]] = {
    "repeats": ["5", "8", "11", "15"],
    "pos":     ["1,midsld", "1,midsld-1", "1,sld+2,midsld+2,endhost-3", "1,2,3"],
}
UDP_KNOBS: dict[str, list[str]] = {
    "urepeats": ["4", "8", "12"],
    "ufake":    ["quic_steamcomm", "quic_rutube", "stun", "quic_google2"],
}


def _split_sections(args: list[str]) -> list[list[str]]:
    sections, cur = [], []
    for a in args:
        if a == "--new":
            sections.append(cur)
            cur = []
        else:
            cur.append(a)
    sections.append(cur)
    return sections


def _join_sections(sections: list[list[str]]) -> list[str]:
    out: list[str] = []
    for i, sec in enumerate(sections):
        if i:
            out.append("--new")
        out.extend(sec)
    return out


def _lua_set(token: str, key: str, value: str) -> str:
    """Меняет параметр key=... внутри --lua-desync=... (или добавляет его в конец)."""
    parts = token.split(":")
    key_eq = key + "="
    for i, part in enumerate(parts):
        if part.startswith(key_eq):
            parts[i] = key_eq + value
            return ":".join(parts)
    parts.append(key_eq + value)
    return ":".join(parts)


def _is_tcp_section(section: list[str]) -> bool:
    return any(t.startswith("--filter-tcp") for t in section)


def _is_voice_udp_section(section: list[str]) -> bool:
    """Голосовая UDP-секция Discord: есть --filter-udp и l7-фильтр discord/stun."""
    has_udp = any(t.startswith("--filter-udp") for t in section)
    has_l7 = any(t.startswith("--filter-l7") and ("discord" in t or "stun" in t)
                 for t in section)
    return has_udp and has_l7


def mutate(base_args: list[str], knobs: dict[str, str]) -> list[str]:
    """Применяет ручки winws2: TCP-ручки к TCP-секциям, UDP-ручки — к голосовой.

    TCP-секции: repeats меняет `--lua-desync=fake:...:repeats=N`, pos — значение
    `pos=` в `--lua-desync=multidisorder:...`.
    Голосовая секция Discord: urepeats — repeats у fake-токенов, ufake — blob
    `ACTIVE_DISCORD` заменяется на другой блоб (ACTIVE_DISCORD и т.п.).
    Остальные секции не трогаем.
    """
    tcp_knobs = {k: v for k, v in knobs.items() if k in KNOBS}
    udp_knobs = {k: v for k, v in knobs.items() if k in UDP_KNOBS}
    sections = _split_sections(base_args)
    for sec in sections:
        if _is_tcp_section(sec):
            for i, tok in enumerate(sec):
                if not tok.startswith("--lua-desync="):
                    continue
                if tok.startswith("--lua-desync=fake:") and "repeats" in tcp_knobs:
                    sec[i] = _lua_set(tok, "repeats", tcp_knobs["repeats"])
                elif tok.startswith("--lua-desync=multidisorder:") and "pos" in tcp_knobs:
                    sec[i] = _lua_set(tok, "pos", tcp_knobs["pos"])
        elif udp_knobs and _is_voice_udp_section(sec):
            for i, tok in enumerate(sec):
                if not tok.startswith("--lua-desync=fake:"):
                    continue
                if "urepeats" in udp_knobs:
                    tok = _lua_set(tok, "repeats", udp_knobs["urepeats"])
                if "ufake" in udp_knobs and "blob=ACTIVE_DISCORD" in tok:
                    tok = tok.replace("blob=ACTIVE_DISCORD", "blob=" + udp_knobs["ufake"])
                sec[i] = tok
    return _join_sections(sections)


'''
t = t[:start] + NEW + t[end:]
p.write_text(t, encoding="utf-8", newline="")
print("deepsearch.py: KNOBS/mutate переписаны под winws2")

# ---- снять блокировку deep search в app.py
a = ROOT / "freeconnect" / "app.py"
at = a.read_text(encoding="utf-8")
OLD = '''    def start_deep_search(self) -> None:
        if self._searching:
            return
        # Глубокая генерация стратегий работает с аргументами winws 1.x (--dpi-desync).
        # Со стратегиями zapret 2.0.0 (winws2, --lua-desync) она несовместима —
        # временно выключена, чтобы не плодить заведомо битые свои стратегии.
        try:
            from . import strategies as _st
            if _st.is_zapret2():
                self._push("onError", "Глубокая генерация стратегий пока недоступна "
                                      "на ядре zapret 2.0 — используйте обычный поиск.")
                return
        except Exception:  # noqa: BLE001
            pass
        self._searching = True'''
NEW_APP = '''    def start_deep_search(self) -> None:
        if self._searching:
            return
        self._searching = True'''
if OLD in at:
    at = at.replace(OLD, NEW_APP, 1)
    a.write_text(at, encoding="utf-8", newline="")
    print("app.py: deep search снова включён")
else:
    print("ВНИМАНИЕ: блокировка deep search не найдена (возможно уже снята)")
