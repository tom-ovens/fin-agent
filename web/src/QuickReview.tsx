import { useEffect, useState } from "react";
import { createQuickReview, getQuickReview, saveJudgment } from "./api/client";
import type { JudgmentInput, QuickReviewNext, RelevanceLabel } from "./api/types";

function message(error: unknown): string {
  return error instanceof Error ? error.message : "The request failed.";
}

export default function QuickReview() {
  const [current, setCurrent] = useState<QuickReviewNext | null>(null);
  const [ready, setReady] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [reviewer, setReviewer] = useState("");
  const [notes, setNotes] = useState("");
  const [skipped, setSkipped] = useState<string[]>([]);
  const [last, setLast] = useState<JudgmentInput | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    getQuickReview([]).then((result) => {
      if (active) { setCurrent(result); setReady(true); }
    }).catch((problem: unknown) => { if (active) setError(message(problem)); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, []);

  async function create() {
    setLoading(true); setError(null);
    try { await createQuickReview(); setCurrent(await getQuickReview([])); setReady(true); }
    catch (problem: unknown) { setError(message(problem)); }
    finally { setLoading(false); }
  }

  async function judge(label: RelevanceLabel) {
    if (!current?.question || !current.content_hash || !current.passage || !current.source || !reviewer.trim() || loading) return;
    const input: JudgmentInput = {
      question_id: current.question.id, content_hash: current.content_hash,
      chunk_id: current.passage.chunk_id, source: current.source, label,
      reviewer: reviewer.trim(), notes,
    };
    setLoading(true); setError(null);
    try {
      await saveJudgment(input);
      setLast(input); setNotes(""); setCurrent(null);
      setCurrent(await getQuickReview(skipped));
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
    if (!current?.skip_token) return;
    const next = [...skipped, current.skip_token];
    setLoading(true); setError(null);
    try { setCurrent(await getQuickReview(next)); setSkipped(next); setNotes(""); }
    catch (problem: unknown) { setError(message(problem)); }
    finally { setLoading(false); }
  }

  async function undo() {
    if (!last || loading) return;
    setLoading(true); setError(null);
    try {
      await saveJudgment({ ...last, label: null, notes: "Undo last judgment" });
      setLast(null); setSkipped([]); setNotes(""); setCurrent(null); setCurrent(await getQuickReview([]));
    } catch (problem: unknown) { setError(message(problem)); }
    finally { setLoading(false); }
  }

  async function showSkipped() {
    setLoading(true); setError(null);
    try { setCurrent(await getQuickReview([])); setSkipped([]); setReady(true); }
    catch (problem: unknown) { setError(message(problem)); }
    finally { setLoading(false); }
  }

  return <section className="eval-detail">
    <h2>15-minute review</h2>
    <p className="alert">A fixed sample of up to 60 additional passages across question types, estimated at 15 seconds each. It may take longer, especially when checking sources. The other passages remain unjudged; the full review is still available.</p>
    <p>These are blind suggestions, not a representative benchmark. Metrics remain provisional and do not establish a model winner.</p>
    {error && <div className="alert alert-error" role="alert">{error} <button type="button" onClick={() => void showSkipped()}>Retry</button></div>}
    {loading && <p className="state">Loading...</p>}
    {ready && !current && !error && !loading && <button type="button" onClick={() => void create()}>Prepare short review</button>}
    {current && <>
      <p>{current.judged} / {current.total} short-review passages judged</p>
      <progress value={current.judged} max={current.total || 1} />
      <label>Reviewer <input value={reviewer} onChange={(event) => setReviewer(event.target.value)} /></label>
      {!current.passage && <p>{current.judged === current.total ? "Short review complete." : "All remaining passages were skipped."}</p>}
      {!current.passage && skipped.length > 0 && <button type="button" disabled={loading} onClick={() => void showSkipped()}>Show skipped passages</button>}
      {current.question && current.passage && <article className="result-card">
        <h3>{current.question.question}</h3>
        <p className="metadata">{current.question.id} · {current.question.ticker} · {current.question.type} · {current.question.language} · As of {current.question.as_of_date ?? "unrestricted"} (Europe/Paris)</p>
        <h4>{current.passage.title ?? "Passage"}</h4>
        <p className="metadata">{current.passage.ticker} · {current.passage.doc_type} · {current.passage.published_at ? new Date(current.passage.published_at).toLocaleDateString() : "Date unavailable"} · {current.passage.page_number ? `Page ${current.passage.page_number}` : current.passage.section ?? "No page"} · {current.passage.language}</p>
        <p className="source-url">Source: {current.passage.source_url || "Unavailable"}</p>
        {current.passage.source_link && <a className="source-link" href={current.passage.source_link} target="_blank" rel="noreferrer">Open full source document</a>}
        {current.passage.also_in.length > 0 && <p className="metadata">Also in: {current.passage.also_in.map((alias) => `${alias.filing_id} (${alias.source_url})`).join(", ")}</p>}
        <div className="full-text scroll-text">{current.passage.text}</div>
        <p>Yes: contains the answer. Partial: part of the answer or needs a neighbouring passage. No: does not answer. Wrong scope: right topic, wrong company, period or document.</p>
        <label>Notes (saved with a judgment; not saved when skipped) <textarea value={notes} onChange={(event) => setNotes(event.target.value)} /></label>
        <div className="actions">
          {(["yes", "partial", "no", "wrong_scope"] as RelevanceLabel[]).map((label, index) =>
            <button type="button" key={label} disabled={loading || !reviewer.trim()} onClick={() => void judge(label)}>{index + 1}. {label === "wrong_scope" ? "Wrong scope" : label.charAt(0).toUpperCase() + label.slice(1)}</button>)}
          <button type="button" disabled={loading} onClick={() => void skip()}>Skip</button>
        </div>
      </article>}
      <button type="button" disabled={!last || loading} onClick={() => void undo()}>Undo last</button>
    </>}
  </section>;
}
