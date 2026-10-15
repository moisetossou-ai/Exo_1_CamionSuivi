# Tour de Contrôle Logistique & Arbitrage Agentique (Microsoft Fabric + LangGraph)

Système d'arbitrage autonome de flotte de transport connecté à Microsoft Fabric Eventstream, avec supervision HITL (*Human-in-the-Loop*) et persistance d'état SQLite.

---

## 1. Prérequis

### Environnement local
- **Python 3.11** impératif (support natif de `datetime.UTC`, typage moderne et compatibilité des binaires C).
- **Azure CLI** (`az`) installé sur le poste pour l'authentification Entra ID silencieuse via `DefaultAzureCredential`.

### Infrastructure Cloud (Microsoft Fabric & Azure)
- **Espace de travail Microsoft Fabric** avec un **Eventstream** actif configuré en sortie AMQP (compatible Event Hubs).
- **Microsoft Fabric KQL Database (Eventhouse)** opérationnelle, avec les droits de lecture/écriture attribués au compte Entra ID utilisé.
- **Passerelle Azure API Management (APIM)** ou ressource **Azure OpenAI** déployée avec le modèle GPT cible configuré et accessible.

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
## Module M�t�o Routi�re (En cours de d�veloppement par la collaboration)
Ce module surveillera les alertes verglas et temp�te sur les axes autoroutiers majeurs.

## Modification exp�rimentale : D�sactivation temporaire des logs d'audit
Cette modification d�sactive les traces de supervision pour acc�l�rer les tests.
