# 🚛 Camion Suivi — Tour de Contrôle Logistique Temps Réel & Orchestration Multi-Agents

[![Enterprise CI/CD & LLMOps Pipeline](https://github.com/moisetossou-beep/Exo_1_CamionSuivi/actions/workflows/deploy.yml/badge.svg)](https://github.com/moisetossou-beep/Exo_1_CamionSuivi/actions/workflows/deploy.yml)
[![Portail d'Installation Web](https://img.shields.io/badge/Portail_Web-Installation_1--Clic-2563eb?style=flat&logo=microsoftazure)](https://moisetossou-beep.github.io/Exo_1_CamionSuivi/deploy/portail_d_installation_automatis_e_camion_suivi.html)

> **Conçu, architecturé et développé par Moïse Tossou**  
> *Senior IT Project Director & AI Solutions Architect | Enterprise Cloud, Microsoft Fabric & Multi-Agent Orchestration*

---

## 👨‍💻 À propos de l'auteur

**Moïse Tossou**  
*Senior IT Project Director & AI Solutions Architect | Enterprise Cloud, Microsoft Fabric & Multi-Agent Orchestration*

- **Architecture Cloud & IA d'Entreprise :** Directeur de projets IT Senior et Architecte de solutions IA spécialisé dans les infrastructures Microsoft critiques, **Microsoft Foundry (Azure AI Foundry)**, **Microsoft Fabric**, les déploiements IA hybrides/on-premise sous gouvernance **Zero-Trust** et l'orchestration de systèmes multi-agents en production.
- **Entrepreneuriat & Édition Logicielle :** Fondateur d'**Easy Center Corp** et créateur de la suite logicielle **Global Universe IA (GUIA)** (plateforme desktop Windows C#/WPF et SaaS d'orchestration IA multi-modèles, RAG et traitement documentaire automatisé).
- **Publication Technique :** Auteur de l'ouvrage de référence ***SCCM 2007*** publié aux **Éditions ENI**.
- **Parcours & Leadership :** Plus de 20 ans d'expérience dans la direction de grands projets de transformation d'infrastructure (Microsoft System Center SCCM/MECM, Cloud Azure, Data & IA) auprès de grands comptes européens et d'acteurs majeurs du secteur du luxe, ainsi que fondateur et porte-parole de **Rucking Urban France / Rucking Urban Elite**.

---

## 🎯 Vision & Architecture de la Solution

**Camion Suivi — Tour de Contrôle** est une plateforme industrielle de supervision logistique temps réel, d'analyse prédictive des pénalités SLA et d'arbitrage **Human-in-the-Loop (HITL)** propulsée par un graphe multi-agents parallèle **LangGraph** et intégrée à **Microsoft Fabric** et **Microsoft Foundry**.

### 1. Graphe Multi-Agents Parallèle (`agent_graph.py` — LangGraph Fan-Out / Fan-In)
- **Nœud 1 — Vigie FinOps (`Node_1_Monitor_FinOps`) :** Filtrage déterministe local à 0 token des retards mineurs sans alerte vocale ni incident critique afin d'optimiser la consommation LLM.
- **Nœud 2 — Dispatcher RSE (`Node_2_Dispatcher_RSE`) :** Vérification asynchrone en parallèle de la conformité réglementaire des temps de conduite et de repos (tachygraphe) via **Microsoft Fabric Eventhouse (KQL)**.
- **Nœud 3 — Router Quais WMS (`Node_3_Router_Dock_WMS`) :** Interrogation simultanée en parallèle de la disponibilité des créneaux de déchargement en entrepôt via **Fabric KQL**.
- **Nœud 4 — Superviseur Cognitif (`Node_4_Supervisor_Arbitrage`) :** Convergence (Fan-In), calcul déterministe des pénalités SLA et des frais de découché, synthèse contextuelle via **Microsoft Foundry** (`gpt-5.4-mini` / `gpt-4o-mini`) protégée par **Azure API Management (APIM)**, et escalade automatique vers un opérateur humain (**HITL**) pour les dossiers critiques.

### 2. Observabilité Stricte OpenTelemetry & Intégrité FinOps
- **Instrumentation par nœud :** Chaque étape du graphe génère un sous-span OpenTelemetry dédié (`Node_1` à `Node_4`) exporté en temps réel vers **Azure Application Insights** et visualisable dans l'onglet **Traces** de **Microsoft Foundry**.
- **Qualité et honnêteté des traces :** En cas d'indisponibilité LLM et de bascule sur le moteur déterministe de secours, le span est marqué explicitement en erreur (`StatusCode.ERROR`) avec l'exception exacte et un compteur strict de **`0 token`** (aucune simulation artificielle de tokens ni faux statut `OK`).

### 3. Infrastructure Cloud Serverless & Zero-Trust (Azure)
- **Azure Container Apps (`rg-tourcontrole-prod`) :** Hébergement continu 24h/24 de l'application web FastAPI (`app-tourcontrole`), du simulateur télémétrique temps réel (`worker-simulateur`) et du consommateur d'événements multi-agents (`worker-agent-ia`).
- **Azure Cosmos DB (Serverless) :** Stockage d'état temps réel sur la clé de partition `/id` sans verrou de fichier SQLite/SMB, synchronisation WebSocket multi-utilisateurs et gestion dynamique des rôles RBAC (`Admin.All`).
- **Microsoft Foundry Natif (API ARM GA `2025-06-01`) :** Provisionnement atomique du compte `AIServices`, activation native du sous-domaine Data Plane (`*.services.ai.azure.com`), création du sous-projet `proj-tourcontrole-prod` et attribution automatique des rôles RBAC par GUIDs immuables (`Utilisateur Foundry` / `Azure AI User` : `53ca6127-db72-4b80-b1b0-d745d6d5456d`).
- **Streaming Temps Réel :** Ingestion haute fréquence via **Azure Event Hubs** et **Azure Data Explorer (Kusto / KQL)** couplés à **Microsoft Fabric Eventstream**.

---

## 🚀 Déploiement Automatisé Zero-Touch (3 Méthodes)

**👉 [Ouvrir le Portail d'Installation Web Interactif](https://moisetossou-beep.github.io/Exo_1_CamionSuivi/deploy/portail_d_installation_automatis_e_camion_suivi.html)** *(Configurateur de commandes dynamiques, pré-vol RBAC Foundry et modèle de demande DSI)*

### Méthode 1 : Onboarding Complet en 1 Commande via Azure Cloud Shell (Recommandé)
Ouvrez [shell.azure.com](https://shell.azure.com) en mode **PowerShell** et exécutez la commande suivante pour configurer la fédération OIDC (sans secret expirant), attribuer les droits RBAC Foundry (`User Access Administrator` + `Utilisateur Foundry`), renseigner vos variables GitHub et lancer le pipeline :

    git clone https://github.com/moisetossou-beep/Exo_1_CamionSuivi.git; cd Exo_1_CamionSuivi/deploy; pwsh ./setup_cicd.ps1 -Location "swedencentral"

### Méthode 2 : Pipeline CI/CD GitOps via GitHub Actions
1. Effectuez un **Fork** du dépôt sur votre compte GitHub.
2. Dans **Settings > Secrets and variables > Actions > Variables**, définissez uniquement les variables d'identité OIDC (automatiquement créées si vous utilisez `./setup_cicd.ps1`) :
   - `AZURE_CLIENT_ID` *(Service Principal disposant des rôles `Contributor` et `User Access Administrator`)*
   - `AZURE_TENANT_ID` *(ID du Tenant Microsoft Entra ID)*
   - `AZURE_SUBSCRIPTION_ID` *(ID de la souscription Azure cible)*
   - `ADMIN_USER_OBJECT_ID` *(Optionnel : votre Object ID Entra ID pour déverrouiller automatiquement **Mémoire**, **Outils** et **Traces** dans Microsoft Foundry)*
3. Lancez le workflow depuis l'onglet **Actions > Enterprise CI/CD & LLMOps Pipeline > Run workflow**. À la fin des 4 phases, consultez le **Summary** interactif du job pour accéder directement à l'application et au portail Foundry.

### Méthode 3 : Déploiement 1-Clic du Socle Bicep (Managers & DSI)
[![Deploy to Azure](https://aka.ms/deploytoazurebutton)](https://portal.azure.com/#create/Microsoft.Template/uri/https%3A%2F%2Fraw.githubusercontent.com%2Fmoisetossou-beep%2FExo_1_CamionSuivi%2Fmain%2Fdeploy%2Fmain.json)

---

## 📂 Structure Principale du Projet

- `agent_graph.py` : Graphe multi-agents LangGraph parallèle (*Fan-Out / Fan-In*), règles financières SLA et instrumentation OpenTelemetry stricte (`StatusCode.ERROR` / `0 token` en fallback).
- `fabric_agent_consumer.py` & `fabric_realtime_simulator.py` : Workers autonomes de génération et de consommation télémétrique temps réel sur Event Hubs / Fabric Eventstream.
- `fabric_kql_service.py` : Connecteur analytique KQL (conformité RSE chauffeurs, disponibilité des quais WMS et audit des décisions IA).
- `api/` & `core/` : Backend FastAPI, authentification Zero-Trust Microsoft Entra ID (MSAL) et synchronisation temps réel Cosmos DB / WebSocket.
- `deploy/` : Portail HTML interactif d'installation, script d'onboarding OIDC (`setup_cicd.ps1`), orchestrateur PowerShell (`deploy_full_stack.ps1`) et templates Infrastructure-as-Code (`main.bicep` / `main.json`).
- `.github/workflows/deploy.yml` : Pipeline CI/CD & LLMOps en 4 phases (1. Qualité Ruff & Tests, 2. Évaluations LLM, 3. Build ACR & Container Apps, 4. Provisionnement Foundry GA `2025-06-01`, APIM, Event Hubs, KQL & Workers).

---

© 2026 **Moïse Tossou** — *Senior IT Project Director & AI Solutions Architect*.