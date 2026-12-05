# Повышенные права: проверяем сохранение фейков так, как это делает приложение.
# Запускается с админом, пишет отчёт в C:\fcmini\fakes_test.txt
$ErrorActionPreference = 'Continue'
$out = 'C:\fcmini\fakes_test.txt'
New-Item -ItemType Directory -Force -Path 'C:\fcmini' | Out-Null
$py = 'E:\FreeConnect\_internal\python.exe'
if (-not (Test-Path $py)) { $py = 'C:\Users\Pavel Durov\Desktop\work\deepseek\FreeConnect\.venv\Scripts\python.exe' }

$code = @'
import sys
sys.path.insert(0, r"E:\FreeConnect\_internal")
from freeconnect import config, fakes, strategies
lines = []
def add(s):
    lines.append(s)

before = config.load()
add("было: discord=%r game=%r" % (before.get("fake_discord"), before.get("fake_game_udp")))
st = fakes.save("stun.bin", "quic_initial_www_google_com.bin")
add("после save: discord=%r game=%r" % (st["discord"], st["game"]))
base = next(s for s in strategies.load_strategies(include_custom=False) if s.name == "FAKE TLS AUTO")
args = base.resolve_args(game_filter=True)
hits = [a.rsplit("/", 1)[-1] for a in args if "fake-discord" in a or "fake-stun" in a or "fake-unknown-udp" in a]
add("фейки в аргументах winws: %s" % hits)
fakes.save("", "")
st2 = fakes.state()
add("после сброса: discord=%r game=%r" % (st2["discord"], st2["game"]))
try:
    open(r"C:\fcmini\fakes_test.txt", "w", encoding="utf-8").write("\n".join(lines))
except Exception as e:
    pass
'@

$tmp = 'C:\fcmini\fakes_test.py'
Set-Content -Path $tmp -Value $code -Encoding UTF8
try {
    $p = Start-Process -FilePath $py -ArgumentList $tmp -PassThru -WindowStyle Hidden
    $p.WaitForExit(120000) | Out-Null
    ('exit=' + $p.ExitCode) | Out-File -FilePath 'C:\fcmini\fakes_exit.txt' -Encoding UTF8
} catch {
    ('ошибка запуска: ' + $_.Exception.Message) | Out-File -FilePath 'C:\fcmini\fakes_exit.txt' -Encoding UTF8
}
