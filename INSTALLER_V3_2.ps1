param(
    [Parameter(Mandatory=$false)]
    [string]$ProjectRoot = "."
)

$ErrorActionPreference = "Stop"
$SourceRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$Timestamp = Get-Date -Format "yyyyMMdd-HHmmss"
$BackupRoot = Join-Path $ProjectRoot "sauvegardes_code\v3_2-$Timestamp"

New-Item -ItemType Directory -Force -Path $BackupRoot | Out-Null

if (Test-Path (Join-Path $ProjectRoot "db.sqlite3")) {
    Copy-Item (Join-Path $ProjectRoot "db.sqlite3") (Join-Path $BackupRoot "db.sqlite3")
}

$Files = @(
    "club\forms.py",
    "club\views.py",
    "club\urls.py",
    "club\tests.py",
    "club\services\__init__.py",
    "club\services\adhesions.py",
    "club\templates\club\liste_saisons.html",
    "club\templates\club\preparer_saison_suivante.html",
    "docs\PARCOURS_SAISON.md"
)

foreach ($RelativePath in $Files) {
    $Source = Join-Path $SourceRoot $RelativePath
    $Destination = Join-Path $ProjectRoot $RelativePath
    if (Test-Path $Destination) {
        $BackupDestination = Join-Path $BackupRoot $RelativePath
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $BackupDestination) | Out-Null
        Copy-Item $Destination $BackupDestination -Force
    }
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $Destination) | Out-Null
    Copy-Item $Source $Destination -Force
}

Write-Host "Fichiers installés. Sauvegarde : $BackupRoot"
Write-Host "Exécutez maintenant :"
Write-Host "python manage.py check"
Write-Host "python manage.py migrate"
Write-Host "python manage.py makemigrations club --check"
Write-Host "python manage.py test club.tests"
