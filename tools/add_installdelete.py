# -*- coding: utf-8 -*-
"""Вставить [InstallDelete] перед настоящей секцией [Run]."""
from pathlib import Path

p = Path(r"C:\Users\Pavel Durov\Desktop\work\deepseek\FreeConnect\installer\FreeConnect.iss")
lines = p.read_text(encoding="utf-8-sig").splitlines(keepends=True)
if any(l.strip() == "[InstallDelete]" for l in lines):
    print("уже есть")
else:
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
    p.write_text("".join(lines), encoding="utf-8-sig", newline="")
    print("вставлено перед строкой", idx + 1)
