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
    AssistantPage.tsx    Questions, aperçu local et bref quotidien avec sources.
    EvaluationPage.tsx   Navigation entre les écrans d'évaluation.
    QuickReview.tsx      Révision courte, aveugle et figée.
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

## Assistant et bref quotidien

`AssistantPage.tsx` affiche les données locales sans appeler de modèle pour les
questions, sauf demande explicite. Une question porte sur une entreprise et une
date ; le bref actualise les prix et cherche des nouvelles et communiqués pour
les cinq plus fortes variations et toutes les valeurs avec |z| > 2. Si la date
n'est pas disponible ou pas encore clôturée, il utilise
la dernière journée comparable antérieure et affiche les deux dates. Les
échecs et limites de couverture sont signalés. Les nouveaux passages rejoignent
la recherche lexicale sans recalcul des vecteurs. Les textes longs sont
raccourcis et signalés. Le bref présente les noms des entreprises, deux
graphiques compacts côte à côte (baisses à gauche et hausses à droite, empilés
sur petit écran), chaque variation avec son z-score, et les valeurs inhabituelles
avec |z| > 2. Une synthèse IA figure en premier, suivie des graphiques ; les
nouvelles et les sources par entreprise restent accessibles dans des sections
dépliables. Le bref utilise toutes les nouvelles disponibles du jour reconnues
comme liées au CAC 40 ou au marché, ainsi que celles des six jours précédents
pour les plus fortes variations et les valeurs inhabituelles. Les règles de
filtrage peuvent manquer ou mal classer des articles ; elles ne garantissent
pas que le modèle ignore les entreprises hors CAC 40. Une mention d'entreprise
ne prouve pas la cause d'une variation.
L'aperçu du marché comprend un graphique des clôtures de l'indice CAC 40 sur
les 12 mois précédant la date du bref, sa variation et son z-score sur 60
rendements précédents, ainsi que VIX, EUR/USD et le futur continu Brent. Les
dates des clôtures et les données manquantes ou anciennes restent visibles ;
les heures de clôture des marchés peuvent différer. La couleur indique le
sens de la variation quotidienne ; le survol, le toucher ou les flèches du
clavier permettent de consulter chaque clôture disponible du CAC 40.
Les questions affichent aussi un graphique interactif des clôtures de
l'entreprise sur un an ; les données manquantes sont recherchées sans écraser
les prix existants et les lacunes sont signalées. Les actions « Show evidence
only » et « Generate with OpenAI » remplacent les cases à cocher de l'assistant.
Une absence de nouvelles du jour indique que les flux RSS peuvent ne plus
conserver les articles historiques.
Le bref demande une synthèse OpenAI après confirmation ; pour les questions,
OpenAI reste facultatif. La demande envoie les extraits au fournisseur, peut
être payante et demande une confirmation. Ne pas y saisir de
données sensibles. Le backend vérifie les identifiants des sources, mais pas
la véracité de chaque affirmation : il faut vérifier le document d'origine.

## Réviser une question

1. `EvaluationPage.tsx` affiche les onglets et charge les entreprises.
   L'onglet « 15-minute review » propose jusqu'à 60 passages non jugés,
   choisis une fois parmi les pools existants et répartis par type de question.
   À 15 secondes par passage, cela fait environ 15 minutes ; la vérification
   des sources peut prendre plus longtemps. `QuickReview.tsx` enregistre les
   jugements dans le même journal que la révision complète. Les passages
   ignorés restent non jugés ; les notes ne sont enregistrées qu'au jugement.
   Le choix est figé dans `data/eval/quick_review.jsonl` et ne modifie pas les
   pools. Cet échantillon biaisé ne suffit pas à comparer les modèles.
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
