import { useEffect, useState } from "react";
import { getTickers } from "./api/client";
import type { TickerSummary } from "./api/types";
import EvalMetrics from "./EvalMetrics";
import NewEvalQuestion from "./NewEvalQuestion";
import PoolMetrics from "./PoolMetrics";
import PoolReview from "./PoolReview";
import QuickReview from "./QuickReview";
import GoldReview from "./GoldReview";
import { useI18n } from "./i18n";

export default function EvaluationPage() {
  const { language, t } = useI18n();
  const [tab, setTab] = useState<"quick" | "judge" | "gold" | "metrics" | "legacy" | "new">("quick");
  const [tickers, setTickers] = useState<TickerSummary[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [initialQuestionId, setInitialQuestionId] = useState("");

  useEffect(() => {
    let active = true;
    getTickers().then((items) => { if (active) setTickers(items); })
      .catch((problem: unknown) => {
        if (active) setError(problem instanceof Error ? problem.message : "Companies unavailable.");
      });
    return () => { active = false; };
  }, []);

  return <main className="page eval-page">
    <header className="header"><p className="eyebrow">fin-agent</p><h1>{t("evaluationTitle")}</h1></header>
    <p className="alert">{language === "fr" ? "Les jugements de passages sont indépendants des méthodes de recherche. Les groupes sont incomplets et la couverture vectorielle varie ; aucun modèle n'a été sélectionné." : "Passage judgments are independent of search methods. Pools are incomplete, and vector coverage differs; no model has been selected."}</p>
    <nav className="sub-nav" aria-label="Evaluation sections">
      <button type="button" aria-current={tab === "quick" ? "page" : undefined} onClick={() => setTab("quick")}>{language === "fr" ? "Revue 15 minutes" : "15-minute review"}</button>
      <button type="button" aria-current={tab === "judge" ? "page" : undefined} onClick={() => setTab("judge")}>{language === "fr" ? "Évaluer les passages" : "Judge passages"}</button>
      <button type="button" aria-current={tab === "gold" ? "page" : undefined} onClick={() => setTab("gold")}>{language === "fr" ? "Réviser les Gold" : "Review Golds"}</button>
      <button type="button" aria-current={tab === "metrics" ? "page" : undefined} onClick={() => setTab("metrics")}>{language === "fr" ? "Indicateurs regroupés" : "Pooled metrics"}</button>
      <button type="button" aria-current={tab === "legacy" ? "page" : undefined} onClick={() => setTab("legacy")}>{language === "fr" ? "Indicateurs Gold historiques" : "Legacy gold metrics"}</button>
      <button type="button" aria-current={tab === "new" ? "page" : undefined} onClick={() => setTab("new")}>{language === "fr" ? "Nouvelle question" : "New question"}</button>
    </nav>
    {error && <div className="alert alert-error" role="alert">{error}</div>}
    {tab === "quick" && <QuickReview />}
    {tab === "judge" && <PoolReview initialQuestionId={initialQuestionId} />}
    {tab === "gold" && <GoldReview />}
    {tab === "metrics" && <PoolMetrics />}
    {tab === "legacy" && <><p className="alert">{language === "fr" ? "Les indicateurs historiques utilisent les anciens libellés Gold non évalués ; ce ne sont pas des jugements agrégés." : "Legacy metrics use the old, unreviewed gold labels; they are not pooled judgments."}</p><EvalMetrics /></>}
    {tab === "new" && <NewEvalQuestion tickers={tickers} onCreated={(question) => { setInitialQuestionId(question.id); setTab("judge"); }} />}
  </main>;
}
