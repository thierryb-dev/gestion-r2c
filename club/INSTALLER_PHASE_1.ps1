param(
    [Parameter(Mandatory=$false)]
    [string]$ProjectRoot = "."
)

$ErrorActionPreference = "Stop"
$SourceRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectRoot = (Resolve-Path $ProjectRoot).Path
$Timestamp = Get-Date -Format "yyyyMMdd-HHmmss"
$BackupRoot = Join-Path $ProjectRoot "sauvegardes_code\phase1-$Timestamp"

New-Item -ItemType Directory -Path $BackupRoot -Force | Out-Null

$items = @(
    "club\domain",
    "club\selectors",
    "club\application",
    "club\services\tenancy.py",
    "club\services\csv_security.py",
    ".github\workflows\django.yml",
    "docs\architecture",
    "README_PHASE_1.md"
)

foreach ($relative in $items) {
    $source = Join-Path $SourceRoot $relative
    $target = Join-Path $ProjectRoot $relative

    if (Test-Path $target) {
        $backup = Join-Path $BackupRoot $relative
        New-Item -ItemType Directory -Path (Split-Path -Parent $backup) -Force | Out-Null
        Copy-Item $target $backup -Recurse -Force
    }

    New-Item -ItemType Directory -Path (Split-Path -Parent $target) -Force | Out-Null
    Copy-Item $source $target -Recurse -Force
}

Write-Host "Phase 1 installée." -ForegroundColor Green
Write-Host "Sauvegarde : $BackupRoot"
Write-Host "Exécutez maintenant : python manage.py check ; python manage.py test"
