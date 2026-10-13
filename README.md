# Tour de Contrôle Logistique & Arbitrage Agentique (Microsoft Fabric + LangGraph)

Système d'arbitrage autonome de flotte de transport connecté à Microsoft Fabric Eventstream, avec supervision HITL (*Human-in-the-Loop*) et persistance d'état SQLite.

---

## 1. Prérequis Système

* **Python 3.11** impératif (support natif de `datetime.UTC` et typage moderne).
* **Azure CLI** (`az login`) pour l'authentification Entra ID silencieuse sur Microsoft Fabric KQL.
* Accès à une ressource Azure OpenAI (ou passerelle Azure APIM).

---

## 2. Installation Rapide

Clonez le dépôt, créez l'environnement virtuel et installez l'ensemble des dépendances stabilisées :

```bash
# Cloner le dépôt
git clone <URL_DU_DEPOT>
cd Exo_1_CamionSuivi

# Initialiser le venv sous Python 3.11
# Sur Windows :
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1

# Sur Linux / macOS :
python3.11 -m venv .venv
source .venv/bin/activate

# Installer les dépendances
pip install --upgrade pip
pip install -r requirements.txt
```

---

## 3. Configuration de l'environnement (`.env`)

Créez un fichier `.env` à la racine en vous basant sur la structure suivante (**ne committez jamais vos clés secrètes sur GitHub**) :

```ini
# --- Azure OpenAI / APIM Gateway ---
AZURE_APIM_ENDPOINT=https://<votre-apim>.azure-api.net/<api-name>
AZURE_OPENAI_DEPLOYMENT=<votre-deployment-gpt>
AZURE_OPENAI_API_VERSION=2024-08-01-preview
AZURE_APIM_SUBSCRIPTION_KEY=<votre-cle-apim>

# --- Microsoft Fabric Eventstream (Consumer AMQP) ---
FABRIC_CONSUMER_CONNECTION_STRING="Endpoint=sb://<hub>.servicebus.windows.net/;..."
FABRIC_CONSUMER_EVENTHUB_NAME="<nom-de-l-eventhub>"
FABRIC_CONSUMER_GROUP="<consumer-group>"

# --- Microsoft Fabric KQL Database ---
FABRIC_KQL_QUERY_URI=https://<cluster>.kusto.fabric.microsoft.com
FABRIC_KQL_DATABASE_NAME=<nom-database-kql>
USE_DEFAULT_AZURE_CREDENTIAL=true
```

---

## 4. Démarrage de l'Application

### A. Connexion Azure (une seule fois)
Pour éviter toute invite de connexion interactive répétée dans le navigateur :
```bash
az login
```

### B. Contrôle Qualité (Linter Ruff)
```bash
ruff check .
```

### C. Lancement du Serveur de Contrôle (FastAPI + WebSocket)
```bash
uvicorn main:app --reload
```
L'interface et l'API sont accessibles sur : **`http://127.0.0.1:8000`**

### D. Lancement du Consommateur Autonome (Optionnel / Dédié)
```bash
python fabric_agent_consumer.py
```