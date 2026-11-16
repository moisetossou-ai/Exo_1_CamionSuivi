# 🚀 Guide de Déploiement Infrastructure-as-Code & Zero-Trust (`deploy/`)

> **Conçu, architecturé et développé par Moïse Tossou**  
> *Senior IT Project Director & AI Solutions Architect | Enterprise Cloud, Microsoft Fabric & Multi-Agent Orchestration*

Ce répertoire regroupe les artefacts d'automatisation, les modèles **Bicep / ARM** et le portail interactif permettant de provisionner l'intégralité du socle Azure et de connecter les flux **Microsoft Fabric**, **Azure Maps** et **Microsoft Foundry**.

---

## 📂 Contenu du Dossier `deploy/`

| Fichier | Rôle technique |
| :--- | :--- |
| **`setup_cicd.ps1`** | Script d'onboarding initial : crée l'identité fédérée **OIDC** (sans secret expirant) entre GitHub Actions et Microsoft Entra ID, attribue les rôles RBAC Azure/Foundry et configure les variables du dépôt GitHub. |
| **`deploy_full_stack.ps1`** | Orchestrateur PowerShell de déploiement complet (création du Resource Group `rg-tourcontrole-prod`, compilation Bicep, build des images ACR, mise à jour des Container Apps et injection des secrets). |
| **`main.bicep` / `main.json`** | Template Infrastructure-as-Code déclarant l'ensemble des ressources Azure PaaS/Serverless de la solution. |
| **`portail_d_installation_automatis_e_camion_suivi.html`** | Assistant Web interactif d'installation (générateur de commandes dynamiques, vérifications pré-vol RBAC Foundry / Azure Maps et modèle de demande DSI). |

---

## 🏗️ Ressources Provisionnées (`main.bicep`)

Le socle déployé repose sur une architecture découplée et sans serveur fixe :

1. **Calcul & Microservices (`Azure Container Apps`) :**
   - **`app-tourcontrole` :** Serveur Web FastAPI & interface opérateur (exposition HTTPS sur le port `8000`).
   - **`worker-agent-ia` :** Consommateur d'arrière-plan (`fabric_agent_consumer.py`) exécutant le graphe multi-agents parallèle **LangGraph** (RSE KQL + Azure Maps GPS -> Superviseur) avec filtrage FinOps *0-Token*, cooldown 15 min et protection anti-écrasement HITL.
   - **`worker-simulateur` :** Générateur continu de télémétrie sur 30 camions (`fabric_realtime_simulator.py`, cadence 30 s, taux d'incidents calibré à 4 %).
2. **IA Générative & Passerelle Zero-Trust :**
   - **Microsoft Foundry (`AIServices` — API ARM GA `2025-06-01`) :** Activation du Data Plane (`*.services.ai.azure.com`), création du projet `proj-tourcontrole-prod`, déploiement du modèle (`gpt-5-mini` / `gpt-4.1-mini` / `gpt-4o-mini`) et attribution automatique du rôle `Azure AI User` (`53ca6127-db72-4b80-b1b0-d745d6d5456d`).
   - **Azure API Management (`APIM`) :** Passerelle de sécurité, contrôle de quotas FinOps et routage vers Foundry.
3. **Cartographie & Routage Poids Lourd Temps Réel :**
   - **Azure Maps (`Microsoft.Maps/accounts`) :** Fournit l'API **Route Directions** (`travelMode=truck`, `traffic=true`) pour calculer la distance réelle, le temps de trajet avec trafic live (`eta_breakdown`) et les polylignes GPS affichées sur Leaflet (avec repli géodésique Haversine automatique si la clé n'est pas configurée).
4. **Persistance & Streaming Temps Réel :**
   - **Azure Cosmos DB (Serverless NoSQL) :** Base `TourDeControleDB`, conteneur `production_state` (clé de partition `/id`, TTL 90 jours pour l'archivage d'audit `HISTORY_USAGE`).
   - **Azure Event Hubs & Eventhouse KQL :** Bus d'ingestion haute fréquence couplé à **Microsoft Fabric Eventstream** et base analytique KQL (`CheckDriverRSE` et journal d'audit immuable).
5. **Observabilité LLMOps :**
   - **Azure Application Insights & Log Analytics :** Collecte des traces OpenTelemetry par nœud LangGraph (`Node_1` à `Node_4`) avec remontée stricte des erreurs (`StatusCode.ERROR` et `0 token` en mode fallback).

---

## ⚡ Procédure de Déploiement

### Étape 1 : Initialisation OIDC & RBAC (Cloud Shell PowerShell)

Ouvrez [shell.azure.com](https://shell.azure.com) en mode **PowerShell**, clonez votre dépôt et exécutez `setup_cicd.ps1` :

```powershell
git clone https://github.com/<VOTRE_COMPTE>/<VOTRE_DEPOT>.git
cd <VOTRE_DEPOT>/deploy
pwsh ./setup_cicd.ps1 -Location "swedencentral"
```

Le script configure automatiquement dans **Settings > Secrets and variables > Actions > Variables** :
- `AZURE_CLIENT_ID` (identifiant de l'application Entra ID fédérée OIDC)
- `AZURE_TENANT_ID` (identifiant du locataire Entra ID)
- `AZURE_SUBSCRIPTION_ID` (identifiant de la souscription cible)
- `ADMIN_USER_OBJECT_ID` (votre Object ID Entra ID pour l'accès aux traces et outils Foundry)

### Étape 2 : Exécution du Pipeline CI/CD (`.github/workflows/deploy.yml`)

Déclenchez le workflow depuis GitHub (**Actions > Enterprise CI/CD & LLMOps Pipeline > Run workflow**) ou par un `git push` sur la branche `main`. Le pipeline exécute 4 étapes séquentielles :
1. **Qualité & Tests Unitaires :** Linter `ruff` et validation du moteur de pénalités SLA (`pytest`).
2. **Évaluations LLM :** Exécution de la suite `evals/run_evaluations.py`.
3. **Build & Push Conteneurs :** Construction de l'image Docker multi-services dans **Azure Container Registry (ACR)**.
4. **Déploiement Infrastructure & Workers :** Exécution Bicep et mise à jour des 3 services **Azure Container Apps**.

### Alternative : Déploiement Direct depuis un Poste Local

Si vous disposez d'Azure CLI (`az login`) et de PowerShell 7+ sur votre machine :

```powershell
cd deploy
pwsh ./deploy_full_stack.ps1 -ResourceGroupName "rg-tourcontrole-prod" -Location "swedencentral"
```

---

## 🔐 Vérifications Post-Déploiement

- **Authentification Entra ID :** Vérifiez dans le portail Azure (**Entra ID > App registrations**) que l'URL de redirection SPA `https://<votre-fqdn-container-app>/` et le scope `access_as_user` sont enregistrés.
- **Routage GPS Azure Maps :** Vérifiez que le fournisseur `Microsoft.Maps` est enregistré sur la souscription et que la variable d'environnement `AZURE_MAPS_SUBSCRIPTION_KEY` est renseignée sur `worker-agent-ia` et `app-tourcontrole`.
- **Premier Administrateur RBAC :** À la première connexion sur l'interface Web, le compte initial est automatiquement enregistré avec le privilège `Admin.All` dans Cosmos DB, débloquant l'onglet **Droits & Administration**, **Règles & Paramètres** (incluant la documentation du simulateur 30 camions et les vues **Architecture & Flux Live** / **Topologie Multi-Agents**) et le simulateur certifié.

---

© 2026 **Moïse Tossou** — *Senior IT Project Director & AI Solutions Architect*.