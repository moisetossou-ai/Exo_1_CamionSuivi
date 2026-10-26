<#
.SYNOPSIS
    Script d'installation automatisé pour la Tour de Contrôle Logistique Zero-Trust.
.DESCRIPTION
    Vérifie les prérequis (Python, Git), crée le venv, installe les dépendances,
    initialise le fichier .env et lance l'application locale.
#>

param (
    [switch]$SkipRun = $false
)

$ErrorActionPreference = "Stop"

Write-Host "==================================================================" -ForegroundColor Cyan
Write-Host "  INSTALLATION DE LA TOUR DE CONTRÔLE LOGISTIQUE (FASTAPI & IA)   " -ForegroundColor Cyan
Write-Host "==================================================================" -ForegroundColor Cyan

# 1. Vérification de Python
Write-Host "`n[1/5] Vérification de l'environnement Python..." -ForegroundColor Yellow
try {
    $pyVersion = python --version 2>&1
    Write-Host " -> $pyVersion détecté." -ForegroundColor Green
} catch {
    Write-Host "❌ Erreur : Python 3.10+ n'est pas installé ou n'est pas dans le PATH." -ForegroundColor Red
    Write-Host "Veuillez installer Python via https://www.python.org/downloads/ (pensez à cocher 'Add Python to PATH')." -ForegroundColor Red
    Exit 1
}

# 2. Création de l'environnement virtuel (.venv)
Write-Host "`n[2/5] Configuration du dossier d'environnement virtuel (.venv)..." -ForegroundColor Yellow
if (-not (Test-Path ".venv")) {
    python -m venv .venv
    Write-Host " -> Environnement .venv créé." -ForegroundColor Green
} else {
    Write-Host " -> Environnement .venv existant détecté." -ForegroundColor Green
}

$VENV_PYTHON = ".venv\Scripts\python.exe"
$VENV_PIP = ".venv\Scripts\pip.exe"

# 3. Mise à niveau de pip et installation des dépendances
Write-Host "`n[3/5] Installation des dépendances (requirements.txt)..." -ForegroundColor Yellow
& $VENV_PIP install --upgrade pip --quiet
& $VENV_PIP install -r requirements.txt --quiet
Write-Host " -> Dépendances installées avec succès." -ForegroundColor Green

# 4. Configuration du fichier d'environnement (.env)
Write-Host "`n[4/5] Vérification du fichier de configuration (.env)..." -ForegroundColor Yellow
if (-not (Test-Path ".env")) {
    if (Test-Path ".env.example") {
        Copy-Item ".env.example" ".env"
        Write-Host " -> Fichier .env créé à partir de .env.example." -ForegroundColor Green
        Write-Host "⚠️ Pensez à ajuster vos chaînes de connexion Fabric/Azure dans le fichier .env !" -ForegroundColor Magenta
    } else {
        New-Item -ItemType File -Name ".env" | Out-Null
        Set-Content -Path ".env" -Value @"
FABRIC_CONSUMER_CONNECTION_STRING=
FABRIC_CONSUMER_EVENTHUB_NAME=
FABRIC_CONSUMER_GROUP=`$Default
USE_DEFAULT_AZURE_CREDENTIAL=true
"@
        Write-Host " -> Nouveau fichier .env squelette généré." -ForegroundColor Green
    }
} else {
    Write-Host " -> Fichier .env déjà présent." -ForegroundColor Green
}

# 5. Démarrage de l'application
if (-not $SkipRun) {
    Write-Host "`n[5/5] Lancement du serveur Tour de Contrôle..." -ForegroundColor Yellow
    Write-Host " -> L'interface sera accessible sur : http://localhost:8000" -ForegroundColor Cyan
    Write-Host " -> Appuyez sur [CTRL + C] pour arrêter le serveur à tout moment.`n" -ForegroundColor Gray
    
    & $VENV_PYTHON -m uvicorn main:app --reload --host 0.0.0.0 --port 8000
} else {
    Write-Host "`n✅ Installation terminée sans démarrage (--SkipRun activé)." -ForegroundColor Green
}