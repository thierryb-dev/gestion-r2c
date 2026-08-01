param([string]$ProjectRoot = ".")
$ErrorActionPreference = "Stop"
$KitRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$backup = Join-Path $ProjectRoot "sauvegardes_code\gouvernance-$stamp"
New-Item -ItemType Directory -Force -Path $backup | Out-Null
if (Test-Path (Join-Path $ProjectRoot "db.sqlite3")) { Copy-Item (Join-Path $ProjectRoot "db.sqlite3") (Join-Path $backup "db.sqlite3") }
$files = @("models.py","forms.py","views.py","urls.py","admin.py","tests.py")
foreach ($file in $files) {
  $target = Join-Path $ProjectRoot "club\$file"
  if (Test-Path $target) { Copy-Item $target (Join-Path $backup $file) }
  Copy-Item (Join-Path $KitRoot "club\$file") $target -Force
}
Copy-Item (Join-Path $KitRoot "club\migrations\*.py") (Join-Path $ProjectRoot "club\migrations") -Force
Copy-Item (Join-Path $KitRoot "club\templates\club\*.html") (Join-Path $ProjectRoot "club\templates\club") -Force
Write-Host "Kit installé. Sauvegarde : $backup"
Write-Host "Exécutez : python manage.py check ; python manage.py migrate ; python manage.py makemigrations --check ; python manage.py test club.tests"
