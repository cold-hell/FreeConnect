# Чистка дублей ярлыков и остатков старых тестовых сборок.
# НЕ трогаем: E:\FreeConnect (установка), C:\FreeConnect (данные/рантайм),
# меню Пуск группу Inno (ProgramData\...\Programs\FreeConnect).
$ErrorActionPreference = 'Continue'
$log = 'C:\fc-clean.log'
function Say($m) { $m | Out-File -FilePath $log -Append -Encoding UTF8 }
Remove-Item $log -ErrorAction SilentlyContinue

# 1) общий ярлык на рабочем столе (вёл на старую сборку C:\fc-final)
$pubLnk = 'C:\Users\Public\Desktop\FreeConnect.lnk'
if (Test-Path $pubLnk) {
    $t = (New-Object -ComObject WScript.Shell).CreateShortcut($pubLnk).TargetPath
    Say ("общий ярлык вёл на: " + $t)
    Remove-Item $pubLnk -Force
    Say ("удалён: " + (-not (Test-Path $pubLnk)))
}

# 2) лишний ярлык в пользовательском меню Пуск (его создал мой тестовый установщик;
#    основной ярлык лежит в группе ProgramData\...\FreeConnect\)
$userMenu = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\FreeConnect.lnk'
if (Test-Path $userMenu) {
    $t = (New-Object -ComObject WScript.Shell).CreateShortcut($userMenu).TargetPath
    Say ("пользовательский ярлык Пуск вёл на: " + $t)
    Remove-Item $userMenu -Force
    Say ("удалён: " + (-not (Test-Path $userMenu)))
}

# 3) старая тестовая установка C:\fc-final
if (Test-Path 'C:\fc-final') {
    $size = [math]::Round((Get-ChildItem 'C:\fc-final' -Recurse -File -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum / 1MB, 1)
    Say ("C:\fc-final: " + $size + " МБ - удаляю")
    Remove-Item 'C:\fc-final' -Recurse -Force -ErrorAction SilentlyContinue
    Say ("C:\fc-final удалена: " + (-not (Test-Path 'C:\fc-final')))
}
Say "готово"
