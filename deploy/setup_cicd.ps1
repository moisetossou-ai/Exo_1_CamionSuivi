<#
.SYNOPSIS
    Automatisation du pipeline CI/CD pour Camion Suivi.
#>

$ErrorActionPreference = "Stop"

$ResourceGroupName = "rg-tourcontrole-prod"
$Location = "swedencentral"
$AppName = "app-tourcontrole"

Write-Host "`n==========================================================================" -ForegroundColor Cyan
Write-Host " [1/4] CREATION DU REGISTRE DE CONTENEURS (AZURE CONTAINER REGISTRY)" -ForegroundColor Cyan
Write-Host "==========================================================================" -ForegroundColor Cyan

# Détection automatique de la bonne souscription Azure basée sur le Resource Group
$rgId = az group show --name $ResourceGroupName --query id -o tsv 2>$null
if ($rgId) {
    $subId = ($rgId -split '/')[2]
    az account set --subscription $subId
    Write-Host "[INFO] Souscription alignee sur le groupe de ressources : $subId" -ForegroundColor Gray
} else {
    $subId = az account show --query id -o tsv
}

$acrName = "acrtourcontrole$(Get-Random -Min 1000 -Max 9999)"
Write-Host "Creation du registre : $acrName..." -ForegroundColor Yellow
az acr create --name $acrName --resource-group $ResourceGroupName --sku Basic --admin-enabled true --output none

$acrLoginServer = az acr show --name $acrName --query loginServer -o tsv
$acrUsername = az acr credential show --name $acrName --query username -o tsv
$acrPassword = az acr credential show --name $acrName --query "passwords[0].value" -o tsv

Write-Host "[OK] Registre cree et acces administrateur recuperes." -ForegroundColor Green

Write-Host "`n==========================================================================" -ForegroundColor Cyan
Write-Host " [2/4] CREATION DU SERVICE PRINCIPAL (IDENTITE GITHUB ACTIONS)" -ForegroundColor Cyan
Write-Host "==========================================================================" -ForegroundColor Cyan

$spName = "GitHub-TourControle-Deploy"

Write-Host "Generation du SPN avec droits 'Contributor' sur la souscription cible..." -ForegroundColor Yellow
$spAuthJson = az ad sp create-for-rbac --name $spName --role contributor --scopes "/subscriptions/$subId/resourceGroups/$ResourceGroupName" --json-auth

Write-Host "[OK] Service Principal genere." -ForegroundColor Green

Write-Host "`n==========================================================================" -ForegroundColor Cyan
Write-Host " [3/4] INJECTION DES SECRETS DANS GITHUB (via GH CLI)" -ForegroundColor Cyan
Write-Host "==========================================================================" -ForegroundColor Cyan

Write-Host "Verification de la connexion GitHub CLI..." -ForegroundColor Gray
$ghStatus = gh auth status 2>&1
if ($ghStatus -match "not logged into") {
    Write-Error "GitHub CLI non authentifie. Lancez 'gh auth login' avant d'executer ce script."
    exit 1
}

Write-Host "Envoi des secrets vers le depot GitHub..." -ForegroundColor Yellow
$acrLoginServer | gh secret set REGISTRY_LOGIN_SERVER
$acrUsername | gh secret set REGISTRY_USERNAME
$acrPassword | gh secret set REGISTRY_PASSWORD
$spAuthJson | gh secret set AZURE_CREDENTIALS

Write-Host "[OK] Secrets injectes avec succes dans GitHub." -ForegroundColor Green

Write-Host "`n==========================================================================" -ForegroundColor Cyan
Write-Host " [4/4] GENERATION DU WORKFLOW ET DECLENCHEMENT DU DEPLOIEMENT" -ForegroundColor Cyan
Write-Host "==========================================================================" -ForegroundColor Cyan

$githubDir = Join-Path (Split-Path $PSScriptRoot -Parent) ".github\workflows"
if (-not (Test-Path $githubDir)) {
    New-Item -Path $githubDir -ItemType Directory -Force | Out-Null
}

$workflowPath = Join-Path $githubDir "deploy.yml"
Write-Host "Generation du fichier de pipeline CI/CD : $workflowPath" -ForegroundColor Yellow

$yamlContent = @"
name: Build and Deploy to Azure Container Apps

on:
  push:
    branches:
      - main
    paths-ignore:
      - 'deploy/**'
      - '*.md'
  workflow_dispatch:

jobs:
  build-and-deploy:
    runs-on: ubuntu-latest
    steps:
      - name: Checkout code
        uses: actions/checkout@v4

      - name: Login to Azure
        uses: azure/login@v2
        with:
          creds: `${{ secrets.AZURE_CREDENTIALS }}

      - name: Login to Azure Container Registry
        uses: azure/docker-login@v2
        with:
          login-server: `${{ secrets.REGISTRY_LOGIN_SERVER }}
          username: `${{ secrets.REGISTRY_USERNAME }}
          password: `${{ secrets.REGISTRY_PASSWORD }}

      - name: Build and Push Docker image
        run: |
          docker build -t `${{ secrets.REGISTRY_LOGIN_SERVER }}/app-camion-suivi:`${{ github.sha }} -t `${{ secrets.REGISTRY_LOGIN_SERVER }}/app-camion-suivi:latest .
          docker push `${{ secrets.REGISTRY_LOGIN_SERVER }}/app-camion-suivi --all-tags

      - name: Deploy to Azure Container Apps
        run: |
          az containerapp update \
            --name $AppName \
            --resource-group $ResourceGroupName \
            --image `${{ secrets.REGISTRY_LOGIN_SERVER }}/app-camion-suivi:`${{ github.sha }}
"@

$yamlContent | Set-Content -Path $workflowPath -Encoding UTF8

Write-Host "Commit et Push vers GitHub pour declencher l'action..." -ForegroundColor Yellow
Set-Location (Split-Path $PSScriptRoot -Parent)
git add .github/workflows/deploy.yml
git commit -m "ci: automatisation complete (fix multi-subscription et az containerapp update)"
git push origin main

Write-Host "`n==========================================================================" -ForegroundColor Green
Write-Host "          PIPELINE DEPLOYE ! LE BUILD EST EN COURS SUR GITHUB          " -ForegroundColor Green
Write-Host "==========================================================================" -ForegroundColor Green
Write-Host "[INFO] Suivez l'avancement ici : https://github.com/moisetossou-beep/Exo_1_CamionSuivi/actions" -ForegroundColor Cyan
Write-Host "==========================================================================`n" -ForegroundColor Green