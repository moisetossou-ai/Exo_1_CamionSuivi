# 🚛 Camion Suivi — Tour de Contrôle Logistique Temps Réel & Orchestration Multi-Agents

> **Conçu, architecturé et développé par Moïse Tossou**  
> *Senior IT Project Director & AI Solutions Architect | Enterprise Cloud, Microsoft Fabric & Multi-Agent Orchestration*

---

## 👨‍💻 À propos de l'auteur

**Moïse Tossou**  
*Senior IT Project Director & AI Solutions Architect | Enterprise Cloud, Microsoft Fabric & Multi-Agent Orchestration*

- **Architecture Cloud & IA d'Entreprise :** Directeur de projets IT Senior et Architecte de solutions IA spécialisé dans les infrastructures Microsoft critiques, **Microsoft Foundry (Azure AI Foundry)**, **Microsoft Fabric**, les déploiements IA hybrides/on-premise sous gouvernance **Zero-Trust** et l'orchestration de systèmes multi-agents en production.
- **Entrepreneuriat & Édition Logicielle :** Fondateur d'**Easy Center Corp** et créateur de la suite logicielle **Global Universe IA (GUIA)** (plateforme desktop Windows C#/WPF et SaaS d'orchestration IA multi-modèles, RAG et traitement documentaire automatisé).
- **Publication Technique :** Auteur de l'ouvrage de référence ***SCCM 2007*** publié aux **Éditions ENI**.
- **Parcours & Leadership :** Plus de 20 ans d'expérience dans la direction de grands projets de transformation d'infrastructure (Microsoft System Center SCCM/MECM, Cloud Azure, Data & IA) auprès de grands comptes européens.

---

## 🎯 Vision & Architecture de la Solution

**Camion Suivi — Tour de Contrôle** est une plateforme industrielle de supervision logistique temps réel, d'analyse prédictive des pénalités SLA et d'arbitrage **Human-in-the-Loop (HITL)** propulsée par un graphe multi-agents parallèle **LangGraph** et intégrée à **Microsoft Fabric**, **Azure Maps** et **Microsoft Foundry**.

```text
[Capteurs IoT Flotte / Simulateur TMS]
               │
               ▼  (AMQP Event Hubs / REST Signé Entra ID)
   [Microsoft Fabric Eventstream]
               │
               ▼
   [Edge Gating FinOps (0-Token)] ──── (Trames nominales) ────────► [Cosmos DB : NOMINAL]
               │
      (Anomalie P2/P3 ou retard)
               ▼
   [Orchestrateur LangGraph (Fan-Out / Fan-In)]
     ├── Node 1 : Vigie FinOps & Pseudonymisation RGPD (DriverToken)
     ├── Node 2 : Dispatcher RSE via KQL (CheckDriverRSE +45m)
     ├── Node 3 : Router GPS Azure Maps (Poids Lourd Live) & Quais WMS KQL
     └── Node 4 : Superviseur Cognitif Foundry (via APIM Zero-Trust)
               │
               ├──────────────────────────────────────────────────► [Fabric Eventhouse KQL (Audit)]
               ├──────────────────────────────────────────────────► [Foundry / App Insights (OTel)]
               ▼
   [Azure Cosmos DB (production_state)]
               │
               ▼
   [Interface Tour de Contrôle, File HITL, Polylignes Leaflet & Architecture Live]
```

### 1. Graphe Multi-Agents Parallèle (`agent_graph.py` — LangGraph Fan-Out / Fan-In)
- **Nœud 1 — Vigie FinOps (`Node_1_Monitor_FinOps`) :** Filtrage déterministe local à **0 token** des retards mineurs sans alerte vocale ni incident critique afin d'optimiser la consommation LLM (~90 à 95 % des trames nominales).
- **Nœud 2 — Dispatcher RSE (`Node_2_Dispatcher_RSE`) :** Vérification asynchrone en parallèle de la conformité réglementaire des temps de conduite et de repos (tachygraphe) via **Microsoft Fabric Eventhouse (KQL)**, avec ajout automatique d'une coupure légale de **+45 min** si le plafond de 4h30 est atteint.
- **Nœud 3 — Router GPS Azure Maps & Quais WMS (`Node_3_Router_Dock_WMS`) :** Interrogation en temps réel de l'API **Azure Maps Route Directions** (`travelMode=truck`, `traffic=true`, avec repli géodésique Haversine) pour calculer la distance exacte, le temps de trajet avec trafic live et la polyligne GPS (`route_points`), couplée à la vérification des quais WMS via **Fabric KQL** (`eta_breakdown`).
- **Nœud 4 — Superviseur Cognitif (`Node_4_Supervisor_Arbitrage`) :** Convergence (Fan-In), fusion des durées GPS/RSE, calcul déterministe des pénalités SLA et des frais de découché, synthèse contextuelle via **Microsoft Foundry** (`gpt-5-mini` / `gpt-4.1-mini` / `gpt-4o-mini`) protégée par **Azure API Management (APIM)**, et escalade ciblée vers un opérateur humain (**HITL**) uniquement lorsque les seuils critiques sont franchis.

### 2. Interface Tour de Contrôle, Supervision HITL & Architecture Live
- **Supervision Cartographique Multi-Vues :** Carte temps réel Leaflet (Dashboard, Plein écran, Carte dédiée HITL) avec tracé des itinéraires GPS Azure Maps, affichage de la décomposition d'ETA (`eta_breakdown`), filtrage par fret/priorité et vumètre de débit glissant (`tr/min`).
- **Arbitrage Human-in-the-Loop (HITL) :** File d'attente enrichie (axe, cargaison, motif, itinéraire GPS & justification ETA, transcription radio, note entrepôt), validation/report unitaire ou groupé avec barre de progression, et export de rapport d'audit PDF.
- **Pagination & Sélection Dynamique :** Navigation paginée (`50`, `100`, `250 par page` ou `Tout afficher`) sur **Historique & Coûts** et **Usage IA & Tokens**, avec sélection unitaire ou par page (`Tout sél. (page)`) recalculant instantanément les compteurs de tokens consommés.
- **Sous-onglets « Architecture & Flux Live » et « Topologie Multi-Agents » :** Cinématiques interactives intégrées dans **Règles & Paramètres** permettant d'inspecter les paramètres, seuils et *System Prompts* de chaque agent et de simuler pas à pas les flux.

### 3. Observabilité Stricte OpenTelemetry & Intégrité FinOps
- **Instrumentation par nœud :** Chaque étape du graphe génère un sous-span OpenTelemetry dédié (`Node_1` à `Node_4`) exporté en temps réel vers **Azure Application Insights** et visualisable dans l'onglet **Traces** de **Microsoft Foundry**.
- **Intégrité des métriques :** En cas d'indisponibilité LLM et de bascule sur le moteur déterministe de secours, le span est marqué explicitement en erreur (`StatusCode.ERROR`) avec un compteur strict de **`0 token`**.

### 4. Infrastructure Cloud Serverless & Zero-Trust (Azure)
- **Azure Container Apps (`rg-tourcontrole-prod`) :** Hébergement continu 24h/24 de l'application web FastAPI (`app-tourcontrole`), du simulateur télémétrique temps réel (`worker-simulateur`) et du consommateur d'événements multi-agents (`worker-agent-ia`).
- **Azure Cosmos DB (Serverless) :** Stockage d'état temps réel sur la clé de partition `/id` (avec bascule automatique sur SQLite en développement local), synchronisation multi-utilisateurs et gestion dynamique des rôles RBAC (`Admin.All`, `Operations.Manager`, `Dispatcher.Approver`, `FinOps.Auditor`).
- **Microsoft Foundry Natif (API ARM GA `2025-06-01`) :** Provisionnement atomique du compte `AIServices`, activation native du sous-domaine Data Plane (`*.services.ai.azure.com`), création du sous-projet `proj-tourcontrole-prod` et attribution automatique des rôles RBAC par GUIDs immuables (`Azure AI User` : `53ca6127-db72-4b80-b1b0-d745d6d5456d`).

---

## ⚙️ Fonctionnement du Simulateur & Calibrage FinOps / HITL (Flotte de 30 Camions)

Afin d'offrir une expérience fidèle à l'exploitation réelle d'une flotte de **30 véhicules** (sans saturer l'exploitant d'alertes factices ni gaspiller de tokens LLM), le simulateur (`fabric_realtime_simulator.py`) et le consommateur agentique (`fabric_agent_consumer.py`) appliquent les règles suivantes :

### 1. Génération Télémétrique Réaliste (`fabric_realtime_simulator.py`)
- **Taux d'incidents réaliste (`INCIDENT_RATE = 0.04`, soit 4 % par défaut) :** À raison d'une trame toutes les 30 secondes (`SIMULATOR_INTERVAL_SECONDS = 30`, soit 120 trames/heure), le simulateur génère environ **4 à 5 anomalies par heure** sur l'ensemble des 30 camions. La majorité est absorbée ou résolue automatiquement par l'IA, ne laissant que **1 à 4 arbitrages humains (HITL) par jour** en régime nominal.
- **Pondération réaliste des aléas (`INCIDENT_WEIGHTS`) :**
  - **75 % d'aléas courants** (ralentissements météo, bouchons matériels modérés) résolus automatiquement par l'agent IA ou la marge tampon SLA.
  - **25 % d'avaries majeures** (~1 % du trafic total : panne moteur `+120 min`, alerte température chaîne du froid `P3`) susceptibles de nécessiter une validation humaine.
- **Suivi GPS continu des 30 camions à 0 token :** Les trames nominales font progresser en continu l'ensemble des 30 véhicules (`P1`, `P2` et `P3`) sur la carte sans déclencher d'appel LLM tant que le retard reste négligeable ($\le 10$ min).

### 2. Gouvernance FinOps & Escalade HITL (`fabric_agent_consumer.py`)
- **Élimination des faux positifs HITL à 0 € ou sous le seuil (300 €) :** Tout dossier `P1` ou `P2` dont le surcoût SLA est inférieur ou égal au seuil HITL configuré (lu dynamiquement depuis Cosmos DB, **300 €** par défaut) est clôturé en **`AUTO_RESOLVED`** par l'agent — y compris en cas de bascule sur le moteur déterministe de secours local.
- **Escalade humaine ciblée (1 à 4 fois/jour) :** L'intervention humaine (`PENDING_HITL`) est déclenchée uniquement si :
  1. L'enjeu financier dépasse le seuil HITL (**`> 300 €`**) ;
  2. Un fret **P3 Sensible** (vaccins, médical, chaîne du froid, aéronautique) subit un retard significatif ou une avarie critique ;
  3. Un opérateur déclenche volontairement un scénario critique depuis l'onglet **Simuler Mon Camion**.
- **Cooldown anti-rafale (`TRUCK_AI_COOLDOWN_SECONDS = 900`, soit 15 min par véhicule) :** Empêche qu'un même camion immobilisé dans un embouteillage ne génère une nouvelle invocation LLM ou une alerte HITL en boucle toutes les 30 secondes.
- **Edge Gating FinOps resserré :** Les mots-clés génériques comme `"quai"` ou `"bloqué"` ne déclenchent plus d'appel LLM sur du fret standard `P1`/`P2` tant que le retard reste sous les franchises SLA (`> 30 min` pour `P2`, `> 120 min` pour `P1`).

---

## 💻 Démarrage Rapide en Local

### 1. Prérequis
- **Python 3.11+**
- Une inscription d'application **Microsoft Entra ID** (SPA + scope `access_as_user`)
- Une ressource **Microsoft Foundry / Azure OpenAI** (ou passerelle **Azure APIM**)
- *(Optionnel en local)* **Azure Maps** (`AZURE_MAPS_SUBSCRIPTION_KEY` — bascule automatique sur calcul géodésique Haversine si absent), **Azure Cosmos DB** (bascule SQLite) et **Microsoft Fabric**.

### 2. Installation & Configuration

```bash
git clone https://github.com/<VOTRE_COMPTE>/<VOTRE_DEPOT>.git
cd <VOTRE_DEPOT>

python -m venv .venv
# Sous Windows PowerShell :
.venv\Scripts\Activate.ps1
# Sous Linux / macOS :
# source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env
# Renseignez vos identifiants Entra ID, Foundry/OpenAI, Azure Maps, Cosmos DB et Fabric dans .env
```

### 3. Lancement des Services

1. **Démarrer le serveur Web & API FastAPI :**
   ```bash
   uvicorn main:app --host 0.0.0.0 --port 8000 --reload
   ```
2. **Démarrer le consommateur d'événements multi-agents (dans un second terminal) :**
   ```bash
   python fabric_agent_consumer.py
   ```
3. Ouvrez **`http://localhost:8000`** dans votre navigateur.

---

## 🚀 Déploiement Automatisé Zero-Touch sur Azure (3 Méthodes)

### Méthode 1 : Onboarding Complet en 1 Commande via Azure Cloud Shell (Recommandé)
Ouvrez [shell.azure.com](https://shell.azure.com) en mode **PowerShell** et exécutez le script d'initialisation pour configurer la fédération OIDC (sans secret expirant), attribuer les droits RBAC Foundry (`User Access Administrator` + `Utilisateur Foundry`), renseigner vos variables GitHub et lancer le pipeline :

```powershell
git clone https://github.com/<VOTRE_COMPTE>/<VOTRE_DEPOT>.git
cd <VOTRE_DEPOT>/deploy
pwsh ./setup_cicd.ps1 -Location "swedencentral"
```

### Méthode 2 : Pipeline CI/CD GitOps via GitHub Actions
1. Dans **Settings > Secrets and variables > Actions > Variables**, définissez les variables d'identité OIDC (automatiquement créées si vous utilisez `./setup_cicd.ps1`) :
   - `AZURE_CLIENT_ID` *(Service Principal disposant des rôles `Contributor` et `User Access Administrator`)*
   - `AZURE_TENANT_ID` *(ID du Tenant Microsoft Entra ID)*
   - `AZURE_SUBSCRIPTION_ID` *(ID de la souscription Azure cible)*
   - `ADMIN_USER_OBJECT_ID` *(Optionnel : votre Object ID Entra ID pour déverrouiller automatiquement **Mémoire**, **Outils** et **Traces** dans Microsoft Foundry)*
2. Lancez le workflow depuis l'onglet **Actions > Enterprise CI/CD & LLMOps Pipeline > Run workflow**. À la fin des 4 phases, consultez le **Summary** interactif du job pour accéder directement à l'application et au portail Foundry.

### Méthode 3 : Déploiement Infrastructure-as-Code (Bicep)
Déployez directement le socle Azure depuis le dossier `deploy/` (`main.bicep` / `main.json` via `deploy_full_stack.ps1` ou le portail Azure Custom Deployment).

---

## 📂 Structure Principale du Projet

- `agent_graph.py` : Graphe multi-agents LangGraph parallèle (*Fan-Out / Fan-In*), connecteur **Azure Maps Route Directions** (`travelMode=truck`, trafic live, `eta_breakdown`, `route_points`), règles financières SLA et instrumentation OpenTelemetry stricte.
- `fabric_agent_consumer.py` & `fabric_realtime_simulator.py` : Workers autonomes de génération et de consommation télémétrique temps réel sur Event Hubs / Fabric Eventstream avec filtrage FinOps, cooldown 15 min et protection anti-écrasement HITL.
- `fabric_kql_service.py` : Connecteur analytique KQL (conformité RSE chauffeurs `CheckDriverRSE`, disponibilité des quais WMS et audit immuable des décisions IA).
- `api/` & `core/` : Backend FastAPI, validation cryptographique JWT Entra ID (`PyJWKClient`), TTS local (`Piper` / `Kokoro-82M`) et synchronisation temps réel Cosmos DB / WebSocket.
- `js/` & `index.html` : Interface opérateur responsive (Tailwind CSS, cartographie Leaflet avec polylignes GPS, pagination 100 par 100, sélection multi-lignes Usage IA, file HITL avec actions groupées et vues animées *Architecture & Flux Live* / *Topologie Multi-Agents*).
- `evals/` & `tests/` : Suite d'évaluations LLM automatisées et tests unitaires du moteur SLA.
- `deploy/` : Portail HTML interactif d'installation, script d'onboarding OIDC (`setup_cicd.ps1`), orchestrateur PowerShell (`deploy_full_stack.ps1`) et templates IaC (`main.bicep` / `main.json`).
- `.github/workflows/deploy.yml` : Pipeline CI/CD & LLMOps en 4 phases (1. Qualité Ruff & Tests, 2. Évaluations LLM, 3. Build ACR & Container Apps, 4. Provisionnement Foundry GA `2025-06-01`, APIM, Event Hubs, KQL & Workers).

---

© 2026 **Moïse Tossou** — *Senior IT Project Director & AI Solutions Architect*.