import { useEffect, useState } from "react";
import {
  getEvalQuestions,
  getEvalQuestion,
  saveVerdict,
  generateGoldCandidates,
  saveGoldCandidateReview,
  search,
} from "./api/client";
import type {
  EvalQuestion,
  EvalQuestionDetail,
  SearchResult,
  VerdictName,
  GoldCandidate,
  GoldCandidateStatus,
} from "./api/types";
import { commonLabels, useI18n } from "./i18n";

export default function GoldReview() {
  const { language } = useI18n();
  const common = commonLabels[language];
  const [questions, setQuestions] = useState<EvalQuestion[]>([]);
  const [selected, setSelected] = useState("");
  const [detail, setDetail] = useState<EvalQuestionDetail | null>(null);
  const [reviewer, setReviewer] = useState("");
  const [notes, setNotes] = useState("");
  const [rejected, setRejected] = useState<string[]>([]);
  const [accepted, setAccepted] = useState<string[]>([]);
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SearchResult[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [candidates, setCandidates] = useState<GoldCandidate[]>([]);
  const [candidateWarnings, setCandidateWarnings] = useState<string[]>([]);

  async function refreshQuestions() {
    const response = await getEvalQuestions({});
    setQuestions(response.questions);
  }

  useEffect(() => {
    let active = true;
    getEvalQuestions({}).then((response) => {
      if (!active) return;
      setQuestions(response.questions);
      setSelected((current) => current || response.questions[0]?.id || "");
    }).catch((problem: unknown) => {
      if (active) setError(problem instanceof Error ? problem.message : "Unable to load questions.");
    });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (!selected) return;
    let active = true;
    setLoading(true);
    setError(null);
    setSaved(false);
    setRejected([]);
    setAccepted([]);
    setResults([]);
    setCandidates([]);
    setCandidateWarnings([]);
    getEvalQuestion(selected, []).then((response) => {
      if (active) {
        setDetail(response);
        setQuery(response.question.question);
      }
    }).catch((problem: unknown) => {
      if (active) setError(problem instanceof Error ? problem.message : "Unable to load Gold passages.");
    }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [selected]);

  async function findPassages() {
    if (!detail || !query.trim()) return;
    setLoading(true);
    setError(null);
    try {
      const response = await search({
        query: query.trim(),
        ticker: detail.question.ticker,
        docType: detail.question.doc_type ?? undefined,
        asOf: detail.question.as_of_date ?? undefined,
        mode: "bm25",
        k: 10,
      });
      setResults(response.results);
    } catch (problem: unknown) {
      setError(problem instanceof Error ? problem.message : "Passage search failed.");
    } finally {
      setLoading(false);
    }
  }

  async function generateCandidates() {
    if (!detail) return;
    setLoading(true);
    setError(null);
    setCandidateWarnings([]);
    try {
      const response = await generateGoldCandidates(detail.question.id);
      setCandidates(response.candidates);
      setCandidateWarnings(response.warnings);
    } catch (problem: unknown) {
      setError(problem instanceof Error ? problem.message : "Candidate generation failed.");
    } finally {
      setLoading(false);
    }
  }

  async function reviewCandidate(
    candidate: GoldCandidate,
    status: GoldCandidateStatus,
  ) {
    if (!detail || !reviewer.trim()) return;
    setLoading(true);
    setError(null);
    try {
      await saveGoldCandidateReview({
        question_id: detail.question.id,
        chunk_id: candidate.chunk_id,
        status,
        notes,
        reviewer: reviewer.trim(),
      });
      setCandidates((items) => items.map((item) =>
        item.chunk_id === candidate.chunk_id ? { ...item, status } : item));
      setNotes("");
      await refreshQuestions();
      const updated = await getEvalQuestion(detail.question.id, []);
      setDetail(updated);
    } catch (problem: unknown) {
      setError(problem instanceof Error ? problem.message : "Unable to save candidate review.");
    } finally {
      setLoading(false);
    }
  }

  async function save(verdict: VerdictName) {
    if (!detail || !reviewer.trim()) return;
    setLoading(true);
    setError(null);
    setSaved(false);
    try {
      await saveVerdict({
        question_id: detail.question.id,
        verdict,
        notes,
        accepted_extra_gold_ids: accepted,
        rejected_gold_ids: rejected,
        reviewer: reviewer.trim(),
      });
      setSaved(true);
      setNotes("");
      await refreshQuestions();
    } catch (problem: unknown) {
      setError(problem instanceof Error ? problem.message : "Unable to save verdict.");
    } finally {
      setLoading(false);
    }
  }

  function toggle(items: string[], setItems: (ids: string[]) => void, id: string) {
    setItems(items.includes(id) ? items.filter((item) => item !== id) : [...items, id]);
  }

  const current = questions.find((question) => question.id === selected);

  return (
    <section className="eval-layout">
      <aside className="eval-sidebar">
        <h2>{language === "fr" ? "Questions Gold" : "Gold questions"}</h2>
        {questions.map((question) => (
          <button
            type="button"
            key={question.id}
            className={selected === question.id ? "selected" : ""}
            onClick={() => setSelected(question.id)}
          >
            <strong>{question.id}</strong>
            <span>{question.reviewed ? (language === "fr" ? "révisée" : "reviewed") : (language === "fr" ? "à réviser" : "unreviewed")}</span>
            <span>{question.question}</span>
          </button>
        ))}
      </aside>
      <div className="eval-detail">
        {error && <div className="alert alert-error" role="alert">{error}</div>}
        {loading && <p className="state">{common.loading}</p>}
        {detail && current && <>
          <h2>{detail.question.question}</h2>
          <p className="metadata">
            {detail.question.id} · {detail.question.ticker} · {detail.question.language} ·
            {detail.question.type} · As of {detail.question.as_of_date ?? "unrestricted"} (Europe/Paris)
          </p>
          <label>{common.reviewer} <input value={reviewer} onChange={(event) => setReviewer(event.target.value)} /></label>
          <label>{common.notes} <textarea value={notes} onChange={(event) => setNotes(event.target.value)} /></label>

          <h3>{language === "fr" ? "Passages Gold actuels" : "Current Gold passages"}</h3>
          {detail.gold.map((passage) => (
            <article className="result-card" key={passage.chunk_id}>
              <p className="metadata">
                {passage.doc_id} · {passage.ticker} · {passage.doc_type} ·
                {passage.page_number ? ` ${common.page} ${passage.page_number}` : ` ${passage.section ?? common.noPage}`}
              </p>
              {passage.source_link && (
                <a className="source-link" href={passage.source_link} target="_blank" rel="noreferrer">
                  {language === "fr" ? "Ouvrir le document source" : "Open full source document"}
                </a>
              )}
              <div className="full-text scroll-text">{passage.text}</div>
              <label>
                <input
                  type="checkbox"
                  checked={rejected.includes(passage.doc_id)}
                  onChange={() => toggle(rejected, setRejected, passage.doc_id)}
                />
                {language === "fr" ? " Rejeter ce Gold" : " Reject this Gold"}
              </label>
            </article>
          ))}
          {detail.missing_gold_ids.length > 0 && (
            <p className="alert">
              {language === "fr" ? "Gold introuvable : " : "Missing Gold: "}
              {detail.missing_gold_ids.join(", ")}
            </p>
          )}

          <h3>{language === "fr" ? "Passages proposés" : "Proposed passages"}</h3>
          <button type="button" disabled={loading} onClick={() => void generateCandidates()}>
            {language === "fr" ? "Générer avec BM25, dense et hybride" : "Generate with BM25, dense and hybrid"}
          </button>
          <p className="metadata">
            {language === "fr"
              ? "La génération peut utiliser les vecteurs en cache et l'API OpenAI si configurée."
              : "Generation may use cached vectors and the OpenAI API if configured."}
          </p>
          {candidateWarnings.map((warning) => <p className="alert" key={warning}>{warning}</p>)}
          {candidates.map((candidate) => (
            <article className="result-card" key={candidate.chunk_id}>
              <p className="metadata">
                {candidate.passage.doc_id} · {candidate.passage.ticker} · {candidate.passage.doc_type} ·
                {candidate.passage.page_number ? ` ${common.page} ${candidate.passage.page_number}` : ` ${candidate.passage.section ?? common.noPage}`}
              </p>
              <p className="metadata">
                {Object.entries(candidate.ranks).map(([variant, rank]) => `${variant} rank ${rank}`).join(" · ") ||
                  (language === "fr" ? "Sans rang disponible" : "No rank available")}
              </p>
              {candidate.passage.source_link && (
                <a className="source-link" href={candidate.passage.source_link} target="_blank" rel="noreferrer">
                  {language === "fr" ? "Ouvrir le document source" : "Open full source document"}
                </a>
              )}
              <div className="full-text scroll-text">{candidate.passage.text}</div>
              {candidate.status && (
                <p className="metadata">
                  {language === "fr" ? "Statut : " : "Status: "}
                  {candidate.status}
                </p>
              )}
              <div className="actions">
                <button type="button" disabled={loading || !reviewer.trim()} onClick={() => void reviewCandidate(candidate, "accepted")}>
                  {language === "fr" ? "Valider" : "Accept"}
                </button>
                <button type="button" disabled={loading || !reviewer.trim()} onClick={() => void reviewCandidate(candidate, "rejected")}>
                  {language === "fr" ? "Rejeter" : "Reject"}
                </button>
                <button type="button" disabled={loading || !reviewer.trim()} onClick={() => void reviewCandidate(candidate, "unclear")}>
                  {language === "fr" ? "Incertain" : "Unclear"}
                </button>
              </div>
            </article>
          ))}
          {!loading && candidates.length === 0 && (
            <p className="state">{language === "fr" ? "Aucun passage proposé généré." : "No proposed passages generated."}</p>
          )}

          <details className="eval-box">
            <summary>{language === "fr" ? "Ajouter un autre passage Gold valide" : "Add another valid Gold passage"}</summary>
            <label>{common.searchTerms} <input value={query} onChange={(event) => setQuery(event.target.value)} /></label>
            <button type="button" disabled={loading || !query.trim()} onClick={() => void findPassages()}>
              {common.findPassages}
            </button>
            {results.map((result) => (
              <div className="passage-choice" key={result.chunk_id}>
                <label>
                  <input
                    type="checkbox"
                    checked={accepted.includes(result.chunk_id)}
                    onChange={() => toggle(accepted, setAccepted, result.chunk_id)}
                  />
                  {" "}{result.chunk_id}
                </label>
                <p className="metadata">{result.doc_id} · {result.page_number ? `${common.page} ${result.page_number}` : result.section ?? common.noPage}</p>
                <p>{result.snippet}</p>
                {result.source_link && <a href={result.source_link} target="_blank" rel="noreferrer">
                  {language === "fr" ? "Ouvrir le document source" : "Open full source document"}
                </a>}
              </div>
            ))}
          </details>

          <div className="actions">
            <button type="button" disabled={loading || !reviewer.trim() || rejected.length > 0 || accepted.length > 0} onClick={() => void save("gold OK")}>
              {language === "fr" ? "Gold valide" : "Gold OK"}
            </button>
            <button type="button" disabled={loading || !reviewer.trim() || rejected.length === 0} onClick={() => void save("gold wrong")}>
              {language === "fr" ? "Gold incorrect" : "Gold wrong"}
            </button>
            <button type="button" disabled={loading || !reviewer.trim() || accepted.length === 0} onClick={() => void save("other passage also valid")}>
              {language === "fr" ? "Ajouter un passage équivalent" : "Other passage also valid"}
            </button>
          </div>
          {saved && <p role="status">{language === "fr" ? "Verdict enregistré." : "Verdict saved."}</p>}
        </>}
      </div>
    </section>
  );
}
