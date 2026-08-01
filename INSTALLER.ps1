param(
    [string]$ProjectRoot = "."
)

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path $ProjectRoot).Path
$PackRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$Timestamp = Get-Date -Format "yyyyMMdd-HHmmss"
$BackupRoot = Join-Path $ProjectRoot "sauvegardes_code\avant_pack_v3_1_$Timestamp"

if (-not (Test-Path (Join-Path $ProjectRoot "manage.py"))) {
    throw "manage.py est introuvable dans $ProjectRoot. Lancez ce script depuis la racine du projet."
}

New-Item -ItemType Directory -Force $BackupRoot | Out-Null
New-Item -ItemType Directory -Force (Join-Path $BackupRoot "templates") | Out-Null

$files = @(
    @{ Source="club\models.py"; Target="club\models.py" },
    @{ Source="club\forms.py"; Target="club\forms.py" },
    @{ Source="club\views.py"; Target="club\views.py" },
    @{ Source="club\tests.py"; Target="club\tests.py" },
    @{ Source="club\templates\club\fiche_adherent.html"; Target="club\templates\club\fiche_adherent.html" },
    @{ Source="club\templates\club\liste_adhesions_saison.html"; Target="club\templates\club\liste_adhesions_saison.html" },
    @{ Source="club\templates\club\formulaire_adhesion_saison.html"; Target="club\templates\club\formulaire_adhesion_saison.html" },
    @{ Source="club\templates\club\confirmation.html"; Target="club\templates\club\confirmation.html" },
    @{ Source="club\migrations\0006_adhesions_profils_statistiques.py"; Target="club\migrations\0006_adhesions_profils_statistiques.py" }
)

foreach ($file in $files) {
    $source = Join-Path $PackRoot $file.Source
    $target = Join-Path $ProjectRoot $file.Target
    if (-not (Test-Path $source)) { throw "Fichier absent du pack : $source" }
    if (Test-Path $target) {
        $relativeBackup = $file.Target -replace '[\\/]', '_'
        Copy-Item $target (Join-Path $BackupRoot $relativeBackup) -Force
    }
    $targetDir = Split-Path -Parent $target
    New-Item -ItemType Directory -Force $targetDir | Out-Null
    Copy-Item $source $target -Force
    Write-Host "Copié : $($file.Target)"
}

$db = Join-Path $ProjectRoot "db.sqlite3"
if (Test-Path $db) {
    Copy-Item $db (Join-Path $BackupRoot "db.sqlite3") -Force
    Write-Host "Base sauvegardée dans $BackupRoot"
}

Write-Host ""
Write-Host "Installation copiée. Exécutez maintenant, dans cet ordre :"
Write-Host "python manage.py check"
Write-Host "python manage.py showmigrations club"
Write-Host "python manage.py migrate"
Write-Host "python manage.py makemigrations club --check"
Write-Host "python manage.py test club.tests"
