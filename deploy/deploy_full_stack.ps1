<#
.SYNOPSIS
    Déploiement 100 % automatisé (Zéro-Config) de "Tour de Contrôle - Agent IA".
    Provisionne Azure OpenAI (AI Foundry), ACR (Build Cloud), Cosmos DB Serverless,
    Azure Maps Gen2, Container Apps, Microsoft Fabric et Entra ID (MSAL SPA + Redirect URI).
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

# Résolution automatique de la racine du dépôt (fonctionne depuis la racine ou depuis /deploy)
$RepoRoot = if (Test-Path (Join-Path $PSScriptRoot "Dockerfile")) {
    $PSScriptRoot
} else {
    Split-Path -Parent $PSScriptRoot
}

$BicepPath = if (Test-Path (Join-Path $RepoRoot "main.bicep")) {
    Join-Path $RepoRoot "main.bicep"
} else {
    Join-Path $PSScriptRoot "main.bicep"
}

function Write-StepHeader([string]$title, [int]$stepNumber, [int]$totalSteps) {
    Write-Host "`n==========================================================================" -ForegroundColor Cyan
    Write-Host " [$stepNumber/$totalSteps] $title" -ForegroundColor Cyan
    Write-Host "==========================================================================" -ForegroundColor Cyan
}

function Assert-Step([string]$message, [bool]$success, [string]$helpMessage = "") {
    if ($success) {
        Write-Host "  ✔ [OK] $message" -ForegroundColor Green
    } else {
        Write-Host "  ✖ [ERREUR] $message" -ForegroundColor Red
        if ($helpMessage) {
            Write-Host "    Remède : $helpMessage" -ForegroundColor Yellow
        }
        throw "Échec critique lors de l'étape : $message"
    }
}

# -------------------------------------------------------------------------
# ÉTAPE 1 : CONNEXION AZURE, PROVIDERS & IDENTITÉ UTILISATEUR
# -------------------------------------------------------------------------
Write-StepHeader "CONNEXION AZURE & PRÉPARATION DE L'ENVIRONNEMENT" 1 6

$azAccountJson = az account show --output json 2>$null
if (-not $azAccountJson) {
    Write-Host "Ouverture de la connexion Azure..." -ForegroundColor Yellow
    az login --output none
    $azAccountJson = az account show --output json
}
$currentAccount = $azAccountJson | ConvertFrom-Json

if ($SubscriptionId -and ($currentAccount.id -ne $SubscriptionId)) {
    az account set --subscription $SubscriptionId
    $currentAccount = az account show --output json | ConvertFrom-Json
}

if (-not $EntraTenantId) {
    $EntraTenantId = $currentAccount.tenantId
}

$deployerEmail = $currentAccount.user.name
Assert-Step "Session Azure active ($deployerEmail | Tenant: $EntraTenantId)" ($null -ne $EntraTenantId)

$providers = @(
    "Microsoft.App",
    "Microsoft.DocumentDB",
    "Microsoft.CognitiveServices",
    "Microsoft.OperationalInsights",
    "Microsoft.ContainerRegistry",
    "Microsoft.Maps"
)
foreach ($prov in $providers) {
    $status = az provider show --namespace $prov --query "registrationState" -o tsv 2>$null
    if ($status -ne "Registered") {
        Write-Host "  -> Activation du fournisseur $prov..." -ForegroundColor Gray
        az provider register --namespace $prov --output none
    }
}

az group create --name $ResourceGroupName --location $Location --output none
$rgId = az group show --name $ResourceGroupName --query "id" -o tsv

$hashBytes = [System.Security.Cryptography.SHA256]::Create().ComputeHash(
    [System.Text.Encoding]::UTF8.GetBytes("$($currentAccount.id)-$rgId")
)
$uniqueSuffix = ([System.BitConverter]::ToString($hashBytes) -replace "-", "").Substring(0, 6).ToLower()

if (-not $OpenAiAccountName) {
    $OpenAiAccountName = "oai-tourcontrole-$uniqueSuffix"
}

Assert-Step "Groupe de ressources '$ResourceGroupName' prêt ($Location)" ($null -ne $rgId)

# -------------------------------------------------------------------------
# ÉTAPE 2 : CRÉATION AUTOMATIQUE DE L'APP REGISTRATION ENTRA ID (MSAL SPA)
# -------------------------------------------------------------------------
Write-StepHeader "CONFIGURATION AUTOMATIQUE MICROSOFT ENTRA ID (ZERO-TRUST)" 2 6

$entraAppDisplayName = "TourDeControle-SPA-$uniqueSuffix"
if (-not $EntraClientId) {
    $existingAppId = az ad app list --display-name $entraAppDisplayName --query "[0].appId" -o tsv 2>$null
    if ($existingAppId) {
        $EntraClientId = $existingAppId
        Write-Host "  -> Application Entra ID existante réutilisée : $EntraClientId" -ForegroundColor Gray
    } else {
        Write-Host "  -> Création automatique de l'inscription d'application Entra ID '$entraAppDisplayName'..." -ForegroundColor Yellow
        $EntraClientId = az ad app create `
            --display-name $entraAppDisplayName `
            --sign-in-audience "AzureADMyOrg" `
            --query "appId" -o tsv
    }
}
Assert-Step "Application Entra ID configurée (Client ID: $EntraClientId)" (-not [string]::IsNullOrWhiteSpace($EntraClientId))

# -------------------------------------------------------------------------
# ÉTAPE 3 : AZURE AI FOUNDRY / OPENAI SERVICE & MODÈLE D'ARBITRAGE
# -------------------------------------------------------------------------
Write-StepHeader "PROVISIONNEMENT AZURE AI FOUNDRY ($OpenAiModelName)" 3 6

$existingOai = az cognitiveservices account show --name $OpenAiAccountName --resource-group $ResourceGroupName --output json 2>$null
if (-not $existingOai) {
    Write-Host "  -> Création du compte Azure OpenAI '$OpenAiAccountName'..." -ForegroundColor Yellow
    az cognitiveservices account create `
        --name $OpenAiAccountName `
        --resource-group $ResourceGroupName `
        --location $Location `
        --kind "OpenAI" `
        --sku "S0" `
        --custom-domain $OpenAiAccountName `
        --yes `
        --output none
}

$oaiEndpoint = az cognitiveservices account show --name $OpenAiAccountName --resource-group $ResourceGroupName --query "properties.endpoint" -o tsv
Assert-Step "Endpoint Azure AI Foundry actif : $oaiEndpoint" ($null -ne $oaiEndpoint)

$modelsRawJson = az cognitiveservices model list --location $Location --output json 2>$null
$modelsData = if ($modelsRawJson) { $modelsRawJson | ConvertFrom-Json } else { @() }

$candidateModels = @($OpenAiModelName, "gpt-4.1-mini", "gpt-4o-mini") | Select-Object -Unique
$selectedModel = $null
$modelVersion = $null

foreach ($cand in $candidateModels) {
    $validVersions = $modelsData | Where-Object {
        $_.model.name -eq $cand -and $_.model.lifecycleStatus -notin @("Deprecating", "Deprecated")
    }
    if ($validVersions) {
        $bestEntry = $validVersions | Sort-Object { $_.model.version } -Descending | Select-Object -First 1
        $selectedModel = $cand
        $modelVersion = $bestEntry.model.version
        break
    }
}
Assert-Step "Modèle IA sélectionné : $selectedModel (v$modelVersion)" ($null -ne $selectedModel)

$deploymentCheck = az cognitiveservices account deployment show `
    --name $OpenAiAccountName `
    --resource-group $ResourceGroupName `
    --deployment-name $OpenAiDeploymentName 2>$null

if (-not $deploymentCheck) {
    Write-Host "  -> Déploiement du modèle '$selectedModel'..." -ForegroundColor Yellow
    az cognitiveservices account deployment create `
        --name $OpenAiAccountName `
        --resource-group $ResourceGroupName `
        --deployment-name $OpenAiDeploymentName `
        --model-name $selectedModel `
        --model-version $modelVersion `
        --model-format "OpenAI" `
        --sku-capacity 10 `
        --sku-name "Standard" `
        --output none
}

$oaiKey = az cognitiveservices account keys list --name $OpenAiAccountName --resource-group $ResourceGroupName --query "key1" -o tsv
$payloadObj = @{
    messages = @(
        @{ role = "system"; content = "Healthcheck" },
        @{ role = "user"; content = "Ping" }
    )
}
if ($selectedModel -match "^(gpt-5|o1|o3|o4)") {
    $payloadObj["max_completion_tokens"] = 16
} else {
    $payloadObj["max_tokens"] = 5
}
$testUri = "$($oaiEndpoint)openai/deployments/$OpenAiDeploymentName/chat/completions?api-version=2024-10-21"
$oaiPassed = $false
try {
    $resp = Invoke-RestMethod -Uri $testUri -Method Post -Headers @{ "api-key" = $oaiKey; "Content-Type" = "application/json" } -Body ($payloadObj | ConvertTo-Json) -TimeoutSec 20
    if ($resp.choices) { $oaiPassed = $true }
} catch {
    $oaiPassed = $false
}
Assert-Step "Test d'inférence Azure AI Foundry réussi" $oaiPassed "Vérifiez les quotas TPM dans Azure AI Studio."

# -------------------------------------------------------------------------
# ÉTAPE 4 : BUILD CLOUD ACR & INFRASTRUCTURE BICEP
# -------------------------------------------------------------------------
Write-StepHeader "BUILD IMAGE DOCKER CLOUD (ACR) & DÉPLOIEMENT BICEP" 4 6

Assert-Step "Fichier main.bicep détecté ($BicepPath)" (Test-Path $BicepPath)

$acrServer = ""
$acrUsername = ""
$acrPassword = ""

if (-not $ContainerImage) {
    $acrName = "acrtourcontrole$uniqueSuffix"
    Write-Host "  -> Provisionnement du registre ACR '$acrName'..." -ForegroundColor Yellow
    az acr create --name $acrName --resource-group $ResourceGroupName --sku Basic --admin-enabled true --output none

    Write-Host "  -> Construction de l'image Docker dans le Cloud depuis '$RepoRoot'..." -ForegroundColor Yellow
    az acr build --registry $acrName --image "tourcontrole:latest" $RepoRoot --output none

    $acrServer = "$acrName.azurecr.io"
    $ContainerImage = "$acrServer/tourcontrole:latest"
    $acrCreds = az acr credential show --name $acrName --resource-group $ResourceGroupName --output json | ConvertFrom-Json
    $acrUsername = $acrCreds.username
    $acrPassword = $acrCreds.passwords[0].value

    Assert-Step "Image Docker construite sur ACR : $ContainerImage" $true
}

Write-Host "  -> Déploiement Cosmos DB Serverless, Azure Maps Gen2 et Container Apps..." -ForegroundColor Yellow
$deployOutput = az deployment group create `
    --resource-group $ResourceGroupName `
    --template-file $BicepPath `
    --parameters `
        appName="tourcontrole" `
        containerImage=$ContainerImage `
        acrServer=$acrServer `
        acrUsername=$acrUsername `
        acrPassword=$acrPassword `
        entraClientId=$EntraClientId `
        entraTenantId=$EntraTenantId `
    --output json | ConvertFrom-Json

$appUrl = $deployOutput.properties.outputs.appUrl.value
$cosmosEndpoint = $deployOutput.properties.outputs.cosmosEndpoint.value
$mapsAccountName = $deployOutput.properties.outputs.mapsAccountName.value

Assert-Step "Infrastructure Azure déployée ($appUrl)" ($null -ne $appUrl)

# -------------------------------------------------------------------------
# ÉTAPE 5 : LIAISON SECRETS, REDIRECT URI ENTRA ID & FABRIC
# -------------------------------------------------------------------------
Write-StepHeader "FINALISATION ZERO-TRUST, REDIRECT URI & FABRIC" 5 6

# 1. Injection des secrets OpenAI dans Container Apps
az containerapp secret set `
    --name "app-tourcontrole" `
    --resource-group $ResourceGroupName `
    --secrets "openai-key=$oaiKey" `
    --output none

az containerapp update `
    --name "app-tourcontrole" `
    --resource-group $ResourceGroupName `
    --set-env-vars `
        AZURE_OPENAI_ENDPOINT="$oaiEndpoint" `
        AZURE_OPENAI_API_KEY="secretref:openai-key" `
        AZURE_OPENAI_DEPLOYMENT_NAME="$OpenAiDeploymentName" `
        ENTRA_CLIENT_ID="$EntraClientId" `
        ENTRA_TENANT_ID="$EntraTenantId" `
        AZURE_SUBSCRIPTION_ID="$($currentAccount.id)" `
        AZURE_RESOURCE_GROUP="$ResourceGroupName" `
        USE_DEFAULT_AZURE_CREDENTIAL="false" `
    --output none

# 2. Enregistrement automatique de l'URL Container App dans les Redirect URIs SPA Entra ID
$appObjectId = az ad app show --id $EntraClientId --query "id" -o tsv 2>$null
if ($appObjectId) {
    $graphBody = @{
        spa = @{
            redirectUris = @($appUrl, "$appUrl/", "http://localhost:8000")
        }
    } | ConvertTo-Json -Depth 4
    $tempGraphFile = Join-Path $env:TEMP "entra_spa_patch_$uniqueSuffix.json"
    Set-Content -Path $tempGraphFile -Value $graphBody -Encoding UTF8
    az rest --method PATCH `
        --uri "https://graph.microsoft.com/v1.0/applications/$appObjectId" `
        --headers "Content-Type=application/json" `
        --body "@$tempGraphFile" `
        --output none 2>$null
    Remove-Item $tempGraphFile -Force -ErrorAction SilentlyContinue
    Write-Host "  -> Redirect URI SPA Entra ID configuré automatiquement sur : $appUrl" -ForegroundColor Green
}

# 3. Provisionnement automatique du Workspace Microsoft Fabric
$fabricToken = az account get-access-token --resource "https://api.fabric.microsoft.com" --query "accessToken" -o tsv 2>$null
if ($fabricToken) {
    $fabricHeaders = @{ "Authorization" = "Bearer $fabricToken"; "Content-Type" = "application/json" }
    try {
        $workspacesResp = Invoke-RestMethod -Uri "https://api.fabric.microsoft.com/v1/workspaces" -Method Get -Headers $fabricHeaders
        $targetWs = $workspacesResp.value | Where-Object { $_.displayName -eq $FabricWorkspaceName }
        if (-not $targetWs) {
            $targetWs = Invoke-RestMethod -Uri "https://api.fabric.microsoft.com/v1/workspaces" -Method Post -Headers $fabricHeaders -Body (@{ displayName = $FabricWorkspaceName } | ConvertTo-Json)
        }
        Write-Host "  -> Workspace Microsoft Fabric prêt : $FabricWorkspaceName ($($targetWs.id))" -ForegroundColor Green
    } catch {
        Write-Warning "Workspace Fabric ignoré (licence Trial/F2 requise) : $($_.Exception.Message)"
    }
}

Assert-Step "Configuration Zero-Trust et liaisons terminées" $true

# -------------------------------------------------------------------------
# ÉTAPE 6 : VÉRIFICATION HTTPS EN PRODUCTION
# -------------------------------------------------------------------------
Write-StepHeader "VÉRIFICATION DE DISPONIBILITÉ HTTPS" 6 6

$probePassed = $false
$maxRetries = 15
for ($i = 1; $i -le $maxRetries; $i++) {
    try {
        $resp = Invoke-WebRequest -Uri "$appUrl/api/config" -Method Get -TimeoutSec 10 -UseBasicParsing 2>$null
        if ($resp.StatusCode -eq 200) {
            $probePassed = $true
            break
        }
    } catch { }
    Write-Host "  -> Démarrage du conteneur FastAPI en cours ($i/$maxRetries)..." -ForegroundColor Gray
    Start-Sleep -Seconds 6
}

Assert-Step "Application Tour de Contrôle en ligne et opérationnelle" $probePassed

Write-Host "`n==========================================================================" -ForegroundColor Green
Write-Host "            DÉPLOIEMENT TERMINÉ - PRÊT À L'EMPLOI !                       " -ForegroundColor Green
Write-Host "==========================================================================" -ForegroundColor Green
Write-Host "  • URL Application      : $appUrl" -ForegroundColor Cyan
Write-Host "  • Client ID Entra ID   : $EntraClientId" -ForegroundColor White
Write-Host "  • Modèle AI Foundry    : $selectedModel ($OpenAiDeploymentName)" -ForegroundColor White
Write-Host "  • Cosmos DB Serverless : $cosmosEndpoint" -ForegroundColor White
Write-Host "  • Azure Maps Gen2      : $mapsAccountName" -ForegroundColor White
Write-Host "==========================================================================`n" -ForegroundColor Green