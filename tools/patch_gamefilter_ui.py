# -*- coding: utf-8 -*-
"""index.html: вставить блок Game Filter mode + ranges перед блоком IPSet-фильтра."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
p = ROOT / "ui" / "index.html"
t = p.read_text(encoding="utf-8")

if "selGameFilterMode" not in t:
    lines = t.splitlines(keepends=True)
    idx = None
    for i, l in enumerate(lines):
        if "IPSet-" in l and "loaded" in l:
            idx = i
            break
    if idx is None:
        print("НЕ НАЙДЕН якорь IPSet")
    else:
        indent = lines[idx][:len(lines[idx]) - len(lines[idx].lstrip())]
        ROWS = [
            f"{indent}<!-- Режим Game Filter (zapret 2.0.0): TCP и UDP / только UDP / только TCP + свои диапазоны -->\n",
            f"{indent}<div class=\"settings-row\">\n",
            f"{indent}  <div class=\"settings-label\">Режим игрового фильтра\n",
            f"{indent}    <small>какие порты покрывать, когда «Покрывать игровой трафик» включён</small>\n",
            f"{indent}  </div>\n",
            f"{indent}  <select class=\"select\" id=\"selGameFilterMode\">\n",
            f"{indent}    <option value=\"all\">TCP и UDP</option>\n",
            f"{indent}    <option value=\"udp\">только UDP</option>\n",
            f"{indent}    <option value=\"tcp\">только TCP</option>\n",
            f"{indent}  </select>\n",
            f"{indent}</div>\n",
            f"{indent}<div class=\"settings-row\">\n",
            f"{indent}  <div class=\"settings-label\">Диапазоны портов\n",
            f"{indent}    <small>через запятую: 1024-65535 или 1024-1934,1936-65535</small>\n",
            f"{indent}  </div>\n",
            f"{indent}  <div style=\"display:flex;gap:6px;flex-wrap:wrap\">\n",
            f"{indent}    <input class=\"input\" id=\"inpGameTcpRange\" placeholder=\"TCP: 1024-65535\" style=\"width:130px\" inputmode=\"numeric\">\n",
            f"{indent}    <input class=\"input\" id=\"inpGameUdpRange\" placeholder=\"UDP: 1024-65535\" style=\"width:130px\" inputmode=\"numeric\">\n",
            f"{indent}  </div>\n",
            f"{indent}</div>\n",
        ]
        lines[idx:idx] = ROWS
        p.write_text("".join(lines), encoding="utf-8", newline="")
        print("index.html: Game Filter rows вставлены (строка", idx + 1, ")")
else:
    print("уже есть")
