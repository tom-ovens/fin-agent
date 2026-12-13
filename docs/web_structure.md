# Structure du frontend `web/`

Ce dossier contient les écrans de recherche et de révision de l'évaluation.
Il n'exécute pas le backend Python et ne contient aucune clé API.

## Fichiers principaux

```text
web/
  index.html             Point d'entrée HTML charge src/main.tsx.
  package.json           Commandes npm et dépendances React/Vite.
  package-lock.json      Versions exactes installées.
  tsconfig.json          Configuration utilisée par « tsc --noEmit » (code React).
  tsconfig.app.json      Règles strictes pour le code React.
  tsconfig.node.json     Règles strictes pour vite.config.ts.
  vite.config.ts         Serveur Vite sur localhost:5173 (origine autorisée).
  .env.example           Exemple pour VITE_API_BASE_URL.
  src/
    main.tsx             Démarre React et charge l'interface.
    App.tsx              Navigation principale et écran de recherche.
    EvaluationPage.tsx   Liste des questions, comparaison et formulaire de verdict.
    GoldSearch.tsx       Recherche de passages à proposer comme réponses valides.
    NewEvalQuestion.tsx  Formulaire de création d'une question personnelle.
    EvalMetrics.tsx      Calcul et affichage des métriques provisoires.
    styles.css           Tout le style CSS simple.
    vite-env.d.ts        Types fournis par Vite.
    api/
      types.ts           Types TypeScript correspondant aux réponses FastAPI.
      client.ts          Fonctions HTTP vers le backend, dont /eval.
```

## Flux d'une recherche

1. `main.tsx` charge `App.tsx`.
2. `App.tsx` appelle `getTickers()` au démarrage.
3. Le formulaire choisit entreprise, question, type de document et mode.
4. `search()` construit les paramètres HTTP dans `api/client.ts`.
5. FastAPI répond avec `SearchResponse`.
6. `App.tsx` affiche les cartes ou les états loading/empty/error.
7. « Show full text » appelle `getChunk()`.
8. « Open source document » ouvre `source_link` dans un nouvel onglet.

## Réviser une question

1. `EvaluationPage.tsx` charge la liste et les passages gold de la question,
   sans lancer de recherche. La comparaison des méthodes est facultative.
2. `GoldSearch.tsx` permet de rechercher un passage supplémentaire avec BM25.
3. Le formulaire envoie le verdict au backend : il ajoute une ligne au journal
   sans modifier les labels initiaux. Les cases restent modifiables ensuite.
   Un identifiant gold peut regrouper plusieurs passages : rejeter cet
   identifiant rejette le groupe, et on peut ensuite accepter un passage précis.
4. `NewEvalQuestion.tsx` crée une question dans un fichier séparé.
5. `EvalMetrics.tsx` affiche les métriques par type et langue. Les calculs de
   groupe utilisent uniquement les vecteurs de questions déjà en cache.

Une variante dense/hybride lancée pour une question peut créer un seul
vecteur de question payant par modèle s'il n'est pas déjà en cache. Aucun
vecteur du corpus n'est créé. Les métriques restent provisoires : les modèles
ne couvrent pas les mêmes passages.

## Modifier l'URL du backend

Copier `.env.example` vers `.env.local` si besoin, puis changer:

```text
VITE_API_BASE_URL=http://127.0.0.1:8000
```

Cette variable est uniquement côté navigateur. Ne jamais y placer une clé API.

## Ajouter un champ

Commencer par `src/api/types.ts`: il décrit les données reçues du backend.
Ajouter ensuite l'appel HTTP dans `src/api/client.ts`, puis afficher le champ
dans `src/App.tsx`. TypeScript signalera les propriétés manquantes ou mal
orthographiées.

## Types stricts

`tsconfig.app.json` utilise `strict: true`. Cela demande à TypeScript de
détecter les valeurs potentiellement nulles, les tableaux mal typés et les
objets incomplets. C'est plus de sécurité, au prix de quelques annotations
simples.
