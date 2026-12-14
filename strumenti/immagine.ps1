# Compila (e con -Spingi pubblica) l'immagine di Allerta Consumatori su GitHub Container Registry.
#
# Una sola volta, prima della pubblicazione, serve il permesso di scrittura sui pacchetti
# (interattivo, lo lancia l'utente):
#   gh auth refresh -h github.com -s write:packages
#
# Uso:
#   pwsh strumenti/immagine.ps1 -Proprietario francescocagnetta
#   pwsh strumenti/immagine.ps1 -Proprietario francescocagnetta -Spingi
#
# L'immagine e' etichettata con i primi 12 caratteri dell'hash del commit (mai "latest"); si rifiuta
# di partire se l'albero git ha modifiche non registrate.
param(
    [Parameter(Mandatory = $true)][string]$Proprietario,
    [switch]$Spingi
)

$ErrorActionPreference = 'Stop'
$radice = Split-Path -Parent $PSScriptRoot
Push-Location $radice
try {
    $modifiche = git status --porcelain
    if ($modifiche) {
        throw "L'albero git ha modifiche non registrate: registrale prima di compilare l'immagine."
    }
    $hash = (git rev-parse --short=12 HEAD).Trim()
    $immagine = "ghcr.io/$($Proprietario.ToLower())/allerta:$hash"

    docker build -t $immagine .
    if ($LASTEXITCODE -ne 0) { throw "docker build non riuscito." }

    if ($Spingi) {
        gh auth token | docker login ghcr.io -u $Proprietario --password-stdin
        if ($LASTEXITCODE -ne 0) { throw "Accesso a ghcr.io non riuscito." }
        docker push $immagine
        if ($LASTEXITCODE -ne 0) { throw "docker push non riuscito." }
    }

    Write-Output $immagine
}
finally {
    Pop-Location
}
