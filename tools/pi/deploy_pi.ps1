# Bringt den lokalen Stand per SSH auf den Raspberry Pi und startet LabControl dort neu.
# Geht direkt PC -> Pi (Bare-Repo ~/labcontrol.git am Pi), nicht ueber GitHub.
#
#   powershell -File tools\pi\deploy_pi.ps1 -PiHost <IP oder Name des Pi> [-User labcontrol] [-Key <ssh-schluessel>]
#              [-Canflash <Ordner mit tools/canflash ...>]
#
# -Canflash (1.0.9, PI-100 a): kopiert das Werkzeug-Paket aus neXtBSW (tools/canflash mit Nachbarmodulen, recordcrc,
# nxconfig-Teil, projects/...) nach ~/nextbsw-tools am Pi (ersetzt den alten Stand). Der Stand (erste Zeile einer
# STAND.txt im Paket, sonst der Commit, falls der Ordner ein Git-Arbeitsbaum ist) steht danach in
# ~/nextbsw-tools/STAND.txt und in jedem Flash-Ergebnis. Paket bauen (neXtBSW, TOOL-422):
#   python tools/canflash/canflash.py runtime-files --copy-to <Ordner> --project <projekt>/project.yaml --layout <build>
# Schluessel gehoeren NICHT in das Paket -- die legt der Nutzer selbst ab (~/.local/share/neXtBSW/keys, Rechte 600).
param(
    [Parameter(Mandatory = $true)][string]$PiHost,
    [string]$User = "labcontrol",
    [string]$Key = "$env:USERPROFILE\.ssh\labpi_ed25519",
    [string]$Branch = "master",
    [string]$Canflash = ""
)
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$ssh = "ssh -i `"$($Key -replace '\\','/')`" -o BatchMode=yes"

$dirty = git -C $repo status --porcelain --untracked-files=no
if ($dirty) { Write-Warning "Nicht committete Aenderungen werden NICHT uebertragen:`n$dirty" }

$env:GIT_SSH_COMMAND = $ssh
git -C $repo push -q "ssh://$User@$PiHost/home/$User/labcontrol.git" "${Branch}:master"
if ($LASTEXITCODE -ne 0) { throw "git push zum Pi fehlgeschlagen" }
# update_pi.sh vom PC mitschicken: gilt so schon beim ersten Mal und immer in der neuen Fassung
# (CR und BOM entfernen, die Windows-Arbeitskopie hat CRLF)
Get-Content -Raw (Join-Path $PSScriptRoot "update_pi.sh") |
    & ssh -i $Key -o BatchMode=yes "$User@$PiHost" "tr -d '\r' | sed '1s/^\xEF\xBB\xBF//' | bash -s"
if ($LASTEXITCODE -ne 0) { throw "Update am Pi fehlgeschlagen" }

if ($Canflash) {
    $source = (Resolve-Path $Canflash).Path
    if (-not (Test-Path (Join-Path $source "tools\canflash\canflash.py"))) { throw "$source enthaelt kein tools\canflash\canflash.py" }
    $keys = Get-ChildItem -Path $source -Recurse -File -Include *.key -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -ne "nextbsw-insecure-test.key" }
    if ($keys) { throw "Das Paket enthaelt Schluesseldateien -- nicht kopiert:`n$($keys.FullName -join "`n")" }
    # Stand: eine STAND.txt im Paket (Paket aus 'canflash.py runtime-files', kein Git-Ordner) geht vor dem Commit
    $given = Join-Path $source "STAND.txt"
    if (Test-Path $given) { $commit = (Get-Content $given -TotalCount 1).Trim() }
    else {
        $commit = git -C $source rev-parse --short HEAD 2>$null
        if ($LASTEXITCODE -ne 0 -or -not $commit) { $commit = "unbekannt" }
    }
    $stage = Join-Path $env:TEMP "nextbsw-tools-stage"
    if (Test-Path $stage) { Remove-Item -Recurse -Force $stage }
    New-Item -ItemType Directory $stage | Out-Null
    Copy-Item -Recurse -Path (Join-Path $source "*") -Destination $stage -Exclude ".git", ".venv", "__pycache__"
    "neXtBSW $commit, kopiert $(Get-Date -Format 'yyyy-MM-dd HH:mm') von $env:COMPUTERNAME" |
        Out-File -Encoding ascii (Join-Path $stage "STAND.txt")
    $tar = Join-Path $env:TEMP "nextbsw-tools.tar"
    tar -cf $tar -C $stage --exclude "__pycache__" .
    if ($LASTEXITCODE -ne 0) { throw "tar fehlgeschlagen" }
    & scp -i $Key -o BatchMode=yes -q $tar "${User}@${PiHost}:/tmp/nextbsw-tools.tar"
    if ($LASTEXITCODE -ne 0) { throw "scp zum Pi fehlgeschlagen" }
    & ssh -i $Key -o BatchMode=yes "$User@$PiHost" ("rm -rf ~/nextbsw-tools.new && mkdir ~/nextbsw-tools.new && " +
        "tar -xf /tmp/nextbsw-tools.tar -C ~/nextbsw-tools.new && rm -rf ~/nextbsw-tools && " +
        "mv ~/nextbsw-tools.new ~/nextbsw-tools && rm -f /tmp/nextbsw-tools.tar && cat ~/nextbsw-tools/STAND.txt")
    if ($LASTEXITCODE -ne 0) { throw "Werkzeug-Paket am Pi nicht ausgepackt" }
    Remove-Item -Recurse -Force $stage, $tar
}
