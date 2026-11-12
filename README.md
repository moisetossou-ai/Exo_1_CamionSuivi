# Tour de Contrôle Logistique & Arbitrage Agentique (Microsoft Foundry + Fabric + LangGraph)

Système d'arbitrage autonome et temps réel de flotte de transport connecté à **Azure Event Hubs / Microsoft Fabric Eventstream**, orchestré par **LangGraph** avec supervision **HITL (*Human-in-the-Loop*)**, persistance **Azure Cosmos DB Serverless** (ou repli local SQLite), sécurité **Zero-Trust (Entra ID + APIM)** et observabilité complète **OpenTelemetry** dans **Microsoft Foundry Natif (`AIServices`)**.

---

## 1. Architecture Globale CI/CD & Runtime Zero-Trust

Le déploiement en production est automatisé via GitHub Actions (`.github/workflows/deploy.yml`) sur la région `swedencentral` (`rg-tourcontrole-prod`), sans dépendance aux anciennes briques Legacy Machine Learning (Hub ML / Key Vault).

<details open>
<summary><b>📊 Afficher / Masquer le diagramme d'architecture interactif (Mermaid.js)</b></summary>

```mermaid
flowchart TB
    %% =====================================================================
    %% STYLES & THÈME (Compatible rendu natif GitHub Markdown)
    %% =====================================================================
    classDef cicd fill:#1e1b4b,stroke:#818cf8,stroke-width:2px,color:#ffffff
    classDef infra fill:#0f172a,stroke:#38bdf8,stroke-width:2px,color:#ffffff
    classDef security fill:#271a0c,stroke:#f59e0b,stroke-width:2px,color:#ffffff
    classDef foundry fill:#042f2e,stroke:#2dd4bf,stroke-width:2px,color:#ffffff
    classDef workers fill:#052e16,stroke:#4ade80,stroke-width:2px,color:#ffffff
    classDef gate fill:#3b0764,stroke:#c084fc,stroke-width:2px,color:#ffffff
    classDef runtime fill:#2a0a18,stroke:#f43f5e,stroke-width:2px,color:#ffffff
    classDef agent fill:#9a3412,stroke:#fb923c,stroke-width:2px,color:#ffffff
    classDef storage fill:#0369a1,stroke:#7dd3fc,stroke-width:2px,color:#ffffff

    %% 1. PIPELINE CI/CD & REGISTRE DOCKER
    subgraph P1["1. Pipeline CI/CD & Registre Docker"]
        direction TB
        C1["Push Code Source (main)"]:::cicd --> C2["Ruff Linter & PyTest (Zero-Defect)"]:::cicd
        C2 --> C3["Évaluations IA LLM (DeepEval / Azure AI Eval)"]:::cicd
        C3 --> C4["Docker Build (Tag GITHUB_SHA & latest)"]:::cicd
        C4 --> C5[("Azure Container Registry (ACR)")]:::cicd
    end

    %% 2. INFRASTRUCTURE AZURE SERVERLESS IDEMPOTENTE
    subgraph P2["2. Infrastructure Azure Serverless Idempotente"]
        direction TB
        I1["Resource Group : rg-tourcontrole-prod (swedencentral)"]:::infra
        I2[("Cosmos DB Serverless : cosmos-tourcontrole-HASH")]:::storage
        I3["Log Analytics : workspace-tourcontrole-shared-prod"]:::infra
        I4["Container Apps Environment : cae-tourcontrole"]:::infra
        I1 --> I2 --> I3 --> I4
    end

    %% 3. SÉCURITÉ ENTRA ID & POLLING
    subgraph P3["3. Sécurité Entra ID Zero-Trust & Polling"]
        direction TB
        S1["App Registration : TourDeControle-Web-Prod"]:::security
        S2["Instanciation & Polling Service Principal"]:::security
        S3["Graph API PATCH : identifierUris & Scope access_as_user"]:::security
        S1 --> S2 --> S3
    end

    %% 4. PROVISIONNEMENT NOUVEAU FOUNDRY NATIF, APIM & DATA STREAMING
    subgraph P4["4. Microsoft Foundry Natif (AIServices), APIM & Data"]
        direction TB
        F1["Application Insights : appi-tourcontrole-HASH"]:::foundry
        F2["Nouveau Foundry Natif (AIServices) : foundry-tourcontrole-HASH"]:::foundry
        F3["Projet Natif : proj-tourcontrole-prod (allowProjectManagement)"]:::foundry
        F4["Auto-RBAC : Azure AI User & AI Project Manager"]:::foundry
        F5["Passerelle APIM Zero-Trust : apim-tourcontrole-HASH"]:::foundry
        F6["Politique XML APIM : Injection clé API Backend"]:::foundry
        F7["Azure Event Hubs : eh-ns-tourcontrole-HASH"]:::foundry
        F8[("Azure Data Explorer (KQL) : kqltourctrlHASH")]:::foundry

        F1 --> F2 --> F3 --> F4
        F5 --> F6 --> F2
        F7 -->|"AutoIngest-EH-to-KQL"| F8
    end

    %% 5a. OBSERVABILITÉ & WORKERS AUTONOMES 24/7
    subgraph P5A["5a. Observabilité & Workers 24/7 (min-replicas: 1)"]
        direction TB
        W1["Liaison Tracing : conn-appi-tourcontrole"]:::workers
        W2["Worker Simulateur 30 Camions : worker-simulateur (min-replicas: 1)"]:::workers
        W3["Worker Agent IA LangGraph : worker-agent-ia (min-replicas: 1)"]:::workers
        W1 --> W2 --> W3
    end

    %% 5b. DÉPLOIEMENT CONTAINER APP WEB
    subgraph P5B["5b. Déploiement Interface Web FastAPI"]
        direction TB
        A1["Container App : app-tourcontrole (Port 8000)"]:::workers
        A2["Injection Secrets : apim-key, cosmos-key, eh-conn, appi-conn"]:::workers
        A3["Injection EnvVars : OTEL_SERVICE_NAME, ENTRA_CLIENT_ID..."]:::workers
        A4["Graph API PATCH : spa.redirectUris = APP_URL"]:::workers
        A1 --> A2 --> A3 --> A4
    end

    %% 6. VALIDATION E2E - LE FIL D'ARIANE
    subgraph P6["6. Validation E2E - Le Fil d'Ariane"]
        direction LR
        V1{"curl /docs == HTTP 200 ?"}:::gate
        V2{"curl /api/auth-config (CLIENT_ID & TENANT_ID) ?"}:::gate
        V_OK(["✅ DÉPLOIEMENT VALIDÉ & VERT"]):::workers
        V_KO(["❌ ÉCHEC CRITIQUE & LOGS"]):::runtime

        V1 -->|"Oui"| V2
        V1 -->|"Non"| V_KO
        V2 -->|"Oui"| V_OK
        V2 -->|"Non"| V_KO
    end

    %% 7. RUNTIME & FLUX ZERO-TRUST EN PRODUCTION
    subgraph P7["7. Runtime, Arbitrage Multi-Agents LangGraph & Tracing OpenTelemetry"]
        direction TB
        USER(("Opérateur Tour de Contrôle")):::security
        TRUCKS(("Flotte Camions GPS (30 véhicules)")):::infra
        UI["Interface Web JS (MSAL OIDC / PKCE)"]:::runtime
        API["Backend FastAPI (app-tourcontrole)"]:::runtime
        EH_RT["Azure Event Hubs / Fabric Eventstream"]:::foundry
        COSMOS_RT[("Cosmos DB : État Flotte, Heartbeat FinOps & Audit TTL 90j")]:::storage

        subgraph LG["Orchestrateur LangGraph (worker-agent-ia & FastAPI)"]
            direction LR
            N1["1. Monitor (Filtre FinOps 0-token)"]:::agent
            N2["2. Dispatcher (Conformité RSE KQL)"]:::agent
            N3["3. Router (Disponibilité Quais WMS)"]:::agent
            N4["4. Supervisor (Calcul SLA + Synthèse LLM)"]:::agent
            N1 -->|"Anomalie P1-P3"| N2 --> N3 --> N4
        end

        APIM_RT["Proxy APIM Zero-Trust (/finops-auditor)"]:::runtime
        LLM_RT["Modèle OpenAI (gpt-4.1-mini / gpt-5-mini) sur Foundry AIServices"]:::gate
        OTEL_RT["Tracing OpenTelemetry (Spans des 4 Nœuds & Tokens)"]:::foundry
        FOUNDRY_UI["Application Insights & Portail Nouveau Foundry (Onglet Traces)"]:::foundry

        USER -->|"1. Authentification MSAL & Heartbeat UI"| UI
        UI -->|"2. Jeton Bearer RS256 + Simulation Camion"| API
        API <-->|"Lecture / Sauvegarde Règles & Historique"| COSMOS_RT
        API -->|"Injection Manuelle"| EH_RT
        TRUCKS -->|"Flux Télémétrique Continu"| EH_RT
        EH_RT -->|"Consommation AMQP Temps Réel"| LG
        LG <-->|"Vérification Veille FinOps & Archivage HITL"| COSMOS_RT
        N4 -->|"Appel Inférence Sécurisé"| APIM_RT
        APIM_RT -->|"Injection Clé API"| LLM_RT
        LG -.->|"Export OTLP Automatique"| OTEL_RT
        API -.->|"Export OTLP Simulations"| OTEL_RT
        OTEL_RT --> FOUNDRY_UI
    end

    C5 --> P2 --> P3 --> P4
    P4 --> P5A & P5B
    P5A & P5B --> P6
    V_OK ==>|"Mise en service"| P7
```

</details>

---

## 2. Points Clés de l'Architecture

* **Microsoft Foundry Natif (`AIServices`) :** Provisionnement sur `Microsoft.CognitiveServices/accounts` (`kind: AIServices`, `allowProjectManagement: true`) avec sous-projet dédié `proj-tourcontrole-prod` et attribution RBAC automatisée (`Azure AI User`, `Azure AI Project Manager`).
* **Graphe d'Arbitrage Multi-Agents (`agent_graph.py`) :**
  1. **`Node_1_Monitor_FinOps` :** Court-circuite localement les retards mineurs (`< 15 min`, hors P3, sans alerte vocale) avec **0 token** consommé, et met le graphe en veille si aucun opérateur n'est actif sur l'IHM (*Heartbeat FinOps*).
  2. **`Node_2_Dispatcher_RSE` :** Vérifie les temps de conduite et le respect réglementaire RSE du chauffeur via KQL.
  3. **`Node_3_Router_Dock_WMS` :** Interroge la disponibilité des quais d'entrepôt sur l'ETA projetée.
  4. **`Node_4_Supervisor_Arbitrage` :** Calcule de façon déterministe les pénalités financières SLA (hors LLM pour éviter toute hallucination chiffrée), génère la synthèse d'arbitrage via Azure OpenAI derrière la passerelle **APIM Zero-Trust**, et déclenche une escalade **HITL** si les seuils critiques sont franchis.
* **Observabilité OpenTelemetry de bout en bout :** Traçage distribué automatique des 4 nœuds LangGraph, des attributs métiers (`logistics.*`, `finops.*`, `gen_ai.*`) et des appels LLM aussi bien depuis le worker asynchrone (`worker-agent-ia`) que depuis les simulations web FastAPI (`app-tourcontrole`), consultable dans **Application Insights** et l'onglet **Traces** de **Microsoft Foundry**.
* **Haute Disponibilité 24/7 :** Déploiement en microservices sur **Azure Container Apps** avec maintien actif (`min-replicas: 1`) du simulateur de flotte (30 camions) et du consommateur IA AMQP.

---

## 3. Prérequis

### Environnement local (Développement & Mode Hybride)
* **Python 3.11** requis (support natif de `datetime.UTC`, typage moderne et compatibilité des binaires C).
* **Azure CLI** (`az`) installé sur le poste pour l'authentification Entra ID silencieuse via `DefaultAzureCredential`.

### Infrastructure Cloud (Déploiement Automatisé CI/CD ou Manuel)
* **Souscription Azure** avec un Service Principal configuré dans les variables/secrets GitHub Actions (`AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`, `REGISTRY_LOGIN_SERVER`, `REGISTRY_USERNAME`, `REGISTRY_PASSWORD`).
* **Flux AMQP** : Azure Event Hubs (provisionné automatiquement par le pipeline) ou **Microsoft Fabric Eventstream** actif.
* **Analytique Temps Réel** : **Azure Data Explorer (Kusto)** ou **Microsoft Fabric KQL Database (Eventhouse)** (`CamionSuivi_Eventhouse`).
* **Inférence & Gouvernance IA** : **Microsoft Foundry (`AIServices`)** derrière **Azure API Management (APIM)**.

---

## 4. Installation Rapide (Exécution Locale)

Clonez le dépôt, initialisez l'environnement virtuel Python 3.11 et installez les dépendances :

```bash
# 1. Cloner le dépôt
git clone [https://github.com/moisetossou-beep/Exo_1_CamionSuivi.git](https://github.com/moisetossou-beep/Exo_1_CamionSuivi.git)
cd Exo_1_CamionSuivi

# 2. Initialiser l'environnement virtuel sous Python 3.11
# Sur Windows (PowerShell) :
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1

# Sur Linux / macOS :
python3.11 -m venv .venv
source .venv/bin/activate

# 3. Installer les dépendances
python -m pip install --upgrade pip
pip install -r requirements.txt

# 4. Configurer les variables d'environnement
cp .env.example .env
```

### Lancement des services en local

```bash
# Terminal 1 : Démarrer l'interface Web & API FastAPI (http://localhost:8000)
uvicorn main:app --reload --port 8000

# Terminal 2 : Démarrer le worker consommateur LangGraph (Eventstream / Event Hubs)
python fabric_agent_consumer.py

# Terminal 3 (Optionnel) : Démarrer le simulateur temps réel de 30 camions
python fabric_realtime_simulator.py
```

---

## 5. Déploiement Cloud Zero-Touch (GitHub Actions)

Chaque `git push` sur la branche `main` (ou déclenchement manuel `workflow_dispatch`) exécute séquentiellement :
1. **Phase 1 — Qualité & Sécurité Statique :** Audit strict `ruff check` et tests unitaires `pytest`.
2. **Phase 2 — Quality Gate IA :** Évaluation automatisée des réponses de l'agent (`evals/run_evaluations.py`, seuil `0.85`).
3. **Phase 3 — Infrastructure & App Web :** Provisionnement idempotent de Cosmos DB Serverless, Log Analytics, Container Apps Environment, App Registration Entra ID (OIDC/PKCE + Scope `access_as_user`), déploiement de `app-tourcontrole` et validation E2E (*Fil d'Ariane*).
4. **Phase 4 — Microsoft Foundry Natif, APIM, Data & Workers 24/7 :** Provisionnement d'Application Insights, de la ressource `AIServices` et du projet `proj-tourcontrole-prod`, déploiement dynamique du modèle GPT mini, configuration de la politique XML APIM, création d'Event Hubs + KQL Database, et mise à jour des workers `worker-simulateur` et `worker-agent-ia` (`min-replicas: 1`).

---

## 6. Modules Métiers Complémentaires & Support

### Module Météo Routière (En cours de développement par la collaboration)
Ce module surveillera les alertes verglas et tempête sur les axes autoroutiers majeurs afin d'anticiper dynamiquement les dérives d'ETA avant franchissement des seuils SLA.

### Hotline Astreinte Frigo 24/7
En cas d'incident **P3 Sensible** non résolu ou de rupture critique de chaîne du froid : **+33 1 80 00 00 00** (Support Technique Logistique).