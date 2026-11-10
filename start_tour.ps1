Set-Location $PSScriptRoot

# 1. Démarrage FastAPI (Backend & Interface Web)
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$PSScriptRoot'; .\.venv\Scripts\Activate.ps1; uvicorn main:app --reload --port 8000"

# 2. Démarrage du Consommateur IA (Filtre FinOps & LangGraph)
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$PSScriptRoot'; .\.venv\Scripts\Activate.ps1; python fabric_agent_consumer.py"

# 3. Pause de 6 secondes pour laisser le temps aux serveurs de se connecter
Start-Sleep -Seconds 6

# 4. Ouverture du navigateur
Start-Process "http://localhost:8000"

# 5. Démarrage Simulateur Télématique Eventstream (Générateur de camions et d'incidents)
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$PSScriptRoot'; .\.venv\Scripts\Activate.ps1; python fabric_realtime_simulator.py"