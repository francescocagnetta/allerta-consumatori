<#
.SYNOPSIS
  Return to the PC: copies the archive (allerta.db, avvisi/) and the outputs from the Azure Files shares "data" and
  "output" back to dati/ and uscite/ on this PC.

.DESCRIPTION
  Never while a run is writing: it takes dati/giro.lock on the PC and giro.lock on the "data" share (exits if a run
  holds either), so the downloaded archive is consistent (every writer and reader on Azure takes that lock). The
  current dati/allerta.db is kept as dati/allerta.db.prima-ritorno-<date> before being replaced. The storage key is
  read here and never printed. Run it after "azure.ps1 … -Telegram off -Dataset off -Create".

.EXAMPLE
  pwsh infra/scarica-dati.ps1 -Subscription <id>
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

function Invoke-Az {
    $output = & az @args
    if ($LASTEXITCODE -ne 0) { throw "az $($args[0..2] -join ' ') failed (exit code $LASTEXITCODE)" }
    return $output
}

try {
    $stream = [IO.File]::Open($pcLock, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write)
    $stream.Close()
} catch [IO.IOException] {
    throw "a run on the PC holds ${pcLock}: try again when it has finished"
}
$shareLocked = $false
$auth = @()
try {
    $key = (Invoke-Az storage account keys list --subscription $Subscription -g $Group -n $Account `
        --query '[0].value' -o tsv).Trim()
    $auth = @('--account-name', $Account, '--account-key', $key)
    $exists = Invoke-Az storage file exists --share-name data --path giro.lock @auth --query exists -o tsv
    if ("$exists".Trim() -eq 'true') { throw 'an Azure run holds giro.lock on the "data" share: try again later' }
    $lockFile = Join-Path ([IO.Path]::GetTempPath()) 'giro.lock'
    [IO.File]::WriteAllText($lockFile, 'scarica-dati')
    Invoke-Az storage file upload --share-name data --source $lockFile --path giro.lock @auth --only-show-errors | Out-Null
    $shareLocked = $true

    $db = Join-Path $root 'dati/allerta.db'
    $downloaded = "$db.da-azure"
    Invoke-Az storage file download --share-name data --path allerta.db --dest $downloaded @auth --only-show-errors | Out-Null
    if (Test-Path -LiteralPath $db) { Copy-Item -LiteralPath $db -Destination ("$db.prima-ritorno-{0:yyyy-MM-dd-HHmm}" -f (Get-Date)) }
    Move-Item -LiteralPath $downloaded -Destination $db -Force
    Write-Output 'archive downloaded'
    Invoke-Az storage file download-batch --source data --pattern 'avvisi/*' --destination (Join-Path $root 'dati') `
        @auth --only-show-errors | Out-Null
    Write-Output 'notices (dati/avvisi) downloaded'
    Invoke-Az storage file download-batch --source output --destination (Join-Path $root 'uscite') @auth --only-show-errors | Out-Null
    Write-Output 'outputs (uscite) downloaded'
} finally {
    if ($shareLocked) {
        az storage file delete --share-name data --path giro.lock @auth --only-show-errors | Out-Null
    }
    Remove-Item -LiteralPath $pcLock -Force -ErrorAction SilentlyContinue
}
