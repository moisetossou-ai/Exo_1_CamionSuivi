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
git clone [https://github.com/moisetossou-beep/Exo_1_CamionSuivi.git](https://github.com/moisetossou-beep/Exo_1_CamionSuivi.git); cd Exo_1_CamionSuivi/deploy; ./deploy.ps1