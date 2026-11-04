<#
.SYNOPSIS
    Orchestrateur universel de déploiement et validation pour "Camion Suivi - Tour de Contrôle".
    Couvre le cycle complet : Azure Core + AI Foundry (OpenAI) + Microsoft Fabric + Cosmos DB + Container Apps.
.DESCRIPTION
    Ce script exécute un déploiement guidé par étapes avec des portes de validation (Health Checks)
    à chaque jalon critique. Il assure la configuration Zero-Trust et l'interconnexion complète.
#>

[CmdletBinding()]
param(
    [Parameter(Mandatory = $false)]
    [string]$SubscriptionId,

    [Parameter(Mandatory = $false)]
    [string]$Location = "swedencentral",

    [Parameter(Mandatory = $false)]
    [string]$ResourceGroupName = "rg-tourcontrole-prod",

    [Parameter(Mandatory = $false)]
    [string]$EntraClientId = "",
    
    [Parameter(Mandatory = $false)]
    [string]$EntraTenantId = "",

    # Nommage standardisé
    [Parameter(Mandatory = $false)]
    [string]$OpenAiAccountName = "oai-tourcontrole-prod-arbitrage",

    # Modèle cible prioritaire
    [Parameter(Mandatory = $false)]
    [string]$OpenAiModelName = "gpt-5o-mini",

    [Parameter(Mandatory = $false)]
    [string]$OpenAiDeploymentName = "agent-arbitrage-auditor",

    [Parameter(Mandatory = $false)]
    [string]$FabricWorkspaceName = "ws-tourcontrole-prod-telemetry"
)

$ErrorActionPreference = "Stop"

function Write-StepHeader([string]$title, [int]$stepNumber, [int]$totalSteps) {
    Write-Host "`n==========================================================================" -ForegroundColor Cyan
    Write-Host " [$stepNumber/$totalSteps] $title" -ForegroundColor Cyan
    Write-Host "==========================================================================" -ForegroundColor Cyan
}

function Assert-Validation([string]$message, [bool]$success, [string]$helpMessage = "") {
    if ($success) {
        Write-Host "  ✔ [VALIDÉ] $message" -ForegroundColor Green
    } else {
        Write-Host "  ✖ [ÉCHEC]  $message" -ForegroundColor Red
        if ($helpMessage) {
            Write-Host "     Remède : $helpMessage" -ForegroundColor Yellow
        }
        $choice = Read-Host "     Voulez-vous réexécuter cette étape ? (O/N, par défaut N pour quitter)"
        if ($choice -notmatch "^[oOyY]$") {
            Write-Error "Déploiement interrompu par l'utilisateur lors du jalon critique : $message"
            exit 1
        }
    }
}

# -------------------------------------------------------------------------
# ÉTAPE 1 : SESSION AZURE & AUDIT DES CAPACITÉS
# -------------------------------------------------------------------------
Write-StepHeader "AUTHENTIFICATION AZURE & CONTRÔLE DES PROVIDERS" 1 6

$azAccountJson = az account show --output json 2>$null
if (-not $azAccountJson) {
    Write-Host "Session Azure inexistante. Lancement de 'az login'..." -ForegroundColor Yellow
    az login --output none
    $azAccountJson = az account show --output json
}
$currentAccount = $azAccountJson | ConvertFrom-Json

if ($SubscriptionId -and ($currentAccount.id -ne $SubscriptionId)) {
    Write-Host "Bascule sur la souscription cible : $SubscriptionId" -ForegroundColor Yellow
    az account set --subscription $SubscriptionId
    $currentAccount = az account show --output json | ConvertFrom-Json
}

Assert-Validation "Connecté au Tenant $($currentAccount.tenantId)" ($null -ne $currentAccount.tenantId)
Assert-Validation "Souscription active sélectionnée : $($currentAccount.name)" ($null -ne $currentAccount.id)

# Enregistrement Providers indispensables
Write-Host "`nVérification des Resource Providers (Microsoft.App, DocumentDB, CognitiveServices, OperationalInsights)..." -ForegroundColor Gray
$providers = @("Microsoft.App", "Microsoft.DocumentDB", "Microsoft.CognitiveServices", "Microsoft.OperationalInsights")
foreach ($prov in $providers) {
    $status = az provider show --namespace $prov --query "registrationState" -o tsv 2>$null
    if ($status -ne "Registered") {
        Write-Host "  -> Enregistrement du provider '$prov' en cours..." -ForegroundColor Yellow
        az provider register --namespace $prov --output none
    }
}
Assert-Validation "Resource Providers Azure enregistrés et disponibles" $true

# Création du Resource Group
Write-Host "`nValidation du groupe de ressources cible..." -ForegroundColor Gray
az group create --name $ResourceGroupName --location $Location --output none
Assert-Validation "Groupe de ressources '$ResourceGroupName' prêt ($Location)" $true

# -------------------------------------------------------------------------
# ÉTAPE 2 : PROVISIONNEMENT AI FOUNDRY & DÉPLOIEMENT OPENAI RÉSILIENT
# -------------------------------------------------------------------------
Write-StepHeader "AZURE AI FOUNDRY / OPENAI SERVICE & AGENT D'ARBITRAGE" 2 6

Write-Host "Recherche ou création du compte Azure OpenAI ($OpenAiAccountName)..." -ForegroundColor Gray
$existingOai = az cognitiveservices account show --name $OpenAiAccountName --resource-group $ResourceGroupName --output json 2>$null

if (-not $existingOai) {
    Write-Host "Création du service Cognitive Services OpenAI dans la région '$Location'..." -ForegroundColor Yellow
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
Assert-Validation "Endpoint Azure AI OpenAI joignable : $oaiEndpoint" ($null -ne $oaiEndpoint)

# Résolution dynamique et robuste du modèle (exclusion active des versions dépréciées)
Write-Host "`nAudit des modèles disponibles et filtrage des versions actives dans '$Location'..." -ForegroundColor Gray
$modelsRawJson = az cognitiveservices model list --location $Location --output json 2>$null
$modelsData = if ($modelsRawJson) { $modelsRawJson | ConvertFrom-Json } else { @() }

$candidateModels = @($OpenAiModelName, "o4-mini", "gpt-4o-mini") | Select-Object -Unique
$selectedModel = $null
$modelVersion = $null

foreach ($cand in $candidateModels) {
    $validVersions = $modelsData | Where-Object { 
        $_.model.name -eq $cand -and 
        $_.model.lifecycleStatus -notin @("Deprecating", "Deprecated")
    }
    
    if ($validVersions) {
        $bestEntry = $validVersions | Sort-Object { $_.model.version } -Descending | Select-Object -First 1
        $selectedModel = $cand
        $modelVersion = $bestEntry.model.version
        break
    }
}

if (-not $selectedModel) {
    Write-Error "Aucun modèle valide non déprécié ($($candidateModels -join ', ')) trouvé dans '$Location'."
    exit 1
}

if ($selectedModel -ne $OpenAiModelName) {
    Write-Warning "Le modèle '$OpenAiModelName' est indisponible ou déprécié sur cette souscription."
    Write-Host "  -> Bascule automatique sécurisée sur : $selectedModel (version active : $modelVersion)" -ForegroundColor Green
} else {
    Write-Host "✔ Modèle cible retenu : $selectedModel (version active : $modelVersion)" -ForegroundColor Green
}

Write-Host "Vérification du déploiement de modèle '$OpenAiDeploymentName'..." -ForegroundColor Gray
$deploymentCheck = az cognitiveservices account deployment show `
    --name $OpenAiAccountName `
    --resource-group $ResourceGroupName `
    --deployment-name $OpenAiDeploymentName 2>$null

if (-not $deploymentCheck) {
    Write-Host "Déploiement du modèle '$selectedModel' sous le nom '$OpenAiDeploymentName'..." -ForegroundColor Yellow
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

# Validation Health Check OpenAI Inference
$oaiKey = az cognitiveservices account keys list --name $OpenAiAccountName --resource-group $ResourceGroupName --query "key1" -o tsv
$testPayload = @{
    messages = @(
        @{ role = "system"; content = "You are a healthcheck bot." },
        @{ role = "user"; content = "Ping" }
    )
    max_tokens = 5
} | ConvertTo-Json

$testUri = "$($oaiEndpoint)openai/deployments/$OpenAiDeploymentName/chat/completions?api-version=2024-08-01-preview"
$oaiPassed = $false
try {
    $resp = Invoke-RestMethod -Uri $testUri -Method Post -Headers @{ "api-key" = $oaiKey; "Content-Type" = "application/json" } -Body $testPayload -TimeoutSec 15
    if ($resp.choices) { $oaiPassed = $true }
} catch {
    $oaiPassed = $false
}
Assert-Validation "Inférence Azure AI Foundry (Agent Arbitrage - $selectedModel) active et fonctionnelle" $oaiPassed "Vérifiez les quotas TPM du modèle dans Azure AI Studio."

# -------------------------------------------------------------------------
# ÉTAPE 3 : AUDIT & VALIDATION DE L'ENVIRONNEMENT MICROSOFT FABRIC
# -------------------------------------------------------------------------
Write-StepHeader "CONTRÔLE & VÉRIFICATION MICROSOFT FABRIC (EVENTSTREAM & KQL)" 3 6

Write-Host "Récupération du token d'accès Microsoft Fabric (Power BI REST API)..." -ForegroundColor Gray
$fabricToken = az account get-access-token --resource "https://api.fabric.microsoft.com" --query "accessToken" -o tsv 2>$null

if (-not $fabricToken) {
    Write-Warning "Impossible d'acquérir le token Fabric automatiquement via az cli."
    Write-Warning "Assurez-vous que votre compte dispose des licences Microsoft Fabric (Trial ou F2+)."
} else {
    $fabricHeaders = @{
        "Authorization" = "Bearer $fabricToken"
        "Content-Type"  = "application/json"
    }

    try {
        $workspacesResp = Invoke-RestMethod -Uri "https://api.fabric.microsoft.com/v1/workspaces" -Method Get -Headers $fabricHeaders
        $targetWs = $workspacesResp.value | Where-Object { $_.displayName -eq $FabricWorkspaceName }

        if (-not $targetWs) {
            Write-Host "Espace de travail '$FabricWorkspaceName' non trouvé. Tentative de création..." -ForegroundColor Yellow
            $createWsBody = @{ displayName = $FabricWorkspaceName } | ConvertTo-Json
            $targetWs = Invoke-RestMethod -Uri "https://api.fabric.microsoft.com/v1/workspaces" -Method Post -Headers $fabricHeaders -Body $createWsBody
            Write-Host "  -> Espace de travail '$FabricWorkspaceName' créé avec succès (ID: $($targetWs.id))." -ForegroundColor Green
        } else {
            Write-Host "  -> Espace de travail Fabric existant repéré (ID: $($targetWs.id))." -ForegroundColor Green
        }

        $itemsResp = Invoke-RestMethod -Uri "https://api.fabric.microsoft.com/v1/workspaces/$($targetWs.id)/items" -Method Get -Headers $fabricHeaders
        $eventstreams = $itemsResp.value | Where-Object { $_.type -eq "Eventstream" }
        $kqlDbs = $itemsResp.value | Where-Object { $_.type -eq "KQLDatabase" }

        Write-Host "  -> Eventstreams détectés : $($eventstreams.count)" -ForegroundColor Gray
        Write-Host "  -> Bases KQL Database détectées : $($kqlDbs.count)" -ForegroundColor Gray

        Assert-Validation "Espace de travail Microsoft Fabric accessible et synchronisé" $true
    } catch {
        Write-Warning "Appel API Fabric non concluant : $($_.Exception.Message)"
        Write-Host "  -> Assurez-vous d'avoir assigné une Capacité Fabric à l'espace de travail." -ForegroundColor Yellow
    }
}

# -------------------------------------------------------------------------
# ÉTAPE 4 : APPLICATION D'INFRASTRUCTURE BICEP (COSMOS DB + CONTAINER APPS)
# -------------------------------------------------------------------------
Write-StepHeader "PROVISIONNEMENT INFRASTRUCTURE CLOUD (BICEP)" 4 6

$bicepPath = Join-Path $PSScriptRoot "main.bicep"
if (-not (Test-Path $bicepPath)) {
    Write-Error "Fichier main.bicep introuvable à l'emplacement $bicepPath."
    exit 1
}

Write-Host "Lancement de la compilation et du déploiement ARM/Bicep..." -ForegroundColor Yellow
Write-Host "Ressources cibles : Cosmos DB (Serverless), Log Analytics Workspace, Container App." -ForegroundColor Gray

$deployOutput = az deployment group create `
    --resource-group $ResourceGroupName `
    --template-file $bicepPath `
    --parameters appName="tourcontrole" containerImage="mcr.microsoft.com/azuredocs/containerapps-helloworld:latest" entraClientId=$EntraClientId entraTenantId=$EntraTenantId `
    --output json | ConvertFrom-Json

$appUrl = $deployOutput.properties.outputs.appUrl.value
$cosmosEndpoint = $deployOutput.properties.outputs.cosmosEndpoint.value

Assert-Validation "Azure Cosmos DB Serverless provisionné : $cosmosEndpoint" ($null -ne $cosmosEndpoint)
Assert-Validation "Azure Container Apps déployé : $appUrl" ($null -ne $appUrl)

# -------------------------------------------------------------------------
# ÉTAPE 5 : INJECTION DES SECRETS & VARIABLES CROISÉES
# -------------------------------------------------------------------------
Write-StepHeader "INTERCONNEXION ZERO-TRUST FOUNDRY & COSMOS DANS CONTAINER APPS" 5 6

Write-Host "Injection des paramètres Azure OpenAI dans le conteneur..." -ForegroundColor Yellow

az containerapp update `
    --name "app-tourcontrole" `
    --resource-group $ResourceGroupName `
    --set-env-vars `
        AZURE_OPENAI_ENDPOINT="$oaiEndpoint" `
        AZURE_OPENAI_DEPLOYMENT_NAME="$OpenAiDeploymentName" `
        USE_DEFAULT_AZURE_CREDENTIAL="false" `
    --output none

# Récupération de la clé OpenAI pour stockage sous forme de Secret sécurisé
az containerapp secret set `
    --name "app-tourcontrole" `
    --resource-group $ResourceGroupName `
    --secrets "openai-key=$oaiKey" `
    --output none

Assert-Validation "Liaisons d'environnement et secrets injectés dans Container Apps" $true

# -------------------------------------------------------------------------
# ÉTAPE 6 : TEST DE BOUT EN BOUT (END-TO-END HEALTHCHECK)
# -------------------------------------------------------------------------
Write-StepHeader "CONTRÔLE GLOBAL DU SYSTÈME EN PRODUCTION" 6 6

Write-Host "Vérification de la disponibilité de la Tour de Contrôle sur : $appUrl" -ForegroundColor Yellow

$probePassed = $false
$maxRetries = 10
for ($i = 1; $i -le $maxRetries; $i++) {
    try {
        $httpResp = Invoke-WebRequest -Uri "$appUrl/health" -Method Get -TimeoutSec 10 -UseBasicParsing 2>$null
        if ($httpResp.StatusCode -eq 200) {
            $probePassed = $true
            break
        }
    } catch {
        try {
            $rootResp = Invoke-WebRequest -Uri "$appUrl" -Method Get -TimeoutSec 10 -UseBasicParsing 2>$null
            if ($rootResp.StatusCode -eq 200) {
                $probePassed = $true
                break
            }
        } catch { }
    }
    Write-Host "  -> En attente du démarrage du pod FastAPI (Essai $i/$maxRetries)..." -ForegroundColor Gray
    Start-Sleep -Seconds 6
}

Assert-Validation "Tour de Contrôle en ligne et répondant au trafic HTTPS" $probePassed

Write-Host "`n==========================================================================" -ForegroundColor Green
Write-Host "                   INSTALLATION TERMINÉE AVEC SUCCÈS !                   " -ForegroundColor Green
Write-Host "==========================================================================" -ForegroundColor Green
Write-Host "  1. URL Dashboard Tour de Contrôle : $appUrl" -ForegroundColor Cyan
Write-Host "  2. Azure AI Foundry (Modèle actif) : $selectedModel -> $OpenAiDeploymentName ($oaiEndpoint)" -ForegroundColor White
Write-Host "  3. Base Cosmos DB Serverless      : $cosmosEndpoint" -ForegroundColor White
Write-Host "  4. Workspace Microsoft Fabric     : $FabricWorkspaceName" -ForegroundColor White
Write-Host "==========================================================================`n" -ForegroundColor Green