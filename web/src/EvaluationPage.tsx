import { useEffect, useState } from "react";
import {
  getChunk,
  getEvalQuestion,
  getEvalQuestions,
  getTickers,
  saveVerdict,
} from "./api/client";
import type {
  ChunkDetail,
  EvalQuestion,
  EvalQuestionDetail,
  EvalQuestionsResponse,
  EvalResult,
  EvalVariant,
  TickerSummary,
  VerdictName,
} from "./api/types";
import EvalMetrics from "./EvalMetrics";
import GoldSearch from "./GoldSearch";
import NewEvalQuestion from "./NewEvalQuestion";

const variantNames: EvalVariant[] = [
  "bm25",
  "dense_small",
  "hybrid_small",
  "dense_large",
  "hybrid_large",
];
const verdictNames: VerdictName[] = [
  "gold OK",
  "gold wrong",
  "other passage also valid",
  "question unclear",
  "system failure",
];

function message(error: unknown): string {
  return error instanceof Error ? error.message : "The request failed.";
}

function PassageMetadata({ passage }: { passage: ChunkDetail | EvalResult }) {
  return (
    <>
      <p className="metadata">
        {passage.doc_id} · Passage {passage.chunk_id} · {passage.ticker} · {passage.doc_type} · {passage.language}
        {" · "}{passage.published_at ? new Date(passage.published_at).toLocaleDateString() : "Date unavailable"}
        {" · "}{passage.page_number ? `Page ${passage.page_number}` : passage.section ?? "No page"}
      </p>
      {passage.source_url && <p className="source-url">Source: {passage.source_url}</p>}
      {passage.also_in.length > 0 && (
        <p className="metadata">Also in: {passage.also_in.map((alias) => `${alias.filing_id} (${alias.source_url})`).join(", ")}</p>
      )}
      {passage.source_link && (
        <a className="source-link" href={passage.source_link} target="_blank" rel="noreferrer">
          Open full source document
        </a>
      )}
    </>
  );
}

function ResultCard({
  result,
  rank,
  selected,
  original,
  onToggle,
}: {
  result: EvalResult;
  rank: number;
  selected: boolean;
  original: boolean;
  onToggle: () => void;
}) {
  const [detail, setDetail] = useState<ChunkDetail | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function showText() {
    if (detail) {
      setDetail(null);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      setDetail(await getChunk(result.chunk_id));
    } catch (problem: unknown) {
      setError(message(problem));
    } finally {
      setLoading(false);
    }
  }

  return (
    <article className="result-card eval-result">
      <h4>#{rank} {result.title ?? result.doc_id}</h4>
      <PassageMetadata passage={result} />
      <p className="metadata">Score {result.score.toFixed(4)} · BM25 rank {result.bm25_rank ?? "n/a"} · Dense rank {result.dense_rank ?? "n/a"}</p>
      {result.gold_hit && <span className="badge">Gold hit</span>}
      {result.equivalent_reason && <p className="alert">Possible equivalent: {result.equivalent_reason}</p>}
      <p className="snippet">{result.snippet}</p>
      <div className="actions">
        <button type="button" onClick={() => void showText()} disabled={loading}>
          {loading ? "Loading..." : detail ? "Hide full text" : "Show full text"}
        </button>
      </div>
      {error && <div className="alert alert-error" role="alert">{error}</div>}
      {detail && <div className="full-text scroll-text">{detail.text}</div>}
      <label className="checkbox-line">
        <input type="checkbox" checked={selected} onChange={onToggle} disabled={result.gold_hit || original} />
        {" "}Also a valid answer{original ? " (use the gold checkbox above)" : ""}
      </label>
    </article>
  );
}

export default function EvaluationPage() {
  const [tab, setTab] = useState<"review" | "new" | "metrics">("review");
  const [tickers, setTickers] = useState<TickerSummary[]>([]);
  const [tickerError, setTickerError] = useState<string | null>(null);
  const [list, setList] = useState<EvalQuestionsResponse | null>(null);
  const [listLoading, setListLoading] = useState(false);
  const [listError, setListError] = useState<string | null>(null);
  const [reviewFilter, setReviewFilter] = useState("");
  const [emptyFilter, setEmptyFilter] = useState("");
  const [languageFilter, setLanguageFilter] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [failing, setFailing] = useState(false);
  const [filterVariant, setFilterVariant] = useState<EvalVariant>("bm25");
  const [revision, setRevision] = useState(0);
  const [selectedId, setSelectedId] = useState("");
  const [variants, setVariants] = useState<EvalVariant[]>([]);
  const [detail, setDetail] = useState<EvalQuestionDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [comparisonRequest, setComparisonRequest] = useState<{
    questionId: string;
    variants: EvalVariant[];
  } | null>(null);
  const [comparison, setComparison] = useState<EvalQuestionDetail | null>(null);
  const [comparisonLoading, setComparisonLoading] = useState(false);
  const [comparisonError, setComparisonError] = useState<string | null>(null);
  const [verdict, setVerdict] = useState<VerdictName | "">("");
  const [notes, setNotes] = useState("");
  const [reviewer, setReviewer] = useState("");
  const [extraGold, setExtraGold] = useState<string[]>([]);
  const [rejectedGold, setRejectedGold] = useState<string[]>([]);
  const [saving, setSaving] = useState(false);
  const [saveMessage, setSaveMessage] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    getTickers().then((items) => {
      if (active) setTickers(items);
    }).catch((error: unknown) => {
      if (active) setTickerError(message(error));
    });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    let active = true;
    setListLoading(true);
    setListError(null);
    getEvalQuestions({
      reviewed: reviewFilter === "" ? undefined : reviewFilter === "reviewed",
      emptyGold: emptyFilter === "" ? undefined : emptyFilter === "empty",
      language: languageFilter.trim() || undefined,
      type: typeFilter.trim() || undefined,
      failing,
      variant: filterVariant,
    }).then((response) => {
      if (!active) return;
      setList(response);
      setSelectedId((id) => response.questions.some((question) => question.id === id) ? id : response.questions[0]?.id ?? "");
    }).catch((error: unknown) => {
      if (active) setListError(message(error));
    }).finally(() => {
      if (active) setListLoading(false);
    });
    return () => { active = false; };
  }, [reviewFilter, emptyFilter, languageFilter, typeFilter, failing, filterVariant, revision]);

  useEffect(() => {
    const question = list?.questions.find((item) => item.id === selectedId);
    const latest = question?.latest_verdict;
    setVerdict(latest?.verdict ?? "");
    setNotes(latest?.notes ?? "");
    setExtraGold(latest?.accepted_extra_gold_ids ?? []);
    setRejectedGold(latest?.rejected_gold_ids ?? []);
    if (latest?.reviewer) setReviewer(latest.reviewer);
    setSaveMessage(null);
    setSaveError(null);
    // The form is reset only when choosing another question, not when variants change.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedId]);

  useEffect(() => {
    if (!selectedId) {
      setDetail(null);
      return;
    }
    let active = true;
    setDetailLoading(true);
    setDetailError(null);
    setDetail(null);
    getEvalQuestion(selectedId, []).then((response) => {
      if (active) setDetail(response);
    }).catch((error: unknown) => {
      if (active) setDetailError(message(error));
    }).finally(() => {
      if (active) setDetailLoading(false);
    });
    return () => { active = false; };
  }, [selectedId, revision]);

  useEffect(() => {
    setComparison(null);
    setComparisonError(null);
    if (!comparisonRequest || comparisonRequest.questionId !== selectedId) {
      setComparisonLoading(false);
      return;
    }
    let active = true;
    setComparisonLoading(true);
    getEvalQuestion(comparisonRequest.questionId, comparisonRequest.variants).then((response) => {
      if (active) setComparison(response);
    }).catch((error: unknown) => {
      if (active) setComparisonError(message(error));
    }).finally(() => {
      if (active) setComparisonLoading(false);
    });
    return () => { active = false; };
  }, [comparisonRequest, selectedId]);

  function move(offset: number) {
    const questions = list?.questions ?? [];
    const index = questions.findIndex((question) => question.id === selectedId);
    const next = questions[index + offset];
    if (next) setSelectedId(next.id);
  }

  async function save(next: boolean) {
    if (!selectedId || !verdict || !reviewer.trim() || saving) return;
    const questions = list?.questions ?? [];
    const index = questions.findIndex((question) => question.id === selectedId);
    const nextId = questions[index + 1]?.id;
    setSaving(true);
    setSaveMessage(null);
    setSaveError(null);
    try {
      await saveVerdict({
        question_id: selectedId,
        verdict,
        notes,
        accepted_extra_gold_ids: extraGold,
        rejected_gold_ids: rejectedGold,
        reviewer: reviewer.trim(),
      });
      setSaveMessage("Verdict saved. The original pilot labels were not changed.");
      setComparisonRequest(null);
      if (next && nextId) setSelectedId(nextId);
      setRevision((value) => value + 1);
    } catch (error: unknown) {
      setSaveError(message(error));
    } finally {
      setSaving(false);
    }
  }

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (tab !== "review") return;
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s") {
        event.preventDefault();
        void save(false);
      } else if (event.altKey && event.key === "ArrowRight") {
        event.preventDefault();
        move(1);
      } else if (event.altKey && event.key === "ArrowLeft") {
        event.preventDefault();
        move(-1);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  });

  function toggleVariant(variant: EvalVariant) {
    setVariants((current) => {
      if (current.includes(variant)) return current.filter((item) => item !== variant);
      return current.length < 3 ? [...current, variant] : current;
    });
  }

  function toggleExtra(id: string) {
    setExtraGold((current) => current.includes(id) ? current.filter((item) => item !== id) : [...current, id]);
  }

  function onCreated(question: EvalQuestion) {
    setReviewFilter("");
    setEmptyFilter("");
    setLanguageFilter("");
    setTypeFilter("");
    setFailing(false);
    setSelectedId(question.id);
    setRevision((value) => value + 1);
    setTab("review");
  }

  return (
    <main className="page eval-page">
      <header className="header"><p className="eyebrow">fin-agent</p><h1>Evaluation</h1></header>
      <p className="alert">Labels and metrics are provisional. In the earlier pilot, small covered the original full corpus while large covered 541 sampled texts; that comparison was invalid for model selection. Current vector coverage also differs by variant.</p>
      <nav className="sub-nav" aria-label="Evaluation sections">
        <button type="button" aria-current={tab === "review" ? "page" : undefined} onClick={() => setTab("review")}>Review</button>
        <button type="button" aria-current={tab === "new" ? "page" : undefined} onClick={() => setTab("new")}>New question</button>
        <button type="button" aria-current={tab === "metrics" ? "page" : undefined} onClick={() => setTab("metrics")}>Metrics</button>
      </nav>
      {tickerError && <div className="alert alert-error" role="alert">Companies unavailable: {tickerError}</div>}
      {tab === "new" && <NewEvalQuestion tickers={tickers} onCreated={onCreated} />}
      {tab === "metrics" && <EvalMetrics />}
      {tab === "review" && (
        <div className="eval-layout">
          <aside className="eval-sidebar">
            <h2>Questions</h2>
            <p>{list ? `${list.reviewed} reviewed / ${list.total}` : listError ? "Progress unavailable." : "Loading progress..."}</p>
            <div className="eval-filters">
              <label>Status
                <select value={reviewFilter} onChange={(event) => setReviewFilter(event.target.value)}>
                  <option value="">All</option><option value="unreviewed">Unreviewed</option><option value="reviewed">Reviewed</option>
                </select>
              </label>
              <label>Gold
                <select value={emptyFilter} onChange={(event) => setEmptyFilter(event.target.value)}>
                  <option value="">All</option><option value="empty">Empty gold</option><option value="present">Gold present</option>
                </select>
              </label>
              <label>Language <input value={languageFilter} onChange={(event) => setLanguageFilter(event.target.value)} placeholder="e.g. fr" /></label>
              <label>Type <input value={typeFilter} onChange={(event) => setTypeFilter(event.target.value)} placeholder="e.g. numeric_lookup" /></label>
              <label><input type="checkbox" checked={failing} onChange={(event) => setFailing(event.target.checked)} /> Failing at rank 1</label>
              {failing && <label>Variant
                <select value={filterVariant} onChange={(event) => setFilterVariant(event.target.value as EvalVariant)}>
                  {variantNames.map((name) => <option key={name}>{name}</option>)}
                </select>
              </label>}
            </div>
            {listLoading && <p className="state">Loading questions...</p>}
            {listError && <div className="alert alert-error" role="alert">{listError} <button type="button" onClick={() => setRevision((value) => value + 1)}>Retry</button></div>}
            {list && list.unavailable_for_filter.length > 0 && <p className="alert">Not evaluated (no cached vectors): {list.unavailable_for_filter.join(", ")}</p>}
            {!listLoading && list?.questions.length === 0 && <p className="state">No questions match these filters.</p>}
            <div className="question-list">
              {list?.questions.map((question) => (
                <button type="button" key={question.id} className={question.id === selectedId ? "selected" : ""} onClick={() => setSelectedId(question.id)}>
                  <strong>{question.id}</strong> <span className="badge">{question.reviewed ? "reviewed" : "unreviewed"}</span>
                  <span>{question.question}</span>
                  {!question.gold_chunk_ids.length && <span className="metadata">Empty gold</span>}
                </button>
              ))}
            </div>
          </aside>
          <section className="eval-detail">
            <div className="eval-actions">
              <button type="button" onClick={() => move(-1)}>Previous</button>
              <button type="button" onClick={() => move(1)}>Next</button>
              <span className="metadata">Alt+Left / Alt+Right; Ctrl+S to save</span>
            </div>
            {detailLoading && <p className="state">Loading question and gold passages...</p>}
            {detailError && <div className="alert alert-error" role="alert">{detailError}</div>}
            {detail && (
              <>
                <h2>{detail.question.id}: {detail.question.question}</h2>
                <p className="metadata">{detail.question.type} · {detail.question.language} · {detail.question.ticker} · {detail.question.doc_type ?? "All document types"} · As of {detail.question.as_of_date ?? "unrestricted"} (Europe/Paris)</p>
                {detail.question.gold_chunk_ids.length === 0 && <p className="alert">Empty-gold / abstention case: decide whether the corpus answers the question. You can optionally compare search results below. No abstention threshold is applied.</p>}
                {detail.missing_gold_ids.length > 0 && <p className="alert">Gold passage not found in the index: {detail.missing_gold_ids.join(", ")}</p>}
                <h3>Gold passages</h3>
                <p className="metadata">A gold ID may group several passages. Rejecting that ID rejects the entire group; add a specific passage separately if only that passage is valid.</p>
                {detail.gold.length === 0 && <p>No gold passages. Use passage search to investigate.</p>}
                {detail.gold.map((gold) => {
                  const original = detail.question.original_gold_ids.includes(gold.doc_id);
                  const rejected = original ? rejectedGold.includes(gold.doc_id) : !extraGold.includes(gold.doc_id);
                  return (
                    <article className="result-card" key={`${gold.doc_id}-${gold.chunk_id}`}>
                      <h4>{gold.title ?? gold.doc_id}</h4>
                      <PassageMetadata passage={gold} />
                      <div className="full-text scroll-text">{gold.text}</div>
                      <label className="checkbox-line">
                        <input type="checkbox" checked={rejected} onChange={() => {
                          if (original) setRejectedGold((current) => current.includes(gold.doc_id) ? current.filter((id) => id !== gold.doc_id) : [...current, gold.doc_id]);
                          else toggleExtra(gold.doc_id);
                        }} /> Not a valid answer
                      </label>
                      {original && gold.doc_id !== gold.chunk_id && (
                        <label className="checkbox-line">
                          <input type="checkbox" checked={extraGold.includes(gold.chunk_id)} disabled={!rejectedGold.includes(gold.doc_id) && !extraGold.includes(gold.chunk_id)} onChange={() => toggleExtra(gold.chunk_id)} />
                          {" "}Keep this individual passage as extra gold (reject the group first)
                        </label>
                      )}
                    </article>
                  );
                })}
                <GoldSearch key={detail.question.id} ticker={detail.question.ticker} docType={detail.question.doc_type} asOf={detail.question.as_of_date} tickers={tickers} selected={extraGold} excluded={detail.question.original_gold_ids} onChange={setExtraGold} />
                <h3>Optional: compare search methods</h3>
                <p className="metadata">Gold labels describe valid answers independently of search methods. Compare methods only if it helps your review.</p>
                <fieldset className="variant-picker">
                  <legend>Choose up to 3 methods</legend>
                  {variantNames.map((variant) => (
                    <label key={variant}>
                      <input type="checkbox" checked={variants.includes(variant)} disabled={!variants.includes(variant) && variants.length === 3} onChange={() => toggleVariant(variant)} /> {variant}
                    </label>
                  ))}
                </fieldset>
                <p className="metadata">Running dense/hybrid can create one paid query embedding per model if not cached. Corpus embeddings are never generated here.</p>
                <button type="button" disabled={!variants.length || comparisonLoading} onClick={() => setComparisonRequest({ questionId: selectedId, variants: [...variants] })}>
                  {comparisonLoading ? "Comparing..." : "Compare selected methods"}
                </button>
                {comparisonLoading && <p className="state">Loading comparison...</p>}
                {comparisonError && <div className="alert alert-error" role="alert">{comparisonError}</div>}
                <div className="variant-columns">
                  {comparison?.variants.map((variant) => (
                    <section key={variant.variant} className="variant-column">
                      <h3>{variant.variant}</h3>
                      <p className="metadata">
                        {variant.model_id ?? "BM25"} · {variant.filtered_chunks} filtered chunks
                        {variant.vectorized_chunks !== null && ` · ${variant.vectorized_chunks} with vectors`}
                      </p>
                      {variant.warnings.map((warning) => <p className="alert" key={warning}>{warning}</p>)}
                      {variant.available && variant.results.length === 0 && <p>No results.</p>}
                      {variant.results.map((result, index) => (
                        <ResultCard key={`${variant.variant}-${result.doc_id}`} result={result} rank={index + 1} selected={extraGold.includes(result.chunk_id)} original={detail.question.original_gold_ids.includes(result.chunk_id)} onToggle={() => toggleExtra(result.chunk_id)} />
                      ))}
                    </section>
                  ))}
                </div>
                <section className="eval-box verdict-bar">
                  <h3>Your verdict</h3>
                  <div className="eval-fields">
                    <label>Verdict
                      <select value={verdict} onChange={(event) => setVerdict(event.target.value as VerdictName | "")}>
                        <option value="">Choose a verdict</option>
                        {verdictNames.map((name) => <option key={name}>{name}</option>)}
                      </select>
                    </label>
                    <label>Reviewer
                      <input value={reviewer} onChange={(event) => setReviewer(event.target.value)} placeholder="Your name or ID" />
                    </label>
                    <label className="wide-field">Notes
                      <textarea value={notes} onChange={(event) => setNotes(event.target.value)} />
                    </label>
                  </div>
                  <div className="eval-actions">
                    <button className="search-button" type="button" disabled={saving || !verdict || !reviewer.trim()} onClick={() => void save(false)}>{saving ? "Saving..." : "Save"}</button>
                    <button type="button" disabled={saving || !verdict || !reviewer.trim()} onClick={() => void save(true)}>Save and next</button>
                  </div>
                  {saveMessage && <p role="status">{saveMessage}</p>}
                  {saveError && <div className="alert alert-error" role="alert">{saveError}</div>}
                </section>
              </>
            )}
          </section>
        </div>
      )}
    </main>
  );
}
