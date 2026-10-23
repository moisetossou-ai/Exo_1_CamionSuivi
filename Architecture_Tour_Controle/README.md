# Architecture Modulaire - Tour de Contrôle IA

Ce projet a été refactoré pour appliquer les **Best Practices** de développement logiciel applicables aux gros projets web.

## Nouvelles Bonnes Pratiques Appliquées :

1. **Séparation des préoccupations (Separation of Concerns)**
   - Le code HTML est isolé dans `index.html`.
   - Les styles sont dans `css/style.css`.
   - La logique métier est dans `js/`.

2. **Modularité (ES6 Modules)**
   - Fini le fichier de 1100 lignes. Le JavaScript est découpé en fonctions logiques.
   - `modules/state.js` : Centralise les variables globales (Source de vérité unique).
   - `modules/map.js` : Gère uniquement Leaflet.
   - `services/auth.js` : Gère MSAL et l'authentification.
   - `services/websocket.js` : Gère la connexion temps réel.

3. **Facilité de Maintenance et de Travail en Équipe**
   - Chaque développeur peut travailler sur un fichier distinct (ex: l'expert Azure sur `auth.js`, l'intégrateur sur `style.css`) sans créer de conflits (merge conflicts) dans Git.

## Comment l'utiliser
1. Copiez la structure HTML du fichier d'origine dans le `<body>` du nouveau `index.html`.
2. Lancez un serveur local (ex: Live Server sur VS Code) pour que les `import` ES6 fonctionnent correctement.
