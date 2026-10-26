# Déploiement automatisé — Camion Suivi

Cette procédure installe la solution complète sur Azure en une commande :
- **Azure Container Apps** : exécution continue 24h/24, accessible en HTTPS sans machine locale.
- **Azure Cosmos DB (Serverless)** : base de données managée sans verrou SMB, scalabilité multi-utilisateur instantanée.
- **Log Analytics** : centralisation des journaux d'audit et de télémétrie.

---

## Méthode 1 : En 1 ligne depuis Azure Cloud Shell (Recommandé)

Aucun outil n'est requis sur votre poste de travail.

1. Ouvrez la console Azure Cloud Shell sur [shell.azure.com](https://shell.azure.com) (choisir l'environnement **PowerShell**).
2. Collez la commande suivante et validez :

```powershell
git clone https://github.com/moisetossou-beep/Exo_1_CamionSuivi.git; cd Exo_1_CamionSuivi/deploy; pwsh ./deploy_full_stack.ps1
```

---

## Méthode 2 : Depuis votre terminal local (PowerShell)

### Prérequis
- [Azure CLI](https://learn.microsoft.com/fr-fr/cli/azure/install-azure-cli) installé.
- Session ouverte via la commande `az login`.

### Exécution
```powershell
cd deploy
./deploy_full_stack.ps1 -Location "swedencentral" -ResourceGroupName "rg-camion-suivi-prod"
```

---

## Prérequis de droits pour les environnements d'entreprise (DSI)

Si le script signale un blocage d'autorisation dans votre tenant d'entreprise, transmettez cette demande type à votre équipe Cloud Platform / DSI :

> **Demande d'attribution de droits Azure :**
> - **Rôle minimal requis :** `Contributeur` (*Contributor*) sur un groupe de ressources dédié (ex. `rg-camion-suivi-prod`).
> - **Fournisseurs de ressources à activer sur la souscription :**
>   - `Microsoft.App`
>   - `Microsoft.DocumentDB`
>   - `Microsoft.OperationalInsights`
>   - `Microsoft.CognitiveServices`