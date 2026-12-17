import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

export type Language = "en" | "fr";

const translations = {
  en: {
    assistant: "Assistant",
    search: "Search",
    evaluation: "Evaluation",
    language: "Language",
    documentSearch: "Document search",
    company: "Company",
    question: "Question",
    documentType: "Document type",
    allTypes: "All types",
    searchButton: "Search",
    searching: "Searching...",
    evaluationTitle: "Evaluation",
  },
  fr: {
    assistant: "Assistant",
    search: "Recherche",
    evaluation: "Évaluation",
    language: "Langue",
    documentSearch: "Recherche documentaire",
    company: "Entreprise",
    question: "Question",
    documentType: "Type de document",
    allTypes: "Tous les types",
    searchButton: "Rechercher",
    searching: "Recherche...",
    evaluationTitle: "Évaluation",
  },
} as const;

export const evalLabels = {
  en: {
    quickTitle: "15-minute review",
    quickIntro: "A fixed sample of up to 60 additional passages across question types, estimated at 15 seconds each.",
    blind: "These are blind suggestions, not a representative benchmark.",
    prepare: "Prepare short review",
    complete: "Short review complete.",
    judge: "Judge passages",
    buildPool: "Build pool",
    poolDepth: "Depth per method",
    questionNotes: "Question notes",
    saveFlag: "Save question flag",
    yes: "Yes",
    partial: "Partial",
    no: "No",
    wrongScope: "Wrong scope",
    notesSaved: "Notes (saved with a judgment; not saved when skipped)",
    newQuestion: "New question",
    saveQuestion: "Save new question",
    saving: "Saving...",
    answerable: "Answerable?",
    pooledMetrics: "Pooled relevance metrics",
    provisional: "Provisional metrics",
  },
  fr: {
    quickTitle: "Revue de 15 minutes",
    quickIntro: "Échantillon fixe de jusqu'à 60 passages supplémentaires, selon les types de question, estimé à 15 secondes chacun.",
    blind: "Suggestions aveugles, pas un test représentatif.",
    prepare: "Préparer la revue courte",
    complete: "Revue courte terminée.",
    judge: "Évaluer les passages",
    buildPool: "Construire le groupe",
    poolDepth: "Profondeur par méthode",
    questionNotes: "Notes sur la question",
    saveFlag: "Enregistrer le signalement",
    yes: "Oui",
    partial: "Partiel",
    no: "Non",
    wrongScope: "Mauvais périmètre",
    notesSaved: "Notes (enregistrées avec un jugement ; pas lors d'un passage)",
    newQuestion: "Nouvelle question",
    saveQuestion: "Enregistrer la nouvelle question",
    saving: "Enregistrement...",
    answerable: "Question répondable ?",
    pooledMetrics: "Indicateurs agrégés de pertinence",
    provisional: "Indicateurs provisoires",
  },
} as const;

type TranslationKey = keyof typeof translations.en;

export const assistantLabels = {
  en: {
    title: "Financial research assistant",
    intro: "Explore prices, news and filings. This tool does not provide investment recommendations.",
    requestType: "Request type",
    question: "Ask a question",
    brief: "Daily brief",
    company: "Company",
    questionLabel: "Question",
    questionPlaceholder: "Example: What was revenue in Q1 2026?",
    asOf: "As of",
    tradingDate: "Trading date",
    dateHelp: "Dates use the Europe/Paris calendar. A brief refreshes public prices, news and filings for the largest and unusual moves, and falls back to the latest available prior trading day when needed.",
    latestPrice: "Latest stored price date",
    openEvidence: "Show evidence only",
    generate: "Generate with OpenAI",
    generatingBrief: "Fetching public data and preparing brief...",
    generatingAnswer: "Searching sources and prices...",
    fetchingQuestion: "Fetching and indexing the latest filings and news for this company...",
    fetchingBrief: "Fetching and indexing public prices, filings and news...",
    dailyBrief: "Daily brief",
    generatedAnswer: "Generated answer",
    localEvidence: "Local evidence",
    insufficientEvidence: "Not enough evidence",
    requestedDate: "Requested date",
    reportDate: "Report date",
    evidenceSources: "Evidence and sources",
    openSource: "Open source document",
    publicationUnavailable: "Date unavailable",
    marketMoves: "Daily market moves",
    glance: "The day at a glance",
    marketMovesCoverage: "Market moves and related coverage",
    newsDay: "News of the day",
    losers: "Losers: largest fall first",
    winners: "Winners: largest gain first",
    unusualMoves: "Unusual moves",
  },
  fr: {
    title: "Assistant de recherche financière",
    intro: "Explorez les cours, les actualités et les documents. Cet outil ne fournit aucune recommandation d'investissement.",
    requestType: "Type de demande",
    question: "Poser une question",
    brief: "Synthèse quotidienne",
    company: "Entreprise",
    questionLabel: "Question",
    questionPlaceholder: "Exemple : Quel était le chiffre d'affaires au T1 2026 ?",
    asOf: "Au",
    tradingDate: "Date de séance",
    dateHelp: "Les dates suivent le calendrier Europe/Paris. Une synthèse actualise les cours publics, les actualités et les documents pour les mouvements les plus importants ou inhabituels, puis utilise la dernière séance disponible si nécessaire.",
    latestPrice: "Dernière date de cours enregistrée",
    openEvidence: "Afficher uniquement les preuves",
    generate: "Générer avec OpenAI",
    generatingBrief: "Actualisation des données publiques et préparation...",
    generatingAnswer: "Recherche dans les sources et les cours...",
    fetchingQuestion: "Actualisation et indexation des derniers documents et actualités de cette entreprise...",
    fetchingBrief: "Actualisation et indexation des cours, documents et actualités publics...",
    dailyBrief: "Synthèse quotidienne",
    generatedAnswer: "Réponse générée",
    localEvidence: "Preuves locales",
    insufficientEvidence: "Preuves insuffisantes",
    requestedDate: "Date demandée",
    reportDate: "Date de la synthèse",
    evidenceSources: "Preuves et sources",
    openSource: "Ouvrir le document source",
    publicationUnavailable: "Date indisponible",
    marketMoves: "Mouvements du marché",
    glance: "La journée en bref",
    marketMovesCoverage: "Mouvements de marché et couverture associée",
    newsDay: "Actualités du jour",
    losers: "Baisse : plus forte baisse en premier",
    winners: "Hausse : plus forte hausse en premier",
    unusualMoves: "Mouvements inhabituels",
  },
} as const;

export const commonLabels = {
  en: {
    loading: "Loading...",
    retry: "Retry",
    searchingCorpus: "Searching the corpus...",
    noPassages: "No passages matched this query.",
    dateUnavailable: "Date unavailable",
    noPage: "No page",
    page: "Page",
    score: "Score",
    bm25Rank: "BM25 rank",
    denseRank: "Dense rank",
    showFullText: "Show full text",
    fullPassage: "Full passage",
    searchMode: "Search mode",
    pilotNote: "Dense and hybrid only cover a pilot subset of the corpus.",
    searchFailed: "Search request failed.",
    unableFullText: "Unable to load full text.",
    unableCompanies: "Unable to load companies.",
    calculate: "Calculate metrics",
    calculating: "Calculating...",
    variants: "Variants",
    overall: "Overall",
    group: "Group",
    all: "All",
    none: "None",
    source: "Source",
    unavailable: "Unavailable",
    reviewer: "Reviewer",
    notes: "Notes",
    skip: "Skip",
    undo: "Undo last",
    searchMore: "Search more",
    searchTerms: "Search terms",
    findPassages: "Find passages",
    addToPool: "Add to pool",
    noPassagesFound: "No passages found.",
  },
  fr: {
    loading: "Chargement...",
    retry: "Réessayer",
    searchingCorpus: "Recherche dans le corpus...",
    noPassages: "Aucun passage ne correspond à cette requête.",
    dateUnavailable: "Date indisponible",
    noPage: "Sans page",
    page: "Page",
    score: "Score",
    bm25Rank: "Rang BM25",
    denseRank: "Rang dense",
    showFullText: "Afficher tout le texte",
    fullPassage: "Passage complet",
    searchMode: "Mode de recherche",
    pilotNote: "Les modes dense et hybride ne couvrent qu'un sous-échantillon pilote du corpus.",
    searchFailed: "La recherche a échoué.",
    unableFullText: "Impossible de charger le texte complet.",
    unableCompanies: "Impossible de charger les entreprises.",
    calculate: "Calculer les indicateurs",
    calculating: "Calcul en cours...",
    variants: "Variantes",
    overall: "Global",
    group: "Groupe",
    all: "Tous",
    none: "Aucun",
    source: "Source",
    unavailable: "Indisponible",
    reviewer: "Relecteur",
    notes: "Notes",
    skip: "Passer",
    undo: "Annuler la dernière action",
    searchMore: "Rechercher davantage",
    searchTerms: "Termes de recherche",
    findPassages: "Trouver des passages",
    addToPool: "Ajouter au groupe",
    noPassagesFound: "Aucun passage trouvé.",
  },
} as const;

interface I18nContextValue {
  language: Language;
  setLanguage: (language: Language) => void;
  t: (key: TranslationKey) => string;
}

const I18nContext = createContext<I18nContextValue | null>(null);

export function I18nProvider({ children }: { children: ReactNode }) {
  const [language, setLanguageState] = useState<Language>(() => {
    const saved = window.localStorage.getItem("finagent-language");
    return saved === "fr" ? "fr" : "en";
  });

  useEffect(() => {
    window.localStorage.setItem("finagent-language", language);
    document.documentElement.lang = language;
  }, [language]);

  function setLanguage(next: Language) {
    setLanguageState(next);
  }

  function t(key: TranslationKey) {
    return translations[language][key];
  }

  return (
    <I18nContext.Provider value={{ language, setLanguage, t }}>
      {children}
    </I18nContext.Provider>
  );
}

export function useI18n() {
  const context = useContext(I18nContext);
  if (!context) throw new Error("useI18n must be used within I18nProvider");
  return context;
}
