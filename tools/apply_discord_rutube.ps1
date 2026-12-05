# Пункт 4: фейк Discord -> QUIC-инициализация rutube (как в гайде из обсуждения 18452).
# Плюс добавляем недостающие домены Discord в пользовательский список (он не перезаписывается).
$ErrorActionPreference = 'Continue'
$log = 'C:\fcmini\discord_rutube.log'
New-Item -ItemType Directory -Force -Path 'C:\fcmini' | Out-Null
function Say($m) { $m | Out-File -FilePath $log -Append -Encoding UTF8 }
Remove-Item $log -ErrorAction SilentlyContinue

$bin = 'C:\FreeConnect\runtime\bin'
$disc = Join-Path $bin 'ACTIVE_DISCORD_UDP.bin'
$rut = Join-Path $bin 'quic_initial_rutube_ru.bin'
$bak = Join-Path $bin 'ACTIVE_DISCORD_UDP.bin.discord-orig.bak'

Say ('исходный фейк: ' + (Get-Item $disc).Length + ' б')
Say ('rutube: ' + (Get-Item $rut).Length + ' б')
if (-not (Test-Path $bak)) {
    Copy-Item $disc $bak -Force
    Say ('бэкап создан: ' + (Split-Path $bak -Leaf))
}
Copy-Item $rut $disc -Force
$bytes = [System.IO.File]::ReadAllBytes($disc)
Say ('после замены: ' + $bytes.Length + ' б, QUIC (0xC0): ' + ((($bytes[0] -band 0xC0) -eq 0xC0)))

# домены Discord в пользовательский список
$lst = 'C:\FreeConnect\runtime\lists\list-general-user.txt'
$add = @('discord.tools','airhorn.solutions','airhornbot.com','bigbeans.solutions',
         'watchanimeattheoffice.com','discordapp.io','discordcdn.com')
$lbak = $lst + '.bak-fc'
if (-not (Test-Path $lbak)) { Copy-Item $lst $lbak -Force; Say 'бэкап списка создан' }
$have = @{}
foreach ($line in [System.IO.File]::ReadAllLines($lst)) {
    $s = $line.Trim().ToLower()
    if ($s) { $have[$s] = $true }
}
$new = @($add | Where-Object { -not $have.ContainsKey($_) })
if ($new.Count -gt 0) {
    $text = [System.IO.File]::ReadAllText($lst)
    if (-not $text.EndsWith("`n")) { $text += "`n" }
    $text += (($new -join "`n") + "`n")
    [System.IO.File]::WriteAllText($lst, $text, (New-Object System.Text.UTF8Encoding($false)))
    Say ('добавлено доменов: ' + $new.Count + ' -> ' + ($new -join ', '))
} else {
    Say 'все домены уже были'
}
Say ('строк в списке: ' + ([System.IO.File]::ReadAllLines($lst) | Where-Object { $_.Trim() }).Count)
Say 'готово'
