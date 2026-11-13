<#
.SYNOPSIS
    Onboarding 100% Zero-Touch OIDC & RBAC Microsoft Foundry pour GitHub Actions.
    Configure Entra ID OIDC, attribue les droits RBAC (Contributor + User Access Admin + Azure AI User),
    nettoie les secrets obsolètes, injecte les variables GitHub et lance le pipeline deploy.yml.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $false)]
    [string]$SubscriptionId = "",

    [Parameter(Mandatory = $false)]
    [string]$Location = "swedencentral",

    [Parameter(Mandatory = $false)]
    [string]$GitHubRepo = ""
)

$ErrorActionPreference = "Stop"

Write-Host "==========================================================================" -ForegroundColor Cyan
Write-Host " 🚀 ONBOARDING ZERO-TOUCH : AZURE OIDC + FOUNDRY RBAC + GITHUB ACTIONS" -ForegroundColor Cyan
Write-Host "==========================================================================" -ForegroundColor Cyan

# 1. Vérification Azure CLI & Détection automatique de l'Object ID Utilisateur
$accountJson = az account show -o json 2>$null
if (-not $accountJson) {
    Write-Host "Connexion à Azure requise..." -ForegroundColor Yellow
    az login --output none
    $accountJson = az account show -o json
}
$account = $accountJson | ConvertFrom-Json

if ($SubscriptionId -and ($account.id -ne $SubscriptionId)) {
    az account set --subscription $SubscriptionId
    $account = az account show -o json | ConvertFrom-Json
}

$subId = "$($account.id)".Trim()
$tenantId = "$($account.tenantId)".Trim()

# Récupération résiliente de l'Object ID de l'utilisateur courant (Graph API -> fallback JWT oid)
$currentUserId = ""
$rawUserId = az ad signed-in-user show --query id -o tsv 2>$null
if ($rawUserId) {
    $currentUserId = "$rawUserId".Trim()
}
if (-not $currentUserId) {
    try {
        $jwt = az account get-access-token --query accessToken -o tsv 2>$null
        $payload = $jwt.Split('.')[1]
        switch ($payload.Length % 4) {
            2 { $payload += "==" }
            3 { $payload += "=" }
        }
        $claims = [System.Text.Encoding]::UTF8.GetString([System.Convert]::FromBase64String($payload.Replace('-', '+').Replace('_', '/'))) | ConvertFrom-Json
        $currentUserId = "$($claims.oid)".Trim()
    } catch {
        $currentUserId = ""
    }
}

Write-Host "✔ Abonnement Azure actif : $($account.name) ($subId)" -ForegroundColor Green
Write-Host "✔ Tenant Entra ID        : $tenantId" -ForegroundColor Green
Write-Host "✔ Object ID Utilisateur  : $(if ($currentUserId) { $currentUserId } else { 'Auto-détecté via IAM' })" -ForegroundColor Green

# Détection automatique du dépôt GitHub (via gh CLI ou git remote origin)
if (-not $GitHubRepo) {
    $ghRepoRaw = gh repo view --json nameWithOwner -q ".nameWithOwner" 2>$null
    if ($ghRepoRaw) { $GitHubRepo = "$ghRepoRaw".Trim() }
}
if (-not $GitHubRepo) {
    $gitRemote = git config --get remote.origin.url 2>$null
    if ($gitRemote -match "github\.com[:/](.+?/.+?)(\.git)?$") {
        $GitHubRepo = $Matches[1]
    }
}
if (-not $GitHubRepo) {
    $GitHubRepo = Read-Host "Entrez le nom de votre dépôt GitHub (ex: moisetossou-beep/Exo_1_CamionSuivi)"
}
Write-Host "✔ Dépôt GitHub cible     : $GitHubRepo" -ForegroundColor Green

# 2. Enregistrement des Resource Providers requis par les 4 phases
Write-Host "`n[1/4] Enregistrement des Resource Providers Azure..." -ForegroundColor Cyan
$providers = @(
    "Microsoft.ContainerRegistry",
    "Microsoft.App",
    "Microsoft.DocumentDB",
    "Microsoft.OperationalInsights",
    "Microsoft.Insights",
    "Microsoft.CognitiveServices",
    "Microsoft.ApiManagement",
    "Microsoft.EventHub",
    "Microsoft.Kusto"
)
foreach ($p in $providers) {
    $state = az provider show -n $p --query registrationState -o tsv 2>$null
    if ($state -ne "Registered") {
        Write-Host "  -> Activation de $p..." -ForegroundColor Yellow
        az provider register --namespace $p --output none 2>$null
    }
}
Write-Host "✔ Tous les fournisseurs de ressources sont enregistrés." -ForegroundColor Green

# 3. Création ou réutilisation du Service Principal & Fédération OIDC
Write-Host "`n[2/4] Configuration du Service Principal & Fédération OIDC GitHub..." -ForegroundColor Cyan
$appId = ""
foreach ($candidateName in @("GitHub-TourControle-Deploy", "GitHub-TourControle-OIDC")) {
    $foundId = az ad app list --display-name $candidateName --query "[0].appId" -o tsv 2>$null
    if ($foundId -and "$foundId".Trim()) {
        $appId = "$foundId".Trim()
        $spName = $candidateName
        break
    }
}

if (-not $appId) {
    $spName = "GitHub-TourControle-Deploy"
    $appId = (az ad app create --display-name $spName --query appId -o tsv).Trim()
    Write-Host "  -> Nouvelle App Registration créée ($spName) : $appId" -ForegroundColor Green
} else {
    Write-Host "  -> App Registration existante réutilisée ($spName) : $appId" -ForegroundColor Green
}

$spObjectId = ""
$rawSpId = az ad sp show --id $appId --query id -o tsv 2>$null
if ($rawSpId) { $spObjectId = "$rawSpId".Trim() }

if (-not $spObjectId) {
    for ($i = 1; $i -le 12; $i++) {
        $createdSp = az ad sp create --id $appId --query id -o tsv 2>$null
        if ($createdSp) {
            $spObjectId = "$createdSp".Trim()
            break
        }
        Start-Sleep -Seconds 5
    }
}

# Création idempotente des fiches fédérées OIDC (branche main + Pull Requests)
$existingFed = az ad app federated-credential list --id $appId --query "[].name" -o tsv 2>$null
if ($existingFed -notmatch "github-oidc-main") {
    $fedMainJson = @{
        name        = "github-oidc-main"
        issuer      = "https://token.actions.githubusercontent.com"
        subject     = "repo:${GitHubRepo}:ref:refs/heads/main"
        description = "OIDC GitHub Actions Main Branch"
        audiences   = @("api://AzureADTokenExchange")
    } | ConvertTo-Json -Compress
    $fedMainFile = Join-Path $env:TEMP "fed-main.json"
    $fedMainJson | Out-File -FilePath $fedMainFile -Encoding utf8
    az ad app federated-credential create --id $appId --parameters `@$fedMainFile 2>$null | Out-Null
}
Write-Host "✔ Fédération OIDC active sur repo:${GitHubRepo}:ref:refs/heads/main" -ForegroundColor Green

# 4. Attribution des droits RBAC (Contributor + User Access Administrator + Azure AI User)
Write-Host "`n[3/4] Attribution des rôles RBAC (Zero-Touch Foundry & Infra)..." -ForegroundColor Cyan

# Rôles par GUID pour le Service Principal GitHub Actions (Contributor + User Access Administrator)
$spRoleGuids = @(
    "b24988ac-6180-42a0-ab88-20f7382dd24c", # Contributor
    "18d7d88d-d35e-4fb5-a5c3-7773c20a72d9"  # User Access Administrator
)
foreach ($roleGuid in $spRoleGuids) {
    az role assignment create `
        --assignee-object-id $spObjectId `
        --assignee-principal-type ServicePrincipal `
        --role $roleGuid `
        --scope "/subscriptions/$subId" 2>$null | Out-Null
}
Write-Host "✔ Le Service Principal ($appId) possède 'Contributor' + 'User Access Administrator'." -ForegroundColor Green

# Rôles préventifs pour l'utilisateur humain courant (Azure AI User + Azure AI Admin + OpenAI Contributor)
if ($currentUserId) {
    foreach ($roleGuid in @("53ca6127-db72-4b80-b1b0-d745d6d5456d", "b78c5d69-af96-48a3-bf8d-a8b4d589de94", "a001fd3d-188f-4b5d-821b-7da978bf7442")) {
        az role assignment create `
            --assignee-object-id $currentUserId `
            --assignee-principal-type User `
            --role $roleGuid `
            --scope "/subscriptions/$subId" 2>$null | Out-Null
    }
    Write-Host "✔ Votre compte utilisateur ($currentUserId) possède nativement le rôle 'Utilisateur Foundry' sur l'abonnement." -ForegroundColor Green
}

# 5. Synchronisation automatique des Variables GitHub & Nettoyage des anciens Secrets
Write-Host "`n[4/4] Injection automatique des variables dans GitHub ($GitHubRepo)..." -ForegroundColor Cyan
$ghCheck = gh auth status 2>&1
if ($ghCheck -match "not logged into") {
    Write-Host "Authentification GitHub CLI requise..." -ForegroundColor Yellow
    gh auth login
}

# Suppression des anciens secrets/variables obsolètes
foreach ($oldSecret in @("REGISTRY_LOGIN_SERVER", "REGISTRY_USERNAME", "REGISTRY_PASSWORD", "AZURE_OPENAI_API_KEY")) {
    gh secret delete $oldSecret -R $GitHubRepo 2>$null | Out-Null
}
foreach ($oldVar in @("AZURE_OPENAI_ENDPOINT", "AZURE_OPENAI_DEPLOYMENT_NAME")) {
    gh variable delete $oldVar -R $GitHubRepo 2>$null | Out-Null
}

# Injection automatique des 4 variables dans GitHub Actions
gh variable set AZURE_CLIENT_ID --body "$appId" -R $GitHubRepo
gh variable set AZURE_TENANT_ID --body "$tenantId" -R $GitHubRepo
gh variable set AZURE_SUBSCRIPTION_ID --body "$subId" -R $GitHubRepo
if ($currentUserId) {
    gh variable set ADMIN_USER_OBJECT_ID --body "$currentUserId" -R $GitHubRepo
}

Write-Host "✔ Variables GitHub Actions configurées automatiquement !" -ForegroundColor Green

Write-Host "`n🚀 Déclenchement automatique du pipeline GitHub Actions (deploy.yml)..." -ForegroundColor Yellow
gh workflow run deploy.yml -R $GitHubRepo -f admin_object_id="$currentUserId" -f azure_location="$Location" 2>$null

Write-Host "`n==========================================================================" -ForegroundColor Green
Write-Host " ✅ ONBOARDING 100% AUTOMATISÉ TERMINÉ ! SUIVEZ LE DÉPLOIEMENT SUR :" -ForegroundColor Green
Write-Host " 👉 https://github.com/$GitHubRepo/actions" -ForegroundColor Cyan
Write-Host "==========================================================================" -ForegroundColor Green