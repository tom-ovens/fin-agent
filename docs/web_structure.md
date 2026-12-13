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
    EvaluationPage.tsx   Navigation entre les écrans d'évaluation.
    PoolReview.tsx       Choix de question, construction du pool et jugement aveugle.
    PoolMetrics.tsx      Tableaux de métriques calculées sur les pools figés.
    GoldSearch.tsx       Recherche de passages à proposer comme réponses valides.
    NewEvalQuestion.tsx  Formulaire de création d'une question personnelle.
    EvalMetrics.tsx      Affichage des anciennes métriques gold (« legacy »).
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

1. `EvaluationPage.tsx` affiche les onglets et charge les entreprises.
2. `PoolReview.tsx` liste les questions et demande au backend de construire un
   pool figé. Les méthodes ne sont visibles que dans les réglages, pas sur la
   carte à juger. Les vecteurs de question et de corpus doivent déjà être en
   cache : aucun appel payant n'est lancé pour le pool.
3. Le backend envoie un passage à la fois. Les boutons 1 à 4 enregistrent un
   jugement ; « Undo last » ajoute une ligne qui annule le dernier jugement.
   « Search more » recherche et ajoute un passage manuel au pool.
4. `PoolMetrics.tsx` affiche les résultats stricts et tolérants, les passages
   non jugés et la couverture de chaque variante. Le rappel porte sur les
   passages pertinents jugés du pool, pas sur tout le corpus.
5. `NewEvalQuestion.tsx` crée une question ; `GoldSearch.tsx` sert à ce
   formulaire historique. `EvalMetrics.tsx` garde les anciennes métriques gold.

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
