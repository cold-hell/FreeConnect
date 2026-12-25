# -*- coding: utf-8 -*-
"""Починить .iss (построчно): убрать блок, вставленный в комментарий [Setup]."""
from pathlib import Path

p = Path(r"C:\Users\Pavel Durov\Desktop\work\deepseek\FreeConnect\installer\FreeConnect.iss")
lines = p.read_text(encoding="utf-8-sig").splitlines()

# ищем строку-комментарий с "двойной старт" и строку "[Run]). Перезапуск..."
start = next(i for i, l in enumerate(lines) if "двойной старт" in l)
end = next(i for i, l in enumerate(lines) if l.startswith("[Run]). "))
print("start", start + 1, "end", end + 1)
good = "; двойной старт (RM + " + lines[end]
print("good:", good[:80])
lines[start:end + 1] = [good]

text = "\n".join(lines) + "\n"
p.write_text(text, encoding="utf-8-sig", newline="")
print("repaired; has InstallDelete:", "[InstallDelete]" in text)
