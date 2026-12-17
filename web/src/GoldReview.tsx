import { useEffect, useState } from "react";
import {
  getEvalQuestions,
  getEvalQuestion,
  generateGoldCandidates,
  saveGoldCandidateReview,
} from "./api/client";
import type {
  EvalQuestion,
  EvalQuestionDetail,
  GoldCandidate,
  GoldCandidateStatus,
  GoldCandidatesResponse,
} from "./api/types";
import { commonLabels, useI18n } from "./i18n";

function formatDocumentDate(value: string | null, language: "en" | "fr"): string {
  if (!value) return language === "fr" ? "Date indisponible" : "Date unavailable";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return language === "fr" ? "Date indisponible" : "Date unavailable";
  }
  return new Intl.DateTimeFormat(language === "fr" ? "fr-FR" : "en-US", {
    timeZone: "Europe/Paris",
    day: "numeric",
    month: "short",
    year: "numeric",
  }).format(date);
}

export default function GoldReview() {
  const { language } = useI18n();
  const common = commonLabels[language];
  const [questions, setQuestions] = useState<EvalQuestion[]>([]);
  const [selected, setSelected] = useState("");
  const [detail, setDetail] = useState<EvalQuestionDetail | null>(null);
  const [reviewer, setReviewer] = useState("");
  const [notes, setNotes] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [candidates, setCandidates] = useState<GoldCandidate[]>([]);
  const [candidateWarnings, setCandidateWarnings] = useState<string[]>([]);
  const [corpusInfo, setCorpusInfo] = useState<Omit<GoldCandidatesResponse, "candidates" | "warnings"> | null>(null);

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
    setCandidates([]);
    setCandidateWarnings([]);
    setCorpusInfo(null);
    getEvalQuestion(selected, []).then((response) => {
      if (active) {
        setDetail(response);
      }
    }).catch((problem: unknown) => {
      if (active) setError(problem instanceof Error ? problem.message : "Unable to load Gold passages.");
    }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [selected]);

  async function generateCandidates() {
    if (!detail) return;
    setLoading(true);
    setError(null);
    setCandidateWarnings([]);
    try {
      const response = await generateGoldCandidates(detail.question.id);
      setCandidates(response.candidates);
      setCandidateWarnings(response.warnings);
      setCorpusInfo({
        corpus_chunk_count: response.corpus_chunk_count,
        corpus_filing_count: response.corpus_filing_count,
        corpus_news_count: response.corpus_news_count,
        start_year: response.start_year,
        end_year: response.end_year,
        expected_period: response.expected_period,
      });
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
    } catch (problem: unknown) {
      setError(problem instanceof Error ? problem.message : "Unable to save candidate review.");
    } finally {
      setLoading(false);
    }
  }

  const unresolvedCandidates = candidates.filter((candidate) => candidate.status === null);
  const reviewedCandidates = candidates.filter((candidate) => candidate.status !== null);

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

          <h3>{language === "fr" ? "Passages proposés" : "Proposed passages"}</h3>
          <button type="button" disabled={loading} onClick={() => void generateCandidates()}>
            {language === "fr" ? "Générer avec BM25, dense et hybride" : "Generate with BM25, dense and hybrid"}
          </button>
          <p className="metadata">
            {language === "fr"
              ? "La génération peut utiliser les vecteurs en cache et l'API OpenAI si configurée."
              : "Generation may use cached vectors and the OpenAI API if configured."}
          </p>
          {corpusInfo && (
            <p className="metadata">
              {language === "fr" ? "Corpus partagé" : "Shared corpus"}:
              {" "}{corpusInfo.corpus_chunk_count} passages,
              {" "}{corpusInfo.corpus_filing_count} filing chunks,
              {" "}{corpusInfo.corpus_news_count} news chunks,
              {" "}{corpusInfo.start_year}–{corpusInfo.end_year}
              {corpusInfo.expected_period
                ? ` · ${language === "fr" ? "période attendue" : "expected period"}: ${corpusInfo.expected_period}`
                : ""}
            </p>
          )}
          {candidateWarnings.map((warning) => <p className="alert" key={warning}>{warning}</p>)}
          {unresolvedCandidates.map((candidate) => (
            <article className="result-card" key={candidate.chunk_id}>
              <h4>{candidate.passage.title ?? (language === "fr" ? "Titre du document indisponible" : "Document title unavailable")}</h4>
              <p className="metadata">
                {language === "fr" ? "Publié" : "Published"}: {formatDocumentDate(candidate.passage.published_at, language)}
                {" · "}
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
          {!loading && unresolvedCandidates.length === 0 && (
            <p className="state">{language === "fr" ? "Aucun passage proposé généré." : "No proposed passages generated."}</p>
          )}

          {reviewedCandidates.length > 0 && <>
            <h3>{language === "fr" ? "Passages déjà évalués" : "Reviewed passages"}</h3>
            {reviewedCandidates.map((candidate) => (
              <article className="result-card" key={candidate.chunk_id}>
                <h4>{candidate.passage.title ?? (language === "fr" ? "Titre du document indisponible" : "Document title unavailable")}</h4>
                <p className="metadata">
                  {language === "fr" ? "Publié" : "Published"}: {formatDocumentDate(candidate.passage.published_at, language)}
                  {" · "}
                  {candidate.passage.doc_id} · {candidate.passage.ticker} · {candidate.passage.doc_type} ·
                  {candidate.passage.page_number ? ` ${common.page} ${candidate.passage.page_number}` : ` ${candidate.passage.section ?? common.noPage}`}
                </p>
                <p className="metadata">
                  {language === "fr" ? "Décision : " : "Decision: "}
                  {candidate.status === "accepted"
                    ? (language === "fr" ? "accepté" : "accepted")
                    : candidate.status === "rejected"
                      ? (language === "fr" ? "rejeté" : "rejected")
                      : (language === "fr" ? "incertain" : "unclear")}
                </p>
                {candidate.passage.source_link && (
                  <a className="source-link" href={candidate.passage.source_link} target="_blank" rel="noreferrer">
                    {language === "fr" ? "Ouvrir le document source" : "Open full source document"}
                  </a>
                )}
                <div className="full-text scroll-text">{candidate.passage.text}</div>
              </article>
            ))}
          </>}
        </>}
      </div>
    </section>
  );
}
