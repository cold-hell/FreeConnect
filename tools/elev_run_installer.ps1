# Запуск установщика с правами администратора в обычной сессии + лог Inno.
# Нужен, чтобы понять, на каком шаге падает установщик (лог Inno пишется в TEMP).
$ErrorActionPreference = 'Continue'
$out = 'C:\fcmini\elev_run.log'
function Say($m) { $m | Out-File -FilePath $out -Append -Encoding UTF8 }
Remove-Item $out -ErrorAction SilentlyContinue

$setup = 'C:\Users\Pavel Durov\Desktop\work\deepseek\FreeConnect\installer\Output\FreeConnect-Setup.exe'
$log = 'C:\fcmini\inno.log'
Remove-Item $log -ErrorAction SilentlyContinue
Say ("старт, " + (Get-Date).ToString('HH:mm:ss'))
Say ("процесс elevated: " + ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator))
Say ("TEMP для установщика: " + $env:TEMP)

$err = $null
try {
    $p = Start-Process -FilePath $setup -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", ("/LOG=" + $log), "/DIR=E:\FreeConnect" -PassThru -ErrorAction Stop
    $p.WaitForExit(180000) | Out-Null
    Say ("exit: " + $p.ExitCode)
} catch {
    Say ("ошибка запуска: " + $_.Exception.Message)
}
Say ("лог Inno создан: " + (Test-Path $log))
if (Test-Path $log) {
    Say "---- хвост лога ----"
    Get-Content $log -Tail 25 | ForEach-Object { Say $_ }
}
Say ("папка E:\FreeConnect\FreeConnect.exe изменён: " + (Get-Item 'E:\FreeConnect\FreeConnect.exe' -ErrorAction SilentlyContinue).LastWriteTime)
Say "готово"
