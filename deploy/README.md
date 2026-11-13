# 🚀 Camion Suivi — Déploiement Entreprise Zéro-Friction (Zero-Touch OIDC & Microsoft Foundry)

[![Enterprise CI/CD & LLMOps Pipeline](https://github.com/moisetossou-beep/Exo_1_CamionSuivi/actions/workflows/deploy.yml/badge.svg)](https://github.com/moisetossou-beep/Exo_1_CamionSuivi/actions/workflows/deploy.yml)

> **Conçu et architecturé par Moïse Tossou** — *Senior IT Project Director & AI Solutions Architect | Enterprise Cloud, Microsoft Fabric & Multi-Agent Orchestration*

Cette procédure installe la solution complète **"Camion Suivi — Tour de Contrôle Logistique"** sur l'infrastructure Microsoft Azure.  
L'architecture déployée en mode **Zero-Touch** comprend :
- **Azure Container Apps (`app-tourcontrole`, `worker-simulateur`, `worker-agent-ia`)** : Exécution continue (24h/24) du backend FastAPI, du frontend web, du simulateur télémétrique et du graphe multi-agents parallèle **LangGraph** (*Fan-Out / Fan-In*), sécurisée via HTTPS sans machine locale.
- **Azure Cosmos DB (Serverless)** : Base de données NoSQL configurée sur la clé de partition `/id` sans verrou SMB, offrant une scalabilité multi-utilisateur instantanée et la gestion du Bootstrap Zero-Trust (RBAC `Admin.All`).
- **Microsoft Foundry Natif (API ARM GA `2025-06-01`)** : Provisionnement atomique du compte `AIServices`, du sous-domaine Data Plane (`*.services.ai.azure.com`), du projet `proj-tourcontrole-prod`, déploiement dynamique du modèle d'arbitrage (`gpt-5.4-mini` / `gpt-4o-mini`) et attribution automatique des rôles RBAC par GUIDs (`Utilisateur Foundry` / `Azure AI User`).
- **Azure API Management (APIM) & OpenTelemetry** : Passerelle Zero-Trust FinOps et traçage distribué de chaque nœud LangGraph vers **Application Insights** (avec signalement strict `StatusCode.ERROR` et `0 token` en cas de fallback).
- **Azure Event Hubs, Data Explorer (KQL) & Log Analytics** : Ingestion streaming temps réel compatible **Microsoft Fabric Eventstream / Eventhouse** et centralisation des journaux d'audit.

---

## 👨‍💻 À propos de l'auteur

**Moïse Tossou**  
*Senior IT Project Director & AI Solutions Architect | Enterprise Cloud, Microsoft Fabric & Multi-Agent Orchestration*

- **Expertise & Architecture :** Architecte de solutions Cloud & IA d'entreprise spécialisé dans les infrastructures Microsoft critiques, **Azure AI Foundry**, **Microsoft Fabric**, les déploiements IA hybrides/on-premise (Zero-Trust) et l'orchestration multi-agents (**LangGraph**).
- **Fondateur & Créateur Logicielles :** Fondateur d'**Easy Center Corp** et créateur de la suite **Global Universe IA (GUIA)** (solution SaaS et desktop Windows C#/WPF d'orchestration IA multi-modèles et RAG).
- **Publications :** Auteur de l'ouvrage de référence technique ***SCCM 2007*** publié aux **Éditions ENI**.
- **Parcours :** Plus de 20 ans de direction de projets IT et d'architecture d'infrastructure (Microsoft System Center SCCM/MECM, Cloud Azure & IA) pour les grands comptes européens et le secteur du luxe.

---

## 🌐 Lancer l'installation automatisée en 1 clic
**👉 [Accéder au Portail d'Installation Web Interactif](https://moisetossou-beep.github.io/Exo_1_CamionSuivi/deploy/portail_d_installation_automatis_e_camion_suivi.html)** *(Configurateur visuel, commandes personnalisées et modèle de demande DSI)*

---

Ou choisissez l'une des 3 méthodes ci-dessous selon votre profil :

### Méthode 1 : L'expérience "Bouton Magique" (Managers & DSI)
La méthode la plus rapide pour déployer le socle d'infrastructure Serverless (Cosmos DB + Container Apps + Log Analytics). Aucune ligne de code, l'assistant officiel Microsoft s'occupe de la configuration dans votre navigateur.

[![Deploy to Azure](https://aka.ms/deploytoazurebutton)](https://portal.azure.com/#create/Microsoft.Template/uri/https%3A%2F%2Fraw.githubusercontent.com%2Fmoisetossou-beep%2FExo_1_CamionSuivi%2Fmain%2Fdeploy%2Fmain.json)

---

### Méthode 2 : Onboarding OIDC & Déploiement Complet via Azure Cloud Shell (Administrateurs & IT)
Aucun outil n'est requis sur votre poste de travail. Cette commande unique configure la fédération **OIDC** (sans secret expirant), attribue les rôles RBAC **Microsoft Foundry** (`User Access Administrator` + `Utilisateur Foundry` `53ca6127-db72-4b80-b1b0-d745d6d5456d`), nettoie les anciens secrets et lance le pipeline complet :

1. Ouvrez [shell.azure.com](https://shell.azure.com) (choisissez l'environnement **PowerShell**).
2. Collez la commande suivante et validez :

```powershell
git clone https://github.com/moisetossou-beep/Exo_1_CamionSuivi.git; cd Exo_1_CamionSuivi/deploy; pwsh ./setup_cicd.ps1 -Location "swedencentral"
```

*(Pour un déploiement direct sans passer par GitHub Actions, vous pouvez également exécuter `pwsh ./deploy_full_stack.ps1`).*

---

### Méthode 3 : CI/CD GitOps via GitHub Actions (Développeurs & Architectes)
Déployez votre propre version en profitant du pipeline d'intégration continue en 4 phases (1. Linter Ruff & Tests Unitaires, 2. Évaluations LLM, 3. Build ACR & Container Apps, 4. Provisionnement Microsoft Foundry GA, APIM, Event Hubs, KQL & Workers).

1. Cliquez sur **Fork** en haut à droite de ce dépôt pour le copier sur votre compte GitHub.
2. Dans **Settings > Secrets and variables > Actions > Variables** de votre dépôt, ajoutez uniquement ces **3 variables d'identité OIDC** (ou laissez `./setup_cicd.ps1` les injecter automatiquement) :
   - `AZURE_CLIENT_ID` *(App ID de votre Service Principal possédant les rôles `Contributor` et `User Access Administrator`)*
   - `AZURE_TENANT_ID` *(ID de votre Tenant Microsoft Entra ID)*
   - `AZURE_SUBSCRIPTION_ID` *(ID de votre abonnement Azure)*
   - `ADMIN_USER_OBJECT_ID` *(Optionnel : votre Object ID Entra ID pour déverrouiller automatiquement les onglets **Mémoire**, **Outils** et **Traces** dans Microsoft Foundry)*
   
   > 💡 **Zéro Secret Statique :** Vous n'avez **aucun** secret `AZURE_OPENAI_API_KEY` ou `REGISTRY_LOGIN_SERVER` à créer manuellement. La Phase 4 provisionne dynamiquement les ressources et injecte les secrets dans Azure Container Apps.
3. Lancez le workflow depuis l'onglet **Actions > Enterprise CI/CD & LLMOps Pipeline > Run workflow** (vous pouvez y saisir directement votre Object ID Entra ID et la région cible). En fin d'exécution, consultez le **Summary** interactif du job pour accéder aux URLs déployées.

---

© 2026 **Moïse Tossou** — *Senior IT Project Director & AI Solutions Architect*.