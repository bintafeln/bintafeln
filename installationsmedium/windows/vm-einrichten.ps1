# Richtet die virtuelle Maschine von bintafeln in VirtualBox ein (aufgerufen von bintafeln-setup.exe,
# als angemeldeter Benutzer). Eine vorhandene Maschine "bintafeln" wird nie ersetzt: Darin liegen Daten.
$ErrorActionPreference = 'Stop'
Start-Transcript -Path (Join-Path $env:TEMP 'bintafeln-einrichten.log') | Out-Null

$name = 'bintafeln'
$vbox = Join-Path $env:ProgramFiles 'Oracle\VirtualBox\VBoxManage.exe'

function Invoke-VBox {
    # Meldungen auf stderr (z. B. der Fortschritt beim Import) sind kein Fehler, nur der Rückgabewert zählt
    $ErrorActionPreference = 'Continue'
    $ausgabe = & $vbox @args 2>&1 | ForEach-Object { "$_" }
    if ($LASTEXITCODE -ne 0) { throw "VBoxManage $($args -join ' '): $($ausgabe -join ' ')" }
    $ausgabe
}

function New-Verknuepfung([string]$Pfad, [string]$Ziel, [string]$Argumente) {
    $v = (New-Object -ComObject WScript.Shell).CreateShortcut($Pfad)
    $v.TargetPath = $Ziel
    $v.Arguments = $Argumente
    $v.WindowStyle = 7
    $v.Save()
}

try {
    $vorhanden = @(Invoke-VBox list vms) -match ('^"' + $name + '" ')
    if (-not $vorhanden) {
        Invoke-VBox import (Join-Path $PSScriptRoot 'bintafeln-vm.ova') --vsys 0 --vmname $name

        # Direkt ins eigene Netz, über die Netzwerkkarte, die auch Windows fürs Internet benutzt
        $weg = Get-NetRoute -DestinationPrefix '0.0.0.0/0' |
            Sort-Object { $_.RouteMetric + $_.InterfaceMetric } | Select-Object -First 1
        $karte = (Get-NetAdapter -InterfaceIndex $weg.InterfaceIndex).InterfaceDescription
        Invoke-VBox modifyvm $name --nic1 bridged --bridgeadapter1 $karte
    }

    # Mit Windows starten, ohne Fenster
    New-Verknuepfung (Join-Path ([Environment]::GetFolderPath('Startup')) 'bintafeln.lnk') `
        $vbox "startvm $name --type headless"
    $symbol = Join-Path $PSScriptRoot 'bintafeln.ico'
    Set-Content -Path (Join-Path ([Environment]::GetFolderPath('Desktop')) 'bintafeln.url') -Encoding Default -Value @(
        '[InternetShortcut]', 'URL=http://bintafeln.local/', "IconFile=$symbol", 'IconIndex=0')

    # "separate": Das Fenster lässt sich schließen, bintafeln läuft im Hintergrund weiter
    $laeuft = @(Invoke-VBox list runningvms) -match ('^"' + $name + '" ')
    if (-not $laeuft) { Invoke-VBox startvm $name --type separate }
    $ergebnis = 0
} catch {
    Write-Output "FEHLER: $_"
    $ergebnis = 1
}
Stop-Transcript | Out-Null
exit $ergebnis
