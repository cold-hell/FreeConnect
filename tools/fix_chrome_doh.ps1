# Chrome: вернуть «Защищённый DNS» в автоматический режим (был принудительный Cloudflare DoH).
# Нужно, чтобы Chrome работал без обхода: с "mode":"secure" он всегда ходит в DoH,
# а этот эндпоинт у провайдера режется — Chrome не резолвит вообще ничего.
$ErrorActionPreference = 'Continue'
$log = 'C:\fcmini\chrome_doh.log'
New-Item -ItemType Directory -Force -Path 'C:\fcmini' | Out-Null
function Say($m) { $m | Out-File -FilePath $log -Append -Encoding UTF8 }
Remove-Item $log -ErrorAction SilentlyContinue

$ls = Join-Path $env:LOCALAPPDATA 'Google\Chrome\User Data\Local State'
Say ("файл: " + $ls + " | есть: " + (Test-Path $ls))

# закрыть Chrome
Get-Process -Name chrome -ErrorAction SilentlyContinue | ForEach-Object { try { $_.CloseMainWindow() | Out-Null } catch { } }
Start-Sleep -Seconds 4
Get-Process -Name chrome -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Seconds 2
Say ("Chrome процессов после закрытия: " + ((Get-Process -Name chrome -ErrorAction SilentlyContinue | Measure-Object).Count))

if (Test-Path $ls) {
    try {
        $raw = [System.IO.File]::ReadAllText($ls)
        $json = $raw | ConvertFrom-Json
        $doh = $json.dns_over_https
        if ($null -ne $doh) { Say ("было: mode=" + $doh.mode + " templates=" + $doh.templates) }
        # бэкап
        $bak = $ls + '.freeconnect.bak'
        if (-not (Test-Path $bak)) { Copy-Item $ls $bak -Force; Say "бэкап сделан" }
        if ($null -ne $doh -and $doh.mode -eq 'secure') {
            $doh.mode = 'automatic'
            $json.dns_over_https = $doh
            $out = $json | ConvertTo-Json -Depth 40 -Compress
            [System.IO.File]::WriteAllText($ls, $out, (New-Object System.Text.UTF8Encoding($false)))
            Say "записано: mode=automatic"
        } else {
            Say "режим не secure — не меняю"
        }
        # проверка
        $chk = ([System.IO.File]::ReadAllText($ls) | ConvertFrom-Json).dns_over_https
        Say ("после: mode=" + $chk.mode + " templates=" + $chk.templates)
    } catch {
        Say ("ошибка: " + $_.Exception.Message)
    }
}

# запустить Chrome обратно
$exe = Join-Path $env:ProgramFiles 'Google\Chrome\Application\chrome.exe'
if (Test-Path $exe) { Start-Process -FilePath $exe | Out-Null; Say "Chrome запущен" }
Say "готово"
