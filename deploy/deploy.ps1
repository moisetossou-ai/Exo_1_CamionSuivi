<#
.SYNOPSIS
    Déploiement automatisé clé en main de Camion Suivi avec vérification des droits Azure.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $false)]
    [string]$SubscriptionId,

    [Parameter(Mandatory = $false)]
    [string]$Location = "westeurope",

    [Parameter(Mandatory = $false)]
    [string]$ResourceGroupName = "rg-camion-suivi-prod"
)

$ErrorActionPreference = "Stop"

Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host "   DÉPLOIEMENT CLÉ EN MAIN - APPLICATION CAMION SUIVI    " -ForegroundColor Cyan
Write-Host "==========================================================" -ForegroundColor Cyan

# 1. Vérification de la session Azure CLI
Write-Host "`n[1/4] Contrôle de l'authentification Azure..." -ForegroundColor Yellow
$accountJson = az account show --output json 2>$null
if (-not $accountJson) {
    Write-Error "Session Azure introuvable. Exécutez 'az login' avant de relancer."
    exit 1
}
$account = $accountJson | ConvertFrom-Json

if ($SubscriptionId -and ($account.id -ne $SubscriptionId)) {
    Write-Host "Bascule vers la souscription demandée ($SubscriptionId)..."
    az account set --subscription $SubscriptionId
    $account = az account show --output json | ConvertFrom-Json
}
Write-Host "✔ Connecté au tenant : $($account.tenantId)" -ForegroundColor Green
Write-Host "✔ Souscription active : $($account.name) ($($account.id))" -ForegroundColor Green

# 2. Audit des permissions (RBAC)
Write-Host "`n[2/4] Audit des droits RBAC de l'utilisateur courant..." -ForegroundColor Yellow
$userId = az ad signed-in-user show --query "id" -o tsv 2>$null
$hasSufficientRights = $false

if ($userId) {
    $roles = az role assignment list --assignee $userId --query "[].roleDefinitionName" -o tsv 2>$null
    if ($roles -match "Owner|Contributor|Propriétaire|Contributeur") {
        Write-Host "✔ Droits d'administration détectés : ($($roles -join ', '))" -ForegroundColor Green
        $hasSufficientRights = $true
    }
}

if (-not $hasSufficientRights) {
    Write-Warning "Impossible de confirmer formellement le rôle Owner/Contributor au niveau global."
    Write-Warning "Si vous possédez uniquement les droits 'Contributeur' délégués sur un groupe existant,"
    Write-Warning "assurez-vous que le groupe '$ResourceGroupName' a bien été créé au préalable par votre DSI."
}

# 3. Vérification et enregistrement des Resource Providers nécessaires
Write-Host "`n[3/4] Contrôle des fournisseurs de ressources (Resource Providers)..." -ForegroundColor Yellow
$requiredProviders = @("Microsoft.App", "Microsoft.DocumentDB", "Microsoft.OperationalInsights")

foreach ($provider in $requiredProviders) {
    $regState = az provider show --namespace $provider --query "registrationState" -o tsv 2>$null
    if ($regState -ne "Registered") {
        Write-Host "  -> Enregistrement du provider '$provider' en cours..." -ForegroundColor Cyan
        az provider register --namespace $provider --output none
    } else {
        Write-Host "✔ Provider '$provider' opérationnel" -ForegroundColor Green
    }
}

# 4. Provisionnement de l'infrastructure
Write-Host "`n[4/4] Création des ressources et déploiement du conteneur..." -ForegroundColor Yellow

# Création ou réutilisation du Resource Group
Write-Host "  -> Validation du groupe de ressources '$ResourceGroupName'..."
az group create --name $ResourceGroupName --location $Location --output none

$bicepPath = Join-Path $PSScriptRoot "main.bicep"
if (-not (Test-Path $bicepPath)) {
    Write-Error "Fichier main.bicep introuvable dans : $PSScriptRoot"
    exit 1
}

Write-Host "  -> Déploiement Bicep en cours (Cosmos DB Serverless + Container Apps)..."
Write-Host "     (Cette opération prend généralement entre 2 et 4 minutes)" -ForegroundColor Gray

$deploymentResult = az deployment group create `
    --resource-group $ResourceGroupName `
    --template-file $bicepPath `
    --output json | ConvertFrom-Json

$appUrl = $deploymentResult.properties.outputs.appUrl.value
$cosmosEndpoint = $deploymentResult.properties.outputs.cosmosEndpoint.value

Write-Host "`n==========================================================" -ForegroundColor Green
Write-Host "                 DÉPLOIEMENT TERMINÉ !                    " -ForegroundColor Green
Write-Host "==========================================================" -ForegroundColor Green
Write-Host "URL de votre application (24/7 HTTPS) :" -ForegroundColor Yellow
Write-Host "👉 $appUrl" -ForegroundColor Cyan
Write-Host "`nBase Cosmos DB connectée :" -ForegroundColor Yellow
Write-Host "👉 $cosmosEndpoint" -ForegroundColor Gray
Write-Host "==========================================================`n" -ForegroundColor Green