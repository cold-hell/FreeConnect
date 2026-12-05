# Живая проверка DoH на этой машине: включить, проверить резолв, выключить и
# убедиться, что DNS вернулся РОВНО прежним. Запускать с правами администратора.
$ErrorActionPreference = 'Continue'
$out = 'C:\fcmini\doh-live.txt'
New-Item -ItemType Directory -Force -Path 'C:\fcmini' | Out-Null
function Say($m) { $m | Out-File -FilePath $out -Append -Encoding UTF8 }
Remove-Item $out -ErrorAction SilentlyContinue

$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) {
    Start-Process -FilePath 'powershell.exe' -Verb RunAs -ArgumentList '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$PSCommandPath`""
    return
}

$py = 'C:\Users\Pavel Durov\Desktop\work\deepseek\FreeConnect\.venv\Scripts\python.exe'
$script = 'C:\Users\Pavel Durov\Desktop\work\deepseek\FreeConnect\tmp-diag\doh_live.py'
New-Item -ItemType Directory -Force -Path 'C:\Users\Pavel Durov\Desktop\work\deepseek\FreeConnect\tmp-diag' | Out-Null

@'
import socket
import sys
import time
sys.path.insert(0, r"C:\Users\Pavel Durov\Desktop\work\deepseek\FreeConnect")
from freeconnect import doh

lines = []
def add(s):
    lines.append(str(s))

adapter = doh.get_active_adapter()
before = doh.get_dns(adapter) if adapter else []
add(f"адаптер: {adapter}")
add(f"DNS до включения: {before}")

mgr = doh.DoHManager(log=lambda m: add("  log: " + m))
ok = mgr.start()
add(f"start() -> {ok}, active={mgr.active}")
after = doh.get_dns(adapter) if adapter else []
add(f"DNS после включения: {after}")

try:
    t0 = time.perf_counter()
    ip = socket.gethostbyname("www.youtube.com")
    add(f"резолв www.youtube.com через DoH-прокси: {ip} ({(time.perf_counter()-t0)*1000:.0f} мс)")
except Exception as e:
    add(f"резолв НЕ удался: {type(e).__name__}: {e}")

add(f"состояние-маркер на диске: {doh.state_path().exists()}")
mgr.stop()
restored = doh.get_dns(adapter) if adapter else []
add(f"DNS после выключения: {restored}")
add(f"вернулся прежний: {sorted(restored) == sorted(before)}")
add(f"маркер удалён: {not doh.state_path().exists()}")
try:
    add(f"резолв после отката: {socket.gethostbyname('www.youtube.com')}")
except Exception as e:
    add(f"резолв после отката НЕ удался: {type(e).__name__}: {e}")

open(r"C:\fcmini\doh-live.txt", "w", encoding="utf-8").write("\n".join(lines))
'@ | Set-Content -Path $script -Encoding UTF8

try {
    $p = Start-Process -FilePath $py -ArgumentList $script -PassThru -WindowStyle Hidden -Wait
    ('python exit=' + $p.ExitCode) | Out-File -FilePath 'C:\fcmini\doh-live-exit.txt' -Encoding UTF8
} catch {
    ('ошибка запуска: ' + $_.Exception.Message) | Out-File -FilePath 'C:\fcmini\doh-live-exit.txt' -Encoding UTF8
}
