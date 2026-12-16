import { useState } from "react";
import { getEvalMetrics } from "./api/client";
import type { EvalMetricsResponse, EvalVariant, MetricValues } from "./api/types";
import { commonLabels, evalLabels, useI18n } from "./i18n";

const variants: EvalVariant[] = [
  "bm25",
  "dense_small",
  "hybrid_small",
  "dense_large",
  "hybrid_large",
];

function format(value: number | null): string {
  return value === null ? "n/a" : value.toFixed(3);
}

function MetricRow({ label, value }: { label: string; value: MetricValues }) {
  return (
    <tr>
      <th scope="row">{label}</th>
      <td>{value.n}</td>
      <td>{format(value.hit1)}</td>
      <td>{format(value.recall5)}</td>
      <td>{format(value.recall10)}</td>
      <td>{format(value.mrr)}</td>
    </tr>
  );
}

export default function EvalMetrics() {
  const { language } = useI18n();
  const common = commonLabels[language];
  const labels = evalLabels[language];
  const [selected, setSelected] = useState<EvalVariant[]>(["bm25"]);
  const [response, setResponse] = useState<EvalMetricsResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function toggle(variant: EvalVariant) {
    setSelected((current) =>
      current.includes(variant) ? current.filter((item) => item !== variant) : [...current, variant],
    );
  }

  async function loadMetrics() {
    if (!selected.length) return;
    setLoading(true);
    setError(null);
    setResponse(null);
    try {
      setResponse(await getEvalMetrics(selected));
    } catch (problem: unknown) {
      setError(problem instanceof Error ? problem.message : "Metrics could not be calculated.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <section>
      <h2>{labels.provisional}</h2>
      <p className="alert">{language === "fr" ? "Petit échantillon et libellés non évalués. Les variantes couvrent différentes parties du corpus : ne choisissez pas un gagnant à partir de ces chiffres." : "Small sample and unreviewed labels. Variants cover different portions of the corpus: do not choose a winner from these numbers."}</p>
      <p>{language === "fr" ? "Les indicateurs utilisent uniquement les vecteurs de requête en cache. Les questions indisponibles sont exclues et listées ci-dessous. Le calcul peut prendre plusieurs minutes." : "Metrics use cached query vectors only. Unavailable questions are excluded and listed below. Computation can take several minutes."}</p>
      <fieldset className="variant-picker">
        <legend>{common.variants}</legend>
        {variants.map((variant) => (
          <label key={variant}>
            <input type="checkbox" checked={selected.includes(variant)} onChange={() => toggle(variant)} />
            {" "}{variant}
          </label>
        ))}
      </fieldset>
      <button className="search-button" type="button" disabled={loading || !selected.length} onClick={() => void loadMetrics()}>
        {loading ? common.calculating : common.calculate}
      </button>
      {error && <div className="alert alert-error" role="alert">{error}</div>}
      {loading && <p className="state">{language === "fr" ? "Calcul des indicateurs pour les questions répondables..." : "Calculating metrics across answerable questions..."}</p>}
      {response && (
        <div>
          <p className="metadata">{response.notice}</p>
          {response.variants.map((variant) => (
            <section className="eval-box" key={variant.variant}>
              <h3>{variant.variant}</h3>
              <p className="metadata">
                {variant.vectorized_chunks === null
                  ? `BM25 considers ${variant.filtered_chunks} filtered chunks across questions.`
                  : `${variant.vectorized_chunks} / ${variant.filtered_chunks} filtered chunks have vectors, summed across questions (not unique chunks).`}
              </p>
              {variant.unavailable_question_ids.length > 0 && (
                <p className="alert">Unavailable query/corpus vectors; excluded: {variant.unavailable_question_ids.join(", ")}</p>
              )}
              {variant.missing_gold_question_ids.length > 0 && (
                <p className="alert">Answerable but no current gold; excluded: {variant.missing_gold_question_ids.join(", ")}</p>
              )}
              <div className="table-scroll">
                <table>
                  <thead><tr><th>Group</th><th>n</th><th>Hit@1</th><th>Recall@5</th><th>Recall@10</th><th>MRR</th></tr></thead>
                  <tbody>
                    <MetricRow label={common.overall} value={variant.overall} />
                    {Object.entries(variant.by_type).map(([name, value]) => <MetricRow key={`type-${name}`} label={`Type: ${name}`} value={value} />)}
                    {Object.entries(variant.by_language).map(([name, value]) => <MetricRow key={`language-${name}`} label={`Language: ${name}`} value={value} />)}
                  </tbody>
                </table>
              </div>
            </section>
          ))}
        </div>
      )}
    </section>
  );
}
