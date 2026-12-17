<#
.SYNOPSIS
  Preview (what-if) or creation of the Allerta Consumatori Azure infrastructure (infra/main.bicep).

.DESCRIPTION
  Without -Create it only shows what would change: it creates nothing and does not read the secrets (placeholders
  are passed instead). With -Create it reads TELEGRAM_TOKEN and TELEGRAM_ADMIN_CHAT from config/segreti.env and the GitHub Container Registry
  token from "gh auth token", and starts the creation: only with the owner's consent. Secrets are never printed: they
  travel in a temporary parameters file that is deleted at the end.

  -Telegram is mandatory with -Create ("off": Azure never talks to Telegram; "on": the jobs publish and read the button taps):
  a redeploy must never turn the channel off, or on, by omission. Without -Create the preview uses "off".
  -Dataset is mandatory with -Create, like -Telegram ("off": the run job never publishes the dataset; "on": it publishes it
  and -Create also reads ALLERTA_DATASET_TOKEN, the fine-grained GitHub token for the dataset repository, from config/segreti.env
  and stops with an error if it is missing): a redeploy must never turn the dataset off, or on, by omission. Without -Create
  the preview uses "off" and a placeholder token.
  The subscription is always passed: the CLI default may be a different one.

.EXAMPLE
  pwsh infra/azure.ps1 -Subscription <id> -Email <address> -Image ghcr.io/francescocagnetta/allerta:<tag> -GhcrUser fcagnetta -Telegram off -Dataset off -Create

.EXAMPLE
  pwsh infra/azure.ps1 -Subscription <id> -Email <address> -Image ghcr.io/francescocagnetta/allerta:<tag> -GhcrUser fcagnetta -Telegram on -Dataset on -Create
#>
param(
    [Parameter(Mandatory)][string]$Subscription,
    [Parameter(Mandatory)][string]$Email,
    [Parameter(Mandatory)][string]$Image,
    [Parameter(Mandatory)][string]$GhcrUser,
    [ValidateSet('off', 'on')][string]$Telegram,
    [ValidateSet('off', 'on')][string]$Dataset,
    [string]$Region = 'italynorth',
    [string]$SecretsFile = '',
    [switch]$Create
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
if (-not $SecretsFile) { $SecretsFile = Join-Path $root 'config/segreti.env' }

function Read-Secrets([string]$path) {
    $read = @{}
    foreach ($line in Get-Content -LiteralPath $path -Encoding utf8) {
        if ($line -match '^\s*([A-Z0-9_]+)\s*=\s*(.*)$') { $read[$Matches[1]] = $Matches[2].Trim().Trim('"', "'") }
    }
    return $read
}

if ($Image.EndsWith(':latest')) { throw 'the image must have an explicit tag, not :latest' }
if (-not $Telegram) {
    if ($Create) { throw 'give -Telegram off or -Telegram on: a redeploy must not change the channel by omission' }
    $Telegram = 'off'
}
if (-not $Dataset) {
    if ($Create) { throw 'give -Dataset off or -Dataset on: a redeploy must not change the dataset by omission' }
    $Dataset = 'off'
}

$telegramToken = 'placeholder'
$telegramAdminChat = 'placeholder'
$ghcrToken = 'placeholder'
$datasetToken = 'placeholder'
if ($Create) {
    if (-not (Test-Path -LiteralPath $SecretsFile)) { throw "$SecretsFile is missing" }
    $telegramToken = (Read-Secrets $SecretsFile)['TELEGRAM_TOKEN']
    if (-not $telegramToken) { throw "in $SecretsFile the key TELEGRAM_TOKEN is missing or empty" }
    $telegramAdminChat = (Read-Secrets $SecretsFile)['TELEGRAM_ADMIN_CHAT']
    if ($telegramAdminChat -notmatch '^-?\d+$') {
        throw "in $SecretsFile the key TELEGRAM_ADMIN_CHAT is missing or not an integer"
    }
    if ($Dataset -eq 'on') {
        $datasetToken = (Read-Secrets $SecretsFile)['ALLERTA_DATASET_TOKEN']
        if (-not $datasetToken) { throw "in $SecretsFile the key ALLERTA_DATASET_TOKEN is missing or empty (needed with -Dataset on)" }
    }
    $ghcrToken = (gh auth token).Trim()
    if ($LASTEXITCODE -ne 0 -or -not $ghcrToken) { throw 'gh auth token did not return a token' }
}

$document = [ordered]@{
    '$schema'      = 'https://schema.management.azure.com/schemas/2018-05-01/subscriptionDeploymentParameters.json#'
    contentVersion = '1.0.0.0'
    parameters     = [ordered]@{
        location      = @{ value = $Region }
        alertEmail    = @{ value = $Email }
        image         = @{ value = $Image }
        ghcrUser      = @{ value = $GhcrUser }
        ghcrToken     = @{ value = $ghcrToken }
        telegramToken = @{ value = $telegramToken }
        telegramAdminChat = @{ value = $telegramAdminChat }
        telegramMode  = @{ value = $Telegram }
        datasetToken  = @{ value = $datasetToken }
        datasetMode   = @{ value = $Dataset }
    }
}
$paramFile = Join-Path ([IO.Path]::GetTempPath()) ("allerta-parameters-{0}.json" -f [guid]::NewGuid().ToString('N'))
$common = @('--subscription', $Subscription, '--location', $Region, '--name', 'allerta',
            '--template-file', (Join-Path $PSScriptRoot 'main.bicep'), '--parameters', "@$paramFile")
try {
    [IO.File]::WriteAllText($paramFile, ($document | ConvertTo-Json -Depth 5), [Text.UTF8Encoding]::new($false))
    if ($Create) {
        az deployment sub create @common --query 'properties.outputs' --output json
    } else {
        # the preview may show the storage key of the Container Apps mounts: it is never printed
        az deployment sub what-if @common --no-prompt 2>&1 |
            ForEach-Object { "$_" -replace '(accountKey"?\s*[:=]\s*)"?[^"\s]+', '$1***' }
    }
    if ($LASTEXITCODE -ne 0) { throw "az exited with code $LASTEXITCODE" }
} finally {
    Remove-Item -LiteralPath $paramFile -Force -ErrorAction SilentlyContinue
}
