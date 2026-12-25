# -*- coding: utf-8 -*-
"""Починить .iss: восстановить комментарий и вставить [InstallDelete] перед [Run]."""
from pathlib import Path

p = Path(r"C:\Users\Pavel Durov\Desktop\work\deepseek\FreeConnect\installer\FreeConnect.iss")
t = p.read_text(encoding="utf-8-sig")

broken = (
    "  ; двойной старт (RM + [InstallDelete]\n"
    "  ; Inno не удаляет файлы, которых нет в новом списке: прошлые версии рантайма\n"
    "  ; (удалённые фейки, старые lua) оставались в _internal\\runtime и снова\n"
    "  ; «воскресали» в C:\\FreeConnect\\runtime через provision-missing. Чистим папку\n"
    "  ; перед копированием новой.\n"
    '  Type: filesandordirs; Name: "{app}\\_internal\\runtime"\n'
    "\n"
    "  [Run]). Перезапуск делает трамплин из приложения (чистое"
)
good = "  ; двойной старт (RM + [Run]). Перезапуск делает трамплин из приложения (чистое"
print("broken found:", broken in t)
if broken in t:
    t = t.replace(broken, good, 1)

lines = t.splitlines(keepends=True)
print("line with [Run]:", [(i + 1, repr(l)) for i, l in enumerate(lines) if l.strip() == "[Run]"])
if "[InstallDelete]" not in t:
    idx = next(i for i, l in enumerate(lines) if l.strip() == "[Run]")
    block = [
        "[InstallDelete]\n",
        "; Inno не удаляет файлы, которых нет в новом списке: прошлые версии рантайма\n",
        "; (удалённые фейки, старые lua) оставались в _internal\\runtime и снова\n",
        "; «воскресали» в C:\\FreeConnect\\runtime через provision-missing. Чистим папку\n",
        "; перед копированием новой.\n",
        'Type: filesandordirs; Name: "{app}\\_internal\\runtime"\n',
        "\n",
    ]
    lines[idx:idx] = block
    t = "".join(lines)
    print("inserted before line", idx + 1)

p.write_text(t, encoding="utf-8-sig", newline="")
print("written")
