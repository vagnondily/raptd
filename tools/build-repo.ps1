# Construit le dépôt Kodi de Raketa Flow (zips, addons.xml, md5) depuis Windows.
# Le travail est fait par tools/build_repo.py : il faut Python 3 (python ou py dans le PATH).
$ErrorActionPreference = 'Stop'
$script = Join-Path $PSScriptRoot 'build_repo.py'
if (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3 $script
} else {
    & python $script
}
if ($LASTEXITCODE -ne 0) { throw "build_repo.py a échoué ($LASTEXITCODE)" }
