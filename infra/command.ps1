<#
.SYNOPSIS
  Runs one allerta.cli command on Azure, as a single execution of the hourly-run job with the command replaced.

.DESCRIPTION
  Same image, identity, shares and settings as the hourly run; every writing command takes dati/giro.lock, so it
  never overlaps a scheduled run (if one is running, the command exits with "giro è già in corso"). Waits for the
  end and prints the console log of the execution.

.EXAMPLE
  pwsh infra/command.ps1 -Subscription <id> -Command "da-controllare"
  pwsh infra/command.ps1 -Subscription <id> -Command "estrai --dal 2026-11-20"
#>
param(
    [Parameter(Mandatory)][string]$Subscription,
    # one string ("estrai --dal 2026-11-20"): arguments with dashes cannot follow "--" through pwsh -File
    [Parameter(Mandatory)][string]$Command
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$group = 'rg-allerta-prod-itn-001'
$job = 'caj-allerta-run-prod-itn-001'
$container = az containerapp job show --subscription $Subscription -g $group -n $job `
    --query 'properties.template.containers[0]' -o json | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or -not $container) { throw "cannot read the container of $job" }

# A replaced command does not inherit the environment of the job (Telegram mode, AI endpoint, identity, secret):
# every variable is passed again, secrets as references. The arguments travel in ALLERTA_ARGS (see allerta.cli.main).
$envVars = @(foreach ($v in $container.env) {
    if ($v.PSObject.Properties['secretRef'] -and $v.secretRef) { "$($v.name)=secretref:$($v.secretRef)" }
    else { "$($v.name)=$($v.value)" }
})
$envVars += "ALLERTA_ARGS=$($Command.Trim())"

$started = az containerapp job start --subscription $Subscription -g $group -n $job --image $container.image `
    --container-name run --command allerta --cpu 1.0 --memory 2.0Gi --env-vars @envVars -o json | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { throw 'az containerapp job start failed' }
$execution = $started.name
Write-Output "execution $execution started: allerta $($Command.Trim())"

do {
    Start-Sleep -Seconds 15
    $status = az containerapp job execution show --subscription $Subscription -g $group -n $job `
        --job-execution-name $execution --query 'properties.status' -o tsv
} while ($status -in 'Running', 'Processing', '')
Write-Output "status: $status"

$workspace = az monitor log-analytics workspace show --subscription $Subscription -g $group `
    -n 'log-allerta-prod-itn-001' --query customerId -o tsv
$query = "ContainerAppConsoleLogs_CL | where ContainerGroupName_s startswith '$execution' " +
         "| order by TimeGenerated asc | project Log_s"
az monitor log-analytics query --workspace $workspace --analytics-query $query --timespan PT2H -o tsv
if ($status -ne 'Succeeded') { exit 1 }
