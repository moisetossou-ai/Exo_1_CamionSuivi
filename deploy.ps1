<#
.SYNOPSIS
    Point d'entrée racine pour le déploiement automatisé (Zéro-Config) de "Tour de Contrôle - Agent IA".
    Délègue l'exécution à deploy\deploy_full_stack.ps1 en transmettant tous les paramètres.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $false)]
    [string]$SubscriptionId = "",

    [Parameter(Mandatory = $false)]
    [string]$Location = "swedencentral",

    [Parameter(Mandatory = $false)]
    [string]$ResourceGroupName = "rg-tourcontrole-prod",

    [Parameter(Mandatory = $false)]
    [string]$EntraClientId = "",

    [Parameter(Mandatory = $false)]
    [string]$EntraTenantId = "",

    [Parameter(Mandatory = $false)]
    [string]$OpenAiAccountName = "",

    [Parameter(Mandatory = $false)]
    [string]$OpenAiModelName = "gpt-5-mini",

    [Parameter(Mandatory = $false)]
    [string]$OpenAiDeploymentName = "agent-arbitrage-auditor",

    [Parameter(Mandatory = $false)]
    [string]$FabricWorkspaceName = "ws-tourcontrole-prod-telemetry",

    [Parameter(Mandatory = $false)]
    [string]$ContainerImage = ""
)

$ErrorActionPreference = "Stop"

$targetScript = Join-Path $PSScriptRoot "deploy\deploy_full_stack.ps1"
if (-not (Test-Path $targetScript)) {
    Write-Error "Script principal introuvable : $targetScript"
    exit 1
}

& $targetScript @PSBoundParameters