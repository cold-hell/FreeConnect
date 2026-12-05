# Пункт 5: исключения для Steam (issue 7328).
# 1) CDN Steam (146.75.0.0/16) -> ipset-exclude-user.txt: обход перестаёт лезть в CDN.
# 2) Домены Steam -> list-exclude-user.txt: их не трогаем hostlist-десинком.
# Файлы -user специально: их не перезаписывает обновление списков.
$ErrorActionPreference = 'Continue'
$log = 'C:\fcmini\steam_exclude.log'
New-Item -ItemType Directory -Force -Path 'C:\fcmini' | Out-Null
function Say($m) { $m | Out-File -FilePath $log -Append -Encoding UTF8 }
Remove-Item $log -ErrorAction SilentlyContinue

$lists = 'C:\FreeConnect\runtime\lists'
$ipsetUser = Join-Path $lists 'ipset-exclude-user.txt'
$listUser = Join-Path $lists 'list-exclude-user.txt'

function Add-Lines($path, $items) {
    $bak = $path + '.bak-fc'
    if (-not (Test-Path $bak)) { Copy-Item $path $bak -Force; Say ('бэкап: ' + (Split-Path $bak -Leaf)) }
    $have = @{}
    foreach ($l in [System.IO.File]::ReadAllLines($path)) {
        $s = $l.Trim().ToLower()
        if ($s) { $have[$s] = $true }
    }
    $new = @($items | Where-Object { -not $have.ContainsKey($_.ToLower()) })
    if ($new.Count -eq 0) { Say ('  ' + (Split-Path $path -Leaf) + ': всё уже было'); return }
    $text = [System.IO.File]::ReadAllText($path)
    if (-not $text.EndsWith("`n")) { $text += "`n" }
    $text += (($new -join "`n") + "`n")
    [System.IO.File]::WriteAllText($path, $text, (New-Object System.Text.UTF8Encoding($false)))
    Say ('  ' + (Split-Path $path -Leaf) + ': добавлено ' + $new.Count)
}

# 1) CDN Steam
Add-Lines $ipsetUser @('146.75.0.0/16')

# 2) Домены Steam (только стемовские, без широких CDN вроде akamaized.net)
Add-Lines $listUser @(
    's.team','steam.tv','steam-api.com','steam-chat.com','steamcommunity.com',
    'steamcontent.com','steamdeck.com','steamgames.com','steampowered.com',
    'steamserver.net','steamstatic.com','steamusercontent.com','underlords.com',
    'valvesoftware.com','cdn.steamusercontent.com','cloud.steampowered.com',
    'api.steampowered.com','lancache.steamcontent.com'
)

Say ('ipset-exclude-user строк: ' + ([System.IO.File]::ReadAllLines($ipsetUser) | Where-Object { $_.Trim() }).Count)
Say ('list-exclude-user строк: ' + ([System.IO.File]::ReadAllLines($listUser) | Where-Object { $_.Trim() }).Count)
Say 'готово'
