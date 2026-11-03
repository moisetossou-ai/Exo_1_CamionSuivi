$ErrorActionPreference = "Stop"

# Variables
$APP_NAME = "sp-github-actions-tourcontrole"
$GITHUB_ORG = "moisetossou-beep"
$GITHUB_REPO = "Exo_1_CamionSuivi"
$GITHUB_BRANCH = "main"

Write-Host "🚀 Démarrage du First-Bootstrap de l'identité OIDC..." -ForegroundColor Cyan

# 1. Récupération de l'abonnement actif
$SUBSCRIPTION_ID = az account show --query id -o tsv
$TENANT_ID = az account show --query tenantId -o tsv
Write-Host "Abonnement cible : $SUBSCRIPTION_ID"

# 2. Création de l'application Entra ID
Write-Host "Création de l'App Registration ($APP_NAME)..."
$APP_ID = az ad app create --display-name $APP_NAME --query appId -o tsv
$OBJECT_ID = az ad app show --id $APP_ID --query id -o tsv

# 3. Création du Service Principal associé
Write-Host "Création du Service Principal (clone système)..."
$ASSIGNEE_OBJECT_ID = az ad sp create --id $APP_ID --query id -o tsv

# 4. Attribution du rôle Contributeur
Write-Host "Attente de 15s pour la réplication globale Graph API..."
Start-Sleep -Seconds 15
Write-Host "Attribution du rôle Contributeur sur l'abonnement..."
az role assignment create --role contributor --subscription $SUBSCRIPTION_ID --assignee-object-id $ASSIGNEE_OBJECT_ID --assignee-principal-type ServicePrincipal --scope "/subscriptions/$SUBSCRIPTION_ID"

# 5. Création des identifiants fédérés (OIDC)
Write-Host "Configuration de la Workload Identity Federation (WIF)..."
$jsonParams = @"
{
  "name": "github-actions-federation",
  "issuer": "https://token.actions.githubusercontent.com",
  "subject": "repo:$GITHUB_ORG/$GITHUB_REPO:ref:refs/heads/$GITHUB_BRANCH",
  "description": "Deploiement depuis GitHub Actions sans secret",
  "audiences": [
    "api://AzureADTokenExchange"
  ]
}
"@
$jsonParams | Out-File -FilePath "oidc_params.json" -Encoding utf8

az ad app federated-credential create --id $OBJECT_ID --parameters "@oidc_params.json"
Remove-Item "oidc_params.json"

Write-Host "===========================================================" -ForegroundColor Green
Write-Host "✅ AMORÇAGE RÉUSSI : Identité OIDC opérationnelle" -ForegroundColor Green
Write-Host "===========================================================" -ForegroundColor Green
Write-Host "Va dans GitHub > Settings > Secrets and variables > Actions"
Write-Host "Ajoute ces 3 VARIABLES (et non des Secrets) :"
Write-Host "AZURE_CLIENT_ID       : $APP_ID" -ForegroundColor Yellow
Write-Host "AZURE_TENANT_ID       : $TENANT_ID" -ForegroundColor Yellow
Write-Host "AZURE_SUBSCRIPTION_ID : $SUBSCRIPTION_ID" -ForegroundColor Yellow
Write-Host "===========================================================" -ForegroundColor Green