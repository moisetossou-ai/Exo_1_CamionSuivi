Set-Location "H:\FORMATION MS FABRIC\Exo_1_CamionSuivi"

# 1. Démarrage FastAPI
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location 'H:\FORMATION MS FABRIC\Exo_1_CamionSuivi'; .\.venv\Scripts\Activate.ps1; uvicorn main:app --reload --port 8000"

# 2. Pause de 3 secondes
Start-Sleep -Seconds 3

# 3. Ouverture du navigateur
Start-Process "http://localhost:8000"

# 4. Démarrage Simulateur Télématique Eventstream (2 évts/min avec incidents)
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location 'H:\FORMATION MS FABRIC\Exo_1_CamionSuivi'; .\.venv\Scripts\Activate.ps1; python fabric_realtime_simulator.py"