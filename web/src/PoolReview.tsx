import { useEffect, useRef, useState } from "react";
import {
  addManualPassage, buildPool, getNextPassage, getPoolProgress, saveJudgment, saveVerdict, search,
} from "./api/client";
import type {
  EvalVariant, JudgmentInput, NextPassage, PoolCoverage, PoolProgress, RelevanceLabel, SearchResult,
} from "./api/types";
import { commonLabels, evalLabels, useI18n } from "./i18n";

const methods: EvalVariant[] = ["bm25", "dense_small", "hybrid_small", "dense_large", "hybrid_large"];
const defaults: EvalVariant[] = ["bm25", "dense_small", "hybrid_small"];

function message(error: unknown): string {
  return error instanceof Error ? error.message : "The request failed.";
}

export default function PoolReview({ initialQuestionId = "" }: { initialQuestionId?: string }) {
  const { language: uiLanguage } = useI18n();
  const common = commonLabels[uiLanguage];
  const labels = evalLabels[uiLanguage];
  const [questions, setQuestions] = useState<PoolProgress[] | null>(null);
  const [selected, setSelected] = useState("");
  const [passage, setPassage] = useState<NextPassage | null>(null);
  const [variants, setVariants] = useState<EvalVariant[]>(defaults);
  const [depth, setDepth] = useState(10);
  const [reviewer, setReviewer] = useState("");
  const [notes, setNotes] = useState("");
  const [skipped, setSkipped] = useState<string[]>([]);
  const [last, setLast] = useState<JudgmentInput | null>(null);
  const [filter, setFilter] = useState(false);
  const [language, setLanguage] = useState("");
  const [type, setType] = useState("");
  const [coverage, setCoverage] = useState<Record<string, PoolCoverage> | null>(null);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [searchResults, setSearchResults] = useState<SearchResult[] | null>(null);
  const [flagNotes, setFlagNotes] = useState("");
  const [flagSaved, setFlagSaved] = useState(false);
  const poolSettings = useRef<HTMLDetailsElement>(null);

  async function refreshList(): Promise<PoolProgress[]> {
    const data = await getPoolProgress();
    setQuestions(data);
    return data;
  }

  useEffect(() => {
    let active = true;
    getPoolProgress().then((items) => {
      if (!active) return;
      setQuestions(items);
      setSelected((current) => current || items.find((item) => item.question.id === initialQuestionId)?.question.id || items[0]?.question.id || "");
    }).catch((problem: unknown) => { if (active) setError(message(problem)); });
    return () => { active = false; };
  }, [initialQuestionId]);

  useEffect(() => {
    let active = true;
    setPassage(null);
    setSkipped([]);
    setNotes("");
    setCoverage(null);
    setWarnings([]);
    setFlagNotes("");
    setFlagSaved(false);
    setSearchResults(null);
    const current = questions?.find((item) => item.question.id === selected);
    if (!selected || !current?.pool_id) return () => { active = false; };
    setLoading(true);
    getNextPassage(selected, []).then((result) => {
      if (active) setPassage(result);
    }).catch((problem: unknown) => { if (active) setError(message(problem)); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  // Pool creation and judgments refresh the current passage explicitly.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selected]);

  const current = questions?.find((item) => item.question.id === selected);

  async function loadNext(id: string, exclude: string[], autoAdvance = false) {
    const next = await getNextPassage(id, exclude);
    const items = await refreshList();
    if (autoAdvance && !next.passage && next.total > 0 && next.judged === next.total) {
      const start = items.findIndex((item) => item.question.id === id);
      const following = items.slice(start + 1).find((item) => !item.pool_id || item.judged < item.total);
      if (following) {
        setSelected(following.question.id);
        return;
      }
    }
    setPassage(next);
  }

  async function makePool() {
    if (!selected || !variants.length || depth < 1 || depth > 50) return;
    setLoading(true); setError(null);
    try {
      const pool = await buildPool(selected, variants, depth);
      setCoverage(pool.variants); setWarnings(pool.warnings); setSkipped([]);
      if (poolSettings.current) poolSettings.current.open = false;
      await loadNext(selected, []);
    } catch (problem: unknown) { setError(message(problem)); }
    finally { setLoading(false); }
  }

  async function judge(label: RelevanceLabel) {
    if (!passage?.passage || !passage.content_hash || !passage.source || !reviewer.trim() || loading) return;
    const input: JudgmentInput = {
      question_id: selected, content_hash: passage.content_hash, chunk_id: passage.passage.chunk_id,
      source: passage.source, label, reviewer: reviewer.trim(), notes,
    };
    setLoading(true); setError(null);
    try {
      await saveJudgment(input);
      setLast(input); setNotes("");
      await loadNext(selected, skipped, true);
    } catch (problem: unknown) { setError(message(problem)); }
    finally { setLoading(false); }
  }

  async function undo() {
    if (!last || loading) return;
    setLoading(true); setError(null);
    try {
      await saveJudgment({ ...last, label: null, notes: "Undo last judgment" });
      setLast(null);
      if (selected !== last.question_id) {
        await refreshList(); setSelected(last.question_id);
      } else {
        setSkipped([]); await loadNext(selected, []);
      }
    } catch (problem: unknown) { setError(message(problem)); }
    finally { setLoading(false); }
  }

  useEffect(() => {
    function shortcuts(event: KeyboardEvent) {
      if (event.ctrlKey || event.metaKey || event.altKey || event.repeat) return;
      const target = event.target;
      if (target instanceof HTMLElement && (["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName) || target.isContentEditable)) return;
      const labels: RelevanceLabel[] = ["yes", "partial", "no", "wrong_scope"];
      const label = labels[Number(event.key) - 1];
      if (label) { event.preventDefault(); void judge(label); }
    }
    window.addEventListener("keydown", shortcuts);
    return () => window.removeEventListener("keydown", shortcuts);
  });

  async function skip() {
    if (!passage?.content_hash) return;
    const nextSkipped = [...skipped, passage.content_hash];
    setLoading(true); setError(null);
    try { setSkipped(nextSkipped); await loadNext(selected, nextSkipped); }
    catch (problem: unknown) { setError(message(problem)); }
    finally { setLoading(false); }
  }

  async function findMore() {
    if (!current || !query.trim()) return;
    setLoading(true); setError(null); setSearchResults(null);
    try {
      const result = await search({
        query: query.trim(), ticker: current.question.ticker,
        docType: current.question.doc_type ?? undefined,
        asOf: current.question.as_of_date ?? undefined, mode: "bm25", k: 10,
      });
      setSearchResults(result.results);
    } catch (problem: unknown) { setError(message(problem)); }
    finally { setLoading(false); }
  }

  async function add(chunkId: string) {
    setLoading(true); setError(null);
    try {
      const pool = await addManualPassage(selected, chunkId);
      setCoverage(pool.variants); setWarnings(pool.warnings); setSkipped([]);
      await loadNext(selected, []);
    } catch (problem: unknown) { setError(message(problem)); }
    finally { setLoading(false); }
  }

  async function flagQuestion() {
    if (!selected || !reviewer.trim()) return;
    setLoading(true); setError(null); setFlagSaved(false);
    try {
      await saveVerdict({
        question_id: selected, verdict: "question unclear", notes: flagNotes,
        accepted_extra_gold_ids: [], rejected_gold_ids: [], reviewer: reviewer.trim(),
      });
      setFlagSaved(true);
    } catch (problem: unknown) { setError(message(problem)); }
    finally { setLoading(false); }
  }

  const visible = questions?.filter((item) =>
    (!filter || !item.pool_id || item.judged < item.total)
    && (!language.trim() || item.question.language === language.trim())
    && (!type.trim() || item.question.type === type.trim()));

  return (
    <div className="eval-layout">
      <aside className="eval-sidebar">
        <h2>{language === "fr" ? "Questions" : "Questions"}</h2>
        <label><input type="checkbox" checked={filter} onChange={(e) => setFilter(e.target.checked)} /> {uiLanguage === "fr" ? "Non évaluées" : "Unjudged"}</label>
        <label>{uiLanguage === "fr" ? "Langue" : "Language"} <input value={language} onChange={(e) => setLanguage(e.target.value)} placeholder="fr" /></label>
        <label>{uiLanguage === "fr" ? "Type" : "Type"} <input value={type} onChange={(e) => setType(e.target.value)} /></label>
        {!questions && !error && <p>{common.loading}</p>}
        {visible?.length === 0 && <p>{uiLanguage === "fr" ? "Aucune question correspondante." : "No matching questions."}</p>}
        <div className="question-list">
          {visible?.map((item) => (
            <button type="button" key={item.question.id} className={selected === item.question.id ? "selected" : ""}
              onClick={() => { setSelected(item.question.id); setError(null); }}>
              <strong>{item.question.id}</strong><span>{item.judged} / {item.total} judged{!item.pool_id && " · no pool"}</span>
              <span>{item.question.question}</span>
            </button>
          ))}
        </div>
      </aside>
      <section className="eval-detail">
        {error && <div className="alert alert-error" role="alert">{error}</div>}
        {current && <>
          <h2>{current.question.question}</h2>
          <p className="metadata">{current.question.id} · {current.question.ticker} · {current.question.language} · {current.question.type} · As of {current.question.as_of_date ?? "unrestricted"} (Europe/Paris)</p>
          <details className="eval-box" ref={poolSettings}>
            <summary>{uiLanguage === "fr" ? "Construire ou compléter le groupe" : "Build or extend pool"}</summary>
            <p>{uiLanguage === "fr" ? "Seuls les vecteurs de requête et du corpus déjà en cache sont utilisés. Les méthodes manquantes sont signalées ; aucun appel payant." : "Only cached query and corpus vectors are used. Missing methods are reported; no paid calls are made."}</p>
            {methods.map((method) => <label key={method} className="checkbox-line">
              <input type="checkbox" checked={variants.includes(method)} onChange={() => setVariants((items) =>
                items.includes(method) ? items.filter((item) => item !== method) : [...items, method])} /> {method}
            </label>)}
            <label>{labels.poolDepth} <input type="number" min={1} max={50} value={depth} onChange={(e) => setDepth(Number(e.target.value))} /></label>
            <button type="button" disabled={loading || !variants.length || depth < 1 || depth > 50 || !Number.isInteger(depth)} onClick={() => void makePool()}>{labels.buildPool}</button>
            {coverage && Object.entries(coverage).map(([name, value]) => <p key={name}>
              {name}: {value.available ? "available" : "unavailable"} · {value.filtered_chunks} filtered passages
              {value.vectorized_chunks !== null && ` · ${value.vectorized_chunks} with vectors`} · depth {value.depth}
              {value.warnings.map((warning) => <span key={warning}> · {warning}</span>)}
            </p>)}
            {warnings.map((warning) => <p className="alert" key={warning}>{warning}</p>)}
          </details>
          {coverage && (warnings.length > 0 || Object.values(coverage).some((item) => !item.available || item.warnings.length > 0)) &&
            <p className="alert">{uiLanguage === "fr" ? "Certaines sources du groupe sont manquantes ou partiellement couvertes. Ouvrez les paramètres du groupe pour les détails." : "Some pool sources are missing or have partial coverage. Open the pool settings for details."}</p>}
          <label>{common.reviewer} <input value={reviewer} onChange={(e) => setReviewer(e.target.value)} /></label>
          <details className="eval-box">
            <summary>{uiLanguage === "fr" ? "Signaler cette question comme peu claire" : "Flag this question as unclear"}</summary>
            <label>{labels.questionNotes} <textarea value={flagNotes} onChange={(e) => setFlagNotes(e.target.value)} /></label>
            <button type="button" disabled={loading || !reviewer.trim()} onClick={() => void flagQuestion()}>{labels.saveFlag}</button>
            {flagSaved && <p role="status">Question flag saved.</p>}
          </details>
          {loading && <p className="state">{common.loading}</p>}
          {!current.pool_id && <p>Build a pool to begin judging.</p>}
          {passage && <>
            <p>{passage.judged} / {passage.total} judged</p>
            <progress max={passage.total || 1} value={passage.judged} />
            {!passage.passage && <p>{passage.judged === passage.total ? (uiLanguage === "fr" ? "Tous les passages du groupe ont été évalués." : "All pooled passages judged.") : (uiLanguage === "fr" ? "Tous les passages restants ont été ignorés." : "All remaining passages were skipped.")}</p>}
            {!passage.passage && skipped.length > 0 && <button type="button" onClick={() => { setSkipped([]); void loadNext(selected, []); }}>{uiLanguage === "fr" ? "Afficher les passages ignorés" : "Show skipped passages"}</button>}
            {passage.passage && <article className="result-card">
              <h3>{passage.passage.title ?? "Passage"}</h3>
              <p className="metadata">{passage.passage.ticker} · {passage.passage.doc_type} · {passage.passage.published_at ? new Date(passage.passage.published_at).toLocaleDateString(uiLanguage === "fr" ? "fr-FR" : "en-US") : common.dateUnavailable} · {passage.passage.page_number ? `${common.page} ${passage.passage.page_number}` : passage.passage.section ?? common.noPage} · {passage.passage.language}</p>
              <p className="source-url">{common.source}: {passage.passage.source_url || common.unavailable}</p>
              {passage.passage.source_link && <a className="source-link" href={passage.passage.source_link} target="_blank" rel="noreferrer">{uiLanguage === "fr" ? "Ouvrir le document source" : "Open full source document"}</a>}
              {passage.passage.also_in.length > 0 && <p className="metadata">Also in: {passage.passage.also_in.map((alias) => `${alias.filing_id} (${alias.source_url})`).join(", ")}</p>}
              <div className="full-text scroll-text">{passage.passage.text}</div>
              <p>{uiLanguage === "fr" ? "Oui : contient la réponse. Partiel : une partie de la réponse ou un passage voisin est nécessaire. Non : ne répond pas. Mauvais périmètre : bon sujet, mais mauvaise entreprise, période ou document." : "Yes: contains the answer. Partial: part of the answer or needs a neighbouring passage. No: does not answer. Wrong scope: right topic, wrong company, period or document."}</p>
              <label>{common.notes} <textarea value={notes} onChange={(e) => setNotes(e.target.value)} /></label>
              <div className="actions">
                {(["yes", "partial", "no", "wrong_scope"] as RelevanceLabel[]).map((label, index) =>
                  <button type="button" key={label} disabled={loading || !reviewer.trim()} onClick={() => void judge(label)}>{index + 1}. {label === "wrong_scope" ? labels.wrongScope : label === "yes" ? labels.yes : label === "partial" ? labels.partial : labels.no}</button>)}
                <button type="button" disabled={loading} onClick={() => void skip()}>{common.skip}</button>
              </div>
            </article>}
          </>}
          <button type="button" disabled={!last || loading} onClick={() => void undo()}>{common.undo}</button>
          <details className="eval-box">
            <summary>{common.searchMore}</summary>
            <p>{uiLanguage === "fr" ? "La recherche utilise l'entreprise, le type de document et la date limite de cette question." : "Search uses this question's company, document type and date cutoff."}</p>
            <label>{common.searchTerms} <input value={query} onChange={(e) => setQuery(e.target.value)} /></label>
            <button type="button" disabled={loading || !query.trim() || !current.pool_id} onClick={() => void findMore()}>{common.findPassages}</button>
            {searchResults?.length === 0 && <p>{common.noPassagesFound}</p>}
            {searchResults?.map((result) => <div className="passage-choice" key={result.chunk_id}>
              <p className="metadata">{result.ticker} · {result.doc_type} · {result.language} · {result.page_number ? `Page ${result.page_number}` : result.section ?? "No page"}</p>
              <p>{result.snippet}</p>
              {result.source_link && <a href={result.source_link} target="_blank" rel="noreferrer">{uiLanguage === "fr" ? "Ouvrir le document source complet" : "Open full source document"}</a>}
              <button type="button" disabled={loading} onClick={() => void add(result.chunk_id)}>{common.addToPool}</button>
            </div>)}
          </details>
        </>}
      </section>
    </div>
  );
}
