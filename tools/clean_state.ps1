# Чистка состояния машины от экспериментальных версий (нужен админ).
# 1) убрать наш блок из hosts
# 2) убрать лишние ключи из config.json (game_udp_mode, hosts_mode)
$ErrorActionPreference = 'Continue'
$log = 'C:\fcmini\clean.log'
New-Item -ItemType Directory -Force -Path 'C:\fcmini' | Out-Null
function Say($m) { $m | Out-File -FilePath $log -Append -Encoding UTF8 }

# --- hosts ---
$hosts = Join-Path $env:SystemRoot 'System32\drivers\etc\hosts'
try {
    $text = [System.IO.File]::ReadAllText($hosts)
    $lines = $text -split "`r?`n"
    $out = New-Object System.Collections.Generic.List[string]
    $inside = $false
    $removed = 0
    foreach ($ln in $lines) {
        $s = $ln.Trim()
        if ($s -eq '# >>> FreeConnect hosts >>>') { $inside = $true; continue }
        if ($s -eq '# <<< FreeConnect hosts <<<') { $inside = $false; continue }
        if ($inside) { $removed++; continue }
        $out.Add($ln)
    }
    [System.IO.File]::WriteAllText($hosts, ($out -join "`r`n"), (New-Object System.Text.UTF8Encoding($false)))
    Say "hosts: убрано строк $removed"
} catch {
    Say "hosts: ошибка $($_.Exception.Message)"
}

# --- config.json ---
$cfg = 'C:\FreeConnect\config.json'
try {
    $json = [System.IO.File]::ReadAllText($cfg) | ConvertFrom-Json
    $json.PSObject.Properties.Remove('game_udp_mode')
    $json.PSObject.Properties.Remove('hosts_mode')
    if ($json.PSObject.Properties.Name -contains 'game_filter') { $json.game_filter = $false }
    ($json | ConvertTo-Json -Depth 8) | Set-Content -Path $cfg -Encoding UTF8
    Say "config: лишние ключи убраны, game_filter=false"
} catch {
    Say "config: ошибка $($_.Exception.Message)"
}

# --- закрыть приложение, чтобы оно не переписало конфиг ---
& taskkill.exe /F /IM FreeConnect.exe /T 2>$null | Out-Null
& taskkill.exe /F /IM winws.exe /T 2>$null | Out-Null
Say "готово"
