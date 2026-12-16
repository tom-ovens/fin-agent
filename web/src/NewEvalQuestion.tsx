import { useState } from "react";
import { createEvalQuestion } from "./api/client";
import type { EvalQuestion, TickerSummary } from "./api/types";
import GoldSearch from "./GoldSearch";
import { commonLabels, evalLabels, useI18n } from "./i18n";

interface Props {
  tickers: TickerSummary[];
  onCreated: (question: EvalQuestion) => void;
}

export default function NewEvalQuestion({ tickers, onCreated }: Props) {
  const { language: uiLanguage } = useI18n();
  const common = commonLabels[uiLanguage];
  const labels = evalLabels[uiLanguage];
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
      <h2>{labels.newQuestion}</h2>
      <p>{uiLanguage === "fr" ? "Les nouvelles questions sont enregistrées séparément et restent non évaluées jusqu'à l'enregistrement d'un verdict." : "New questions are stored separately and remain unreviewed until you save a verdict."}</p>
      <div className="eval-box eval-fields">
        <label className="wide-field">{uiLanguage === "fr" ? "Question" : "Question"}
          <textarea value={text} onChange={(event) => setText(event.target.value)} />
        </label>
        <label>{uiLanguage === "fr" ? "Entreprise" : "Company"}
          <select value={ticker} onChange={(event) => { setTicker(event.target.value); setGold([]); }}>
            <option value="">{uiLanguage === "fr" ? "Sélectionner une entreprise" : "Select a company"}</option>
            {tickers.map((item) => <option key={item.ticker} value={item.ticker}>{item.company_name ?? item.ticker} ({item.ticker})</option>)}
          </select>
        </label>
        <label>{uiLanguage === "fr" ? "Type de document" : "Document type"}
          <input value={docType} onChange={(event) => { setDocType(event.target.value); setGold([]); }} placeholder={uiLanguage === "fr" ? "Tous les types" : "All types"} />
        </label>
        <label>{uiLanguage === "fr" ? "Au (journée de Paris)" : "As of (Paris day)"}
          <input type="date" value={asOf} onChange={(event) => { setAsOf(event.target.value); setGold([]); }} />
        </label>
        <label>{uiLanguage === "fr" ? "Langue" : "Language"}
          <input value={language} onChange={(event) => setLanguage(event.target.value)} />
        </label>
        <label>{uiLanguage === "fr" ? "Type de question" : "Question type"}
          <input value={type} onChange={(event) => setType(event.target.value)} />
        </label>
        <label>{labels.answerable}
          <select value={answerable ? "yes" : "no"} onChange={(event) => setAnswerable(event.target.value === "yes")}>
            <option value="yes">{labels.yes}</option>
            <option value="no">{labels.no}</option>
          </select>
        </label>
      </div>
      {answerable && (
        <GoldSearch key={`${ticker}|${docType}|${asOf}`} ticker={ticker} docType={docType || null} asOf={asOf || null} tickers={tickers} selected={gold} onChange={setGold} />
      )}
      {!answerable && <p className="alert">{uiLanguage === "fr" ? "Cette question sera enregistrée sans passages Gold pour une revue d'abstention." : "This question will be saved without gold passages for abstention review."}</p>}
      {error && <div className="alert alert-error" role="alert">{error}</div>}
      <button type="button" className="search-button" disabled={saving || !text.trim() || !ticker || !language.trim() || !type.trim() || (answerable && gold.length === 0)} onClick={() => void submit()}>
        {saving ? labels.saving : labels.saveQuestion}
      </button>
    </section>
  );
}
