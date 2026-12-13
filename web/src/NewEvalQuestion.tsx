import { useState } from "react";
import { createEvalQuestion } from "./api/client";
import type { EvalQuestion, TickerSummary } from "./api/types";
import GoldSearch from "./GoldSearch";

interface Props {
  tickers: TickerSummary[];
  onCreated: (question: EvalQuestion) => void;
}

export default function NewEvalQuestion({ tickers, onCreated }: Props) {
  const [text, setText] = useState("");
  const [ticker, setTicker] = useState("");
  const [docType, setDocType] = useState("");
  const [asOf, setAsOf] = useState("");
  const [language, setLanguage] = useState("en");
  const [type, setType] = useState("numeric_lookup");
  const [answerable, setAnswerable] = useState(true);
  const [gold, setGold] = useState<string[]>([]);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit() {
    setSaving(true);
    setError(null);
    try {
      const question = await createEvalQuestion({
        question: text.trim(),
        ticker,
        doc_type: docType.trim() || null,
        as_of_date: asOf || null,
        language: language.trim(),
        type: type.trim(),
        answerable,
        gold_chunk_ids: answerable ? gold : [],
      });
      onCreated(question);
    } catch (problem: unknown) {
      setError(problem instanceof Error ? problem.message : "Question could not be saved.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <section>
      <h2>New question</h2>
      <p>New questions are stored separately and remain unreviewed until you save a verdict.</p>
      <div className="eval-box eval-fields">
        <label className="wide-field">Question
          <textarea value={text} onChange={(event) => setText(event.target.value)} />
        </label>
        <label>Company
          <select value={ticker} onChange={(event) => { setTicker(event.target.value); setGold([]); }}>
            <option value="">Select a company</option>
            {tickers.map((item) => <option key={item.ticker} value={item.ticker}>{item.company_name ?? item.ticker} ({item.ticker})</option>)}
          </select>
        </label>
        <label>Document type
          <input value={docType} onChange={(event) => { setDocType(event.target.value); setGold([]); }} placeholder="All types" />
        </label>
        <label>As of (Paris day)
          <input type="date" value={asOf} onChange={(event) => { setAsOf(event.target.value); setGold([]); }} />
        </label>
        <label>Language
          <input value={language} onChange={(event) => setLanguage(event.target.value)} />
        </label>
        <label>Question type
          <input value={type} onChange={(event) => setType(event.target.value)} />
        </label>
        <label>Answerable?
          <select value={answerable ? "yes" : "no"} onChange={(event) => setAnswerable(event.target.value === "yes")}>
            <option value="yes">Yes</option>
            <option value="no">No</option>
          </select>
        </label>
      </div>
      {answerable && (
        <GoldSearch key={`${ticker}|${docType}|${asOf}`} ticker={ticker} docType={docType || null} asOf={asOf || null} tickers={tickers} selected={gold} onChange={setGold} />
      )}
      {!answerable && <p className="alert">This question will be saved without gold passages for abstention review.</p>}
      {error && <div className="alert alert-error" role="alert">{error}</div>}
      <button type="button" className="search-button" disabled={saving || !text.trim() || !ticker || !language.trim() || !type.trim() || (answerable && gold.length === 0)} onClick={() => void submit()}>
        {saving ? "Saving..." : "Save new question"}
      </button>
    </section>
  );
}
