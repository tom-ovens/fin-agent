import { useEffect, useState } from "react";
import { getTickers } from "./api/client";
import type { TickerSummary } from "./api/types";
import EvalMetrics from "./EvalMetrics";
import NewEvalQuestion from "./NewEvalQuestion";
import PoolMetrics from "./PoolMetrics";
import PoolReview from "./PoolReview";
import QuickReview from "./QuickReview";

export default function EvaluationPage() {
  const [tab, setTab] = useState<"quick" | "judge" | "metrics" | "legacy" | "new">("quick");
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
    <header className="header"><p className="eyebrow">fin-agent</p><h1>Evaluation</h1></header>
    <p className="alert">Passage judgments are independent of search methods. Pools are incomplete, and vector coverage differs; no model has been selected.</p>
    <nav className="sub-nav" aria-label="Evaluation sections">
      <button type="button" aria-current={tab === "quick" ? "page" : undefined} onClick={() => setTab("quick")}>15-minute review</button>
      <button type="button" aria-current={tab === "judge" ? "page" : undefined} onClick={() => setTab("judge")}>Judge passages</button>
      <button type="button" aria-current={tab === "metrics" ? "page" : undefined} onClick={() => setTab("metrics")}>Pooled metrics</button>
      <button type="button" aria-current={tab === "legacy" ? "page" : undefined} onClick={() => setTab("legacy")}>Legacy gold metrics</button>
      <button type="button" aria-current={tab === "new" ? "page" : undefined} onClick={() => setTab("new")}>New question</button>
    </nav>
    {error && <div className="alert alert-error" role="alert">{error}</div>}
    {tab === "quick" && <QuickReview />}
    {tab === "judge" && <PoolReview initialQuestionId={initialQuestionId} />}
    {tab === "metrics" && <PoolMetrics />}
    {tab === "legacy" && <><p className="alert">Legacy metrics use the old, unreviewed gold labels; they are not pooled judgments.</p><EvalMetrics /></>}
    {tab === "new" && <NewEvalQuestion tickers={tickers} onCreated={(question) => { setInitialQuestionId(question.id); setTab("judge"); }} />}
  </main>;
}
