# 🚀 Camion Suivi — Déploiement Entreprise Zéro-Friction

Cette procédure installe la solution complète "Camion Suivi" sur l'infrastructure Microsoft Azure.
L'architecture déployée comprend :
- **Azure Container Apps** : Exécution continue (24h/24) du backend FastAPI et du frontend web, sécurisée via HTTPS sans machine locale.
- **Azure Cosmos DB (Serverless)** : Base de données NoSQL garantie sans verrou SMB, offrant une scalabilité multi-utilisateur instantanée et la gestion du Bootstrap Zero-Trust (RBAC).
- **Azure AI Foundry (OpenAI)** : Modèle d'arbitrage `gpt-5o-mini` préconfiguré.
- **Log Analytics** : Centralisation des journaux d'audit et de la télémétrie.

---

## 🚀 Lancer l'installation automatisée en 1 clic
**👉 [Accéder au Portail d'Installation Web](https://moisetossou-beep.github.io/Exo_1_CamionSuivi/deploy/portail_d_installation_automatis_e_camion_suivi.html)** *(Visuel et interactif)*

---

Ou choisissez l'une des 3 méthodes ci-dessous selon votre profil :

### Méthode 1 : L'expérience "Bouton Magique" (Managers & DSI)
La méthode la plus rapide. Aucune ligne de code, l'assistant officiel Microsoft s'occupe de tout dans votre navigateur.

[![Deploy to Azure](https://aka.ms/deploytoazurebutton)](https://portal.azure.com/#create/Microsoft.Template/uri/https%3A%2F%2Fraw.githubusercontent.com%2Fmoisetossou-beep%2FExo_1_CamionSuivi%2Fmain%2Fdeploy%2Fmain.json)

---

### Méthode 2 : Via Azure Cloud Shell (Administrateurs & IT)
Aucun outil n'est requis sur votre poste de travail. Cette méthode orchestre également l'instanciation de l'IA (AI Foundry) et l'audit Fabric.

1. Ouvrez [shell.azure.com](https://shell.azure.com) (choisissez l'environnement **PowerShell**).
2. Collez la commande suivante et validez :

```powershell
git clone https://github.com/moisetossou-beep/Exo_1_CamionSuivi.git; cd Exo_1_CamionSuivi/deploy; pwsh ./deploy_full_stack.ps1
```

---

### Méthode 3 : CI/CD GitOps via GitHub Actions (Développeurs)
Déployez votre propre version en profitant du pipeline d'intégration continue inclus (Tests, Évaluations LLM, Déploiement Azure, Bootstrap OIDC).

1. Cliquez sur **Fork** en haut à droite de ce dépôt pour le copier sur votre compte.
2. Dans les **Settings > Secrets and variables > Actions** de votre nouveau dépôt, ajoutez les variables d'environnement requises :
   - `AZURE_CLIENT_ID`
   - `AZURE_TENANT_ID`
   - `AZURE_SUBSCRIPTION_ID`
   - `AZURE_OPENAI_ENDPOINT`
   - `AZURE_OPENAI_DEPLOYMENT_NAME`
   - Le secret `AZURE_OPENAI_API_KEY` (dans la section "Secrets").
3. Modifiez un fichier ou lancez manuellement le workflow depuis l'onglet **Actions**. Le déploiement complet (Infrastructure + Code) s'exécutera tout seul !

---

## 👨‍💻 À propos de l'auteur

**Moïse Tossou**  
*Senior IT Project Director & AI Solutions Architect*

Créateur de cette architecture Zero-Trust et fondateur de la suite *Global Universe IA*. Passionné par l'intégration d'architectures Cloud d'entreprise, Microsoft Fabric et l'orchestration multi-agents.
