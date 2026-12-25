# -*- coding: utf-8 -*-
"""Расширение ручек deepsearch под hostfakesplit/multisplit (ALT13 и др.)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
p = ROOT / "freeconnect" / "deepsearch.py"
t = p.read_text(encoding="utf-8")

OLD_K = '''KNOBS: dict[str, list[str]] = {
    "repeats": ["5", "8", "11", "15"],
    "pos":     ["1,midsld", "1,midsld-1", "1,sld+2,midsld+2,endhost-3", "1,2,3"],
}'''
NEW_K = '''KNOBS: dict[str, list[str]] = {
    "repeats": ["5", "8", "11", "15"],
    "pos":     ["1,midsld", "1,midsld-1", "1,sld+2,midsld+2,endhost-3", "1,2,3"],
    "midhost": ["midsld-1", "midsld", "sld+2"],      # hostfakesplit: midhost=...
    "seqovl":  ["1", "681", "717"],                  # multisplit: seqovl=...
    "host":    ["www.google.com", "mail.ru"],        # hostfakesplit: host=...
}'''
if OLD_K in t:
    t = t.replace(OLD_K, NEW_K, 1)
else:
    print("ВНИМАНИЕ: KNOBS не найден")

OLD_M = '''        if _is_tcp_section(sec):
            for i, tok in enumerate(sec):
                if not tok.startswith("--lua-desync="):
                    continue
                if tok.startswith("--lua-desync=fake:") and "repeats" in tcp_knobs:
                    sec[i] = _lua_set(tok, "repeats", tcp_knobs["repeats"])
                elif tok.startswith("--lua-desync=multidisorder:") and "pos" in tcp_knobs:
                    sec[i] = _lua_set(tok, "pos", tcp_knobs["pos"])'''
NEW_M = '''        if _is_tcp_section(sec):
            for i, tok in enumerate(sec):
                if not tok.startswith("--lua-desync="):
                    continue
                if tok.startswith("--lua-desync=fake:") and "repeats" in tcp_knobs:
                    tok = _lua_set(tok, "repeats", tcp_knobs["repeats"])
                if ("multidisorder:" in tok or "multisplit:" in tok) and "pos" in tcp_knobs:
                    tok = _lua_set(tok, "pos", tcp_knobs["pos"])
                if "hostfakesplit" in tok and "midhost" in tcp_knobs and "midhost=" in tok:
                    tok = _lua_set(tok, "midhost", tcp_knobs["midhost"])
                if "hostfakesplit" in tok and "host" in tcp_knobs and "host=" in tok:
                    tok = _lua_set(tok, "host", tcp_knobs["host"])
                if "seqovl=" in tok and "seqovl" in tcp_knobs:
                    tok = _lua_set(tok, "seqovl", tcp_knobs["seqovl"])
                sec[i] = tok'''
if OLD_M in t:
    t = t.replace(OLD_M, NEW_M, 1)
else:
    print("ВНИМАНИЕ: TCP-ветка mutate не найдена")

p.write_text(t, encoding="utf-8", newline="")
print("deepsearch.py: ручки расширены")
