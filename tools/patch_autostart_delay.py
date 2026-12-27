# -*- coding: utf-8 -*-
"""autostart.py: добавить /DELAY 0000:20 к задаче ONLOGON."""
from pathlib import Path

p = Path(r"C:\Users\Pavel Durov\Desktop\work\deepseek\FreeConnect\freeconnect\autostart.py")
t = p.read_text(encoding="utf-8")
old = '            "/TR", f\'"{exe}" --tray\', "/SC", "ONLOGON", "/RL", "HIGHEST", "/F",'
new = ('            "/TR", f\'"{exe}" --tray\', "/SC", "ONLOGON", "/RL", "HIGHEST",\n'
       '            # задержка 20 с после входа: даём системе/сети/WebView2 подняться,\n'
       '            # иначе на холодном старте автовключение может не успеть\n'
       '            "/DELAY", "0000:20", "/F",')
if old in t:
    p.write_text(t.replace(old, new, 1), encoding="utf-8", newline="")
    print("autostart.py: /DELAY 0000:20 добавлен")
else:
    print("НЕ НАЙДЕН блок set_enabled")
