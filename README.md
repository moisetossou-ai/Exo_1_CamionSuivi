# Tour de ContrÃ´le Logistique & Arbitrage Agentique (Microsoft Fabric + LangGraph)

SystÃ¨me d'arbitrage autonome de flotte de transport connectÃ© Ã  Microsoft Fabric Eventstream, avec supervision HITL (*Human-in-the-Loop*) et persistance d'Ã©tat SQLite.

---

## 1. PrÃ©requis

### Environnement local
- **Python 3.11** impÃ©ratif (support natif de `datetime.UTC`, typage moderne et compatibilitÃ© des binaires C).
- **Azure CLI** (`az`) installÃ© sur le poste pour l'authentification Entra ID silencieuse via `DefaultAzureCredential`.

### Infrastructure Cloud (Microsoft Fabric & Azure)
- **Espace de travail Microsoft Fabric** avec un **Eventstream** actif configurÃ© en sortie AMQP (compatible Event Hubs).
- **Microsoft Fabric KQL Database (Eventhouse)** opÃ©rationnelle, avec les droits de lecture/Ã©criture attribuÃ©s au compte Entra ID utilisÃ©.
- **Passerelle Azure API Management (APIM)** ou ressource **Azure OpenAI** dÃ©ployÃ©e avec le modÃ¨le GPT cible configurÃ© et accessible.

---

## 2. Installation Rapide

Clonez le dÃ©pÃ´t, crÃ©ez l'environnement virtuel et installez l'ensemble des dÃ©pendances stabilisÃ©es :

```bash
# Cloner le dÃ©pÃ´t
git clone <URL_DU_DEPOT>
cd Exo_1_CamionSuivi

# Initialiser le venv sous Python 3.11
# Sur Windows :
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1

# Sur Linux / macOS :
python3.11 -m venv .venv
source .venv/bin/activate

# Installer les dÃ©pendances
pip install --upgrade pip
pip install -r requirements.txt
## Module Météo Routière (En cours de développement par la collaboration)
Ce module surveillera les alertes verglas et tempête sur les axes autoroutiers majeurs.

### Hotline Astreinte Frigo 24/7
En cas d'incident P3 non résolu : **+33 1 80 00 00 00** (Support Technique Logistique).
