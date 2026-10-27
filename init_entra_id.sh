#!/bin/bash
# Définition des variables pour la Tour de Contrôle
USER_EMAIL="admin@moisetossouiahotmail.onmicrosoft.com"
GROUP_NAME="sg-fleet-globaladmins"

# Vérification de l'existence du groupe
EXISTING_GROUP=$(az ad group list --display-name "$GROUP_NAME" --query "[0].id" -o tsv)

if [ -z "$EXISTING_GROUP" ]; then
    echo "Création du groupe de sécurité $GROUP_NAME..."
    GROUP_ID=$(az ad group create --display-name "$GROUP_NAME" --mail-nickname "sgfleetadmins" --security-enabled true --query id -o tsv)
else
    echo "Le groupe $GROUP_NAME existe déjà."
    GROUP_ID=$EXISTING_GROUP
fi

# Récupération de l'ID utilisateur
echo "Récupération de l'identité pour $USER_EMAIL..."
USER_ID=$(az ad user show --id "$USER_EMAIL" --query id -o tsv)

# Affectation de l'utilisateur au groupe
echo "Injection du compte dans le groupe..."
az ad group member add --group "$GROUP_ID" --member-id "$USER_ID" 2>/dev/null || echo "L'utilisateur est déjà membre du groupe."

echo "✅ Configuration Entra ID terminée."