<#
.SYNOPSIS
    Automatisation 100% Zero-Touch de l infrastructure CI/CD.
    IDEMPOTENT : CREE LE GROUPE DE RESSOURCES SI MANQUANT.
#>

$ErrorActionPreference = "Stop"

$ResourceGroupName = "rg-tourcontrole-prod"
$Location = "swedencentral"
$AppName = "app-tourcontrole"

Write-Host "==========================================================================" -ForegroundColor Cyan
Write-Host " [1/3] PREPARATION ET CREATION DU REGISTRE DE CONTENEURS (ACR)" -ForegroundColor Cyan
Write-Host "==========================================================================" -ForegroundColor Cyan

$subId = az account show --query id -o tsv

Write-Host "Verification du groupe de ressources '$ResourceGroupName'..." -ForegroundColor Gray
$rgExists = az group exists --name $ResourceGroupName
if ($rgExists -match "false") {
    Write-Host "Creation automatique du groupe de ressources..." -ForegroundColor Yellow
    az group create --name $ResourceGroupName --location $Location --output none
    Write-Host "Groupe de ressources cree avec succes." -ForegroundColor Green
} else {
    Write-Host "Groupe de ressources existant trouve." -ForegroundColor Green
}

Write-Host "Verification du fournisseur Microsoft.ContainerRegistry..." -ForegroundColor Gray
$providerState = az provider show -n Microsoft.ContainerRegistry --query registrationState -o tsv
if ($providerState -ne "Registered") {
    Write-Host "Enregistrement automatique du fournisseur (cela peut prendre 1 a 2 minutes)..." -ForegroundColor Yellow
    az provider register --namespace Microsoft.ContainerRegistry
    while ((az provider show -n Microsoft.ContainerRegistry --query registrationState -o tsv) -ne "Registered") {
        Write-Host "Attente de l enregistrement cote Azure..." -ForegroundColor Gray
        Start-Sleep -Seconds 10
    }
    Write-Host "Fournisseur enregistre avec succes !" -ForegroundColor Green
} else {
    Write-Host "Fournisseur deja enregistre." -ForegroundColor Green
}

$acrName = "acrtourcontrole$(Get-Random -Min 1000 -Max 9999)"
Write-Host "Creation du registre : $acrName..." -ForegroundColor Yellow
az acr create --name $acrName --resource-group $ResourceGroupName --sku Basic --admin-enabled true --output none

$acrLoginServer = az acr show --name $acrName --query loginServer -o tsv
$acrUsername = az acr credential show --name $acrName --query username -o tsv
$acrPassword = az acr credential show --name $acrName --query "passwords[0].value" -o tsv

Write-Host "[OK] Registre cree et acces administrateur recuperes." -ForegroundColor Green

Write-Host "==========================================================================" -ForegroundColor Cyan
Write-Host " [2/3] CREATION DU SERVICE PRINCIPAL (IDENTITE GITHUB ACTIONS)" -ForegroundColor Cyan
Write-Host "==========================================================================" -ForegroundColor Cyan

$spName = "GitHub-TourControle-Deploy"
Write-Host "Verification de l App Registration CI/CD..." -ForegroundColor Gray
$APP_ID = az ad app list --display-name $spName --query "[0].appId" -o tsv

if (-not $APP_ID) {
    Write-Host "Creation de l App Registration..." -ForegroundColor Yellow
    $APP_ID = az ad app create --display-name $spName --query appId -o tsv
} else {
    Write-Host "App Registration existante trouvee ($APP_ID). Reutilisation..." -ForegroundColor Green
}

Write-Host "Verification du Service Principal..." -ForegroundColor Gray
$ASSIGNEE_OBJECT_ID = az ad sp list --all --filter "appId eq '$APP_ID'" --query "[0].id" -o tsv

if (-not $ASSIGNEE_OBJECT_ID) {
    Write-Host "Instanciation du Service Principal avec gestion du delai..." -ForegroundColor Yellow
    $maxAttempts = 24
    $attempt = 1
    
    $oldErrorAction = $ErrorActionPreference
    $ErrorActionPreference = "Continue" 

    while ($attempt -le $maxAttempts) {
        Write-Host "En attente de la replication globale Entra ID (Tentative $attempt / $maxAttempts)..." -ForegroundColor Gray
        $ASSIGNEE_OBJECT_ID = az ad sp create --id $APP_ID --query id -o tsv 2>$null
        
        if ($ASSIGNEE_OBJECT_ID) {
            Write-Host "Service Principal genere automatiquement avec succes !" -ForegroundColor Green
            break
        }
        Start-Sleep -Seconds 10
        $attempt++
    }
    $ErrorActionPreference = $oldErrorAction

    if (-not $ASSIGNEE_OBJECT_ID) {
        Write-Error "CRITICAL ERROR : Impossible de creer le Service Principal."
        exit 1
    }
} else {
    Write-Host "Service Principal existant trouve. Reutilisation..." -ForegroundColor Green
}

Write-Host "Attribution automatique des droits RBAC..." -ForegroundColor Yellow
$roleExists = az role assignment list --assignee $ASSIGNEE_OBJECT_ID --role contributor --scope "/subscriptions/$subId/resourceGroups/$ResourceGroupName" --query "[0].id" -o tsv
if (-not $roleExists) {
    az role assignment create --role contributor --subscription $subId --assignee-object-id $ASSIGNEE_OBJECT_ID --assignee-principal-type ServicePrincipal --scope "/subscriptions/$subId/resourceGroups/$ResourceGroupName" 2>$null
}

Write-Host "Generation du mot de passe pour le Service Principal..." -ForegroundColor Yellow
$spPassword = az ad app credential reset --id $APP_ID --append --query password -o tsv
$tenantId = az account show --query tenantId -o tsv

$authObj = @{
    clientId = $APP_ID
    clientSecret = $spPassword
    subscriptionId = $subId
    tenantId = $tenantId
}
$spAuthJson = $authObj | ConvertTo-Json -Compress

Write-Host "[OK] Service Principal configure et identifiants generes." -ForegroundColor Green

Write-Host "==========================================================================" -ForegroundColor Cyan
Write-Host " [3/3] INJECTION DES SECRETS DANS GITHUB (via GH CLI)" -ForegroundColor Cyan
Write-Host "==========================================================================" -ForegroundColor Cyan

Write-Host "Verification de la connexion GitHub CLI..." -ForegroundColor Gray
$ghStatus = gh auth status 2>&1
if ($ghStatus -match "not logged into") {
    Write-Error "GitHub CLI non authentifie. Lancez gh auth login avant de lancer ce script."
    exit 1
}

Write-Host "Envoi des secrets vers le depot GitHub..." -ForegroundColor Yellow
$acrLoginServer | gh secret set REGISTRY_LOGIN_SERVER
$acrUsername | gh secret set REGISTRY_USERNAME
$acrPassword | gh secret set REGISTRY_PASSWORD
$spAuthJson | gh secret set AZURE_CREDENTIALS

Write-Host "[OK] Secrets injectes avec succes dans GitHub." -ForegroundColor Green
Write-Host "==========================================================================" -ForegroundColor Green
Write-Host " TERMINÉ ! TON PIPELINE EXISTANT VA MAINTENANT SE LANCER AUTOMATIQUEMENT" -ForegroundColor Green
Write-Host "==========================================================================" -ForegroundColor Green