# Диагностика Dota 2: с кем говорит игра и попадают ли эти адреса под обход.
#
# Запускать ПРАВАМИ АДМИНИСТРАТОРА, желательно во время матча (или сразу после
# выкидывания). Скрипт 2 минуты собирает сетевые соединения Dota 2 / Steam и
# проверяет каждый адрес: входит ли он в ipset (значит обход его трогает) и не
# исключён ли он (Steam/Dota-режим, CDN Steam).
#
# Ничего не меняет: только читает сетевые таблицы и файлы списков.
# Результат: C:\fcmini\dota-probe.txt

$ErrorActionPreference = 'Continue'
$out = 'C:\fcmini\dota-probe.txt'
New-Item -ItemType Directory -Force -Path 'C:\fcmini' | Out-Null

function Say($m) { $m | Out-File -FilePath $out -Append -Encoding UTF8 }

# --- самоподъём прав -------------------------------------------------------
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) {
    Start-Process -FilePath 'powershell.exe' -Verb RunAs -ArgumentList '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$PSCommandPath`""
    return
}

Remove-Item $out -ErrorAction SilentlyContinue
Say ("=== диагностика Dota 2 — " + (Get-Date).ToString('dd.MM.yyyy HH:mm:ss') + " ===")
Say ("winws запущен: " + [bool](Get-Process -Name winws -ErrorAction SilentlyContinue))
Say ("Dota 2 запущена: " + [bool](Get-Process -Name dota2 -ErrorAction SilentlyContinue))
Say ("Steam запущен: " + [bool](Get-Process -Name steam -ErrorAction SilentlyContinue))
Say ""

# --- списки ----------------------------------------------------------------
$lists = 'C:\FreeConnect\runtime\lists'
$ipset = @()
$exclude = @()
if (Test-Path (Join-Path $lists 'ipset-all.txt')) {
    $ipset = Get-Content (Join-Path $lists 'ipset-all.txt') -Encoding UTF8 |
        Where-Object { $_.Trim() -and -not $_.Trim().StartsWith('#') } | ForEach-Object { $_.Trim() }
}
if (Test-Path (Join-Path $lists 'ipset-exclude-user.txt')) {
    $exclude = Get-Content (Join-Path $lists 'ipset-exclude-user.txt') -Encoding UTF8 |
        Where-Object { $_.Trim() -and -not $_.Trim().StartsWith('#') } | ForEach-Object { $_.Trim() }
}
Say ("подсетей в ipset: " + $ipset.Count + " | исключений: " + $exclude.Count)

function To-Int([string]$ip) {
    $parts = $ip.Split('.')
    if ($parts.Count -ne 4) { return $null }
    try {
        return ([int64]$parts[0] -shl 24) + ([int64]$parts[1] -shl 16) + ([int64]$parts[2] -shl 8) + [int64]$parts[3]
    } catch { return $null }
}

function In-Nets($ip, $nets) {
    $ipInt = To-Int $ip
    if ($null -eq $ipInt) { return $false }
    foreach ($n in $nets) {
        $cidr = $n.Split('/')
        if ($cidr.Count -ne 2) { continue }
        if ($cidr[0].Contains(':')) { continue }        # IPv6 пропускаем
        $netInt = To-Int $cidr[0]
        if ($null -eq $netInt) { continue }
        $bits = [int]$cidr[1]
        if ($bits -lt 0 -or $bits -gt 32) { continue }
        $mask = if ($bits -eq 0) { [int64]0 } else { ([int64]0xFFFFFFFF -shl (32 - $bits)) -band 0xFFFFFFFF }
        if (($ipInt -band $mask) -eq ($netInt -band $mask)) { return $true }
    }
    return $false
}

# --- сбор соединений -------------------------------------------------------
Say ""
Say "Собираю соединения 2 минуты. Не закрывай окно; можешь играть."
$seen = @{}
$end = (Get-Date).AddSeconds(120)
while ((Get-Date) -lt $end) {
    foreach ($c in (Get-NetUDPEndpoint -ErrorAction SilentlyContinue)) {
        if (-not $c.RemoteAddress -or $c.RemoteAddress -eq '0.0.0.0' -or $c.RemoteAddress -eq '::') { continue }
        if ($c.RemotePort -lt 1024) { continue }
        $key = "$($c.RemoteAddress):$($c.RemotePort)"
        if ($seen.ContainsKey($key)) { continue }
        $procName = ''
        try { $procName = (Get-Process -Id $c.OwningProcess -ErrorAction Stop).ProcessName } catch { }
        if ($procName -notmatch '^(dota2|steam|steamwebhelper|steamservice|cs2)$') { continue }
        $seen[$key] = [pscustomobject]@{ Proto = 'UDP'; Proc = $procName; Remote = $c.RemoteAddress; Port = $c.RemotePort }
    }
    foreach ($c in (Get-NetTCPConnection -ErrorAction SilentlyContinue)) {
        if ($c.State -ne 'Established') { continue }
        if ($c.RemotePort -lt 1024) { continue }
        $key = "$($c.RemoteAddress):$($c.RemotePort)"
        if ($seen.ContainsKey($key)) { continue }
        $procName = ''
        try { $procName = (Get-Process -Id $c.OwningProcess -ErrorAction Stop).ProcessName } catch { }
        if ($procName -notmatch '^(dota2|steam|steamwebhelper|steamservice|cs2)$') { continue }
        $seen[$key] = [pscustomobject]@{ Proto = 'TCP'; Proc = $procName; Remote = $c.RemoteAddress; Port = $c.RemotePort }
    }
    Start-Sleep -Milliseconds 700
}

Say ""
Say ("найдено соединений: " + $seen.Count)
Say ""
Say ("{0,-5} {1,-14} {2,-18} {3,-7} {4,-12} {5}" -f 'PROTO', 'ПРОЦЕСС', 'АДРЕС', 'ПОРТ', 'В IPSET', 'ИСКЛЮЧЁН (обход не трогает)')
foreach ($row in ($seen.Values | Sort-Object Proc, Remote)) {
    $inSet = In-Nets $row.Remote $ipset
    $excl = In-Nets $row.Remote $exclude
    Say ("{0,-5} {1,-14} {2,-18} {3,-7} {4,-12} {5}" -f $row.Proto, $row.Proc, $row.Remote, $row.Port, $inSet, $excl)
}

Say ""
Say "КАК ЧИТАТЬ:"
Say "  В IPSET = True  и ИСКЛЮЧЁН = False  -> этот адрес обход ТРОГАЕТ (десинк применяется)"
Say "  В IPSET = False                      -> обход этот адрес не трогает"
Say "  ИСКЛЮЧЁН = True                      -> адрес в списке исключений (наш Steam/Dota-режим)"
Say ""
Say "готово — файл можно закрывать"
Write-Host ""
Write-Host "Готово. Результат в C:\fcmini\dota-probe.txt" -ForegroundColor Green
Write-Host "Можно закрывать окно." -ForegroundColor Green
