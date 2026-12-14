<#
.SYNOPSIS
  Copies the archive (dati/allerta.db, dati/avvisi) and the outputs (uscite) of this PC to the Azure Files shares
  "data" and "output" of Allerta Consumatori.

.DESCRIPTION
  Never while a run is writing: it takes dati/giro.lock on the PC (exits if a PC run holds it) and giro.lock on the
  "data" share (exits if an Azure run holds it), so neither the PC nor the Azure jobs touch the archive during the
  copy. The archive is copied with the SQLite backup API (a consistent copy), then uploaded. Existing files on the
  shares are overwritten. The storage key is read here and never printed.

.EXAMPLE
  pwsh infra/carica-dati.ps1 -Subscription <id>
#>
param(
    [Parameter(Mandatory)][string]$Subscription,
    [string]$Group = 'rg-allerta-prod-itn-001',
    [string]$Account = 'stallertaproditn001'
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$pcLock = Join-Path $root 'dati/giro.lock'
$python = Join-Path $root '.venv/Scripts/python.exe'

function Invoke-Az {
    $output = & az @args
    if ($LASTEXITCODE -ne 0) { throw "az $($args[0..2] -join ' ') failed (exit code $LASTEXITCODE)" }
    return $output
}

# 1. lock on the PC (same file as the hourly run: creation fails if it exists)
try {
    $stream = [IO.File]::Open($pcLock, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write)
    $stream.Close()
} catch [IO.IOException] {
    throw "a run on the PC holds ${pcLock}: try again when it has finished"
}
$shareLocked = $false
$snapshot = Join-Path ([IO.Path]::GetTempPath()) ("allerta-{0}.db" -f [guid]::NewGuid().ToString('N'))
try {
    $key = (Invoke-Az storage account keys list --subscription $Subscription -g $Group -n $Account `
        --query '[0].value' -o tsv).Trim()
    $auth = @('--account-name', $Account, '--account-key', $key)

    # 2. lock on the share: an Azure run that starts now sees dati/giro.lock and skips
    $exists = Invoke-Az storage file exists --share-name data --path giro.lock @auth --query exists -o tsv
    if ("$exists".Trim() -eq 'true') { throw 'an Azure run holds giro.lock on the "data" share: try again later' }
    $lockFile = Join-Path ([IO.Path]::GetTempPath()) 'giro.lock'
    [IO.File]::WriteAllText($lockFile, 'carica-dati')
    Invoke-Az storage file upload --share-name data --source $lockFile --path giro.lock @auth --only-show-errors | Out-Null
    $shareLocked = $true

    # 3. consistent copy of the archive, then upload
    & $python -I -c "import sqlite3,sys; s=sqlite3.connect(sys.argv[1]); d=sqlite3.connect(sys.argv[2]); s.backup(d); d.close(); s.close()" `
        (Join-Path $root 'dati/allerta.db') $snapshot
    if ($LASTEXITCODE -ne 0) { throw 'copy of the archive failed' }
    Invoke-Az storage file upload --share-name data --source $snapshot --path allerta.db @auth --only-show-errors | Out-Null
    Write-Output 'archive uploaded'
    Invoke-Az storage file upload-batch --destination data --destination-path avvisi --source (Join-Path $root 'dati/avvisi') `
        @auth --only-show-errors | Out-Null
    Write-Output 'notices (dati/avvisi) uploaded'
    # "output" must mirror uscite/: a card left over from an Azure run (e.g. one more elenco_N.png) would otherwise be
    # published together with the PC's episode
    Invoke-Az storage file delete-batch --source output @auth --only-show-errors | Out-Null
    Invoke-Az storage file upload-batch --destination output --source (Join-Path $root 'uscite') @auth --only-show-errors | Out-Null
    Write-Output 'outputs (uscite) uploaded'
} finally {
    if ($shareLocked) {
        az storage file delete --share-name data --path giro.lock @auth --only-show-errors | Out-Null
    }
    Remove-Item -LiteralPath $snapshot -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $pcLock -Force -ErrorAction SilentlyContinue
}
