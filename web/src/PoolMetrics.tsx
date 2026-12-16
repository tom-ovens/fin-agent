import { useState } from "react";
import { getPooledMetrics } from "./api/client";
import type { EvalVariant, PooledMetrics, PooledScore, PooledScoreGroup } from "./api/types";
import { commonLabels, evalLabels, useI18n } from "./i18n";

const methods: EvalVariant[] = ["bm25", "dense_small", "hybrid_small", "dense_large", "hybrid_large"];

function show(value: number | null): string {
  return value === null ? "n/a" : value.toFixed(3);
}

function Table({ title, group }: { title: string; group: PooledScoreGroup }) {
  const rows: [string, PooledScore][] = [
    ["All", group.overall],
    ...Object.entries(group.by_type).map(([name, value]): [string, PooledScore] => [`Type: ${name}`, value]),
    ...Object.entries(group.by_language).map(([name, value]): [string, PooledScore] => [`Language: ${name}`, value]),
  ];
  return <section>
    <h4>{title}</h4>
    <div className="table-scroll"><table>
      <thead><tr><th>Group</th><th>n</th><th>n@5</th><th>n@10</th><th>Recall n@5</th><th>Recall/nDCG n@10</th><th>Hit@1</th><th>P@5</th><th>P@10</th><th>Pool recall@5</th><th>Pool recall@10</th><th>MRR</th><th>nDCG@10</th><th>Unjudged@5</th><th>Unjudged@10</th></tr></thead>
      <tbody>{rows.map(([name, value]) => <tr key={name}>
        <td>{name}</td><td>{value.n}</td><td>{value.n5}</td><td>{value.n10}</td><td>{value.relevant_n5}</td><td>{value.relevant_n10}</td><td>{show(value.hit1)}</td><td>{show(value.precision5)}</td><td>{show(value.precision10)}</td><td>{show(value.recall5)}</td><td>{show(value.recall10)}</td><td>{show(value.mrr)}</td><td>{show(value.ndcg10)}</td><td>{show(value.unjudged5)}</td><td>{show(value.unjudged10)}</td>
      </tr>)}</tbody>
    </table></div>
  </section>;
}

export default function PoolMetrics() {
  const { language } = useI18n();
  const common = commonLabels[language];
  const labels = evalLabels[language];
  const [selected, setSelected] = useState<EvalVariant[]>(["bm25", "dense_small", "hybrid_small"]);
  const [metrics, setMetrics] = useState<PooledMetrics | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    setLoading(true); setError(null);
    try { setMetrics(await getPooledMetrics(selected)); }
    catch (problem: unknown) { setError(problem instanceof Error ? problem.message : "Metrics failed."); }
    finally { setLoading(false); }
  }
  return <section>
    <h2>{labels.pooledMetrics}</h2>
    <p className="alert">{language === "fr" ? "Échantillon provisoire. Aucun modèle n'est gagnant. Le rappel agrégé dépend des passages trouvés et évalués ; il peut différer du rappel réel du corpus. Les passages non évalués ne sont pas connus comme non pertinents ; les scores affichés les considèrent comme non pertinents et indiquent leur nombre." : "Provisional, small sample. No variant is a winner. Pooled recall depends on the passages found and judged; it can differ in either direction from true corpus recall. Unjudged passages are not known to be irrelevant; displayed scores use them as nonrelevant and report their counts."}</p>
    <p>{language === "fr" ? "Un échantillon de revue courte ajoute un biais de sélection et laisse de nombreux passages non évalués. Ces chiffres ne permettent pas une comparaison fiable des modèles." : "A short-review sample adds selection bias and leaves many passages unjudged. These figures are not sufficient for a reliable model comparison."}</p>
    <p>{language === "fr" ? "Le rappel et le nDCG excluent les questions sans passage pertinent évalué ou avec une profondeur insuffisante. Unjudged@k est la moyenne par question. Le MRR est limité à la profondeur enregistrée." : "Recall and nDCG exclude questions with no judged relevant passage or insufficient pool depth. Unjudged@k is the average count per question. MRR is limited to the stored depth."}</p>
    <fieldset><legend>{common.variants}</legend>{methods.map((method) => <label key={method} className="checkbox-line">
      <input type="checkbox" checked={selected.includes(method)} onChange={() => setSelected((items) => items.includes(method) ? items.filter((item) => item !== method) : [...items, method])} /> {method}
    </label>)}</fieldset>
    <button type="button" disabled={loading || !selected.length} onClick={() => void load()}>{loading ? common.calculating : common.calculate}</button>
    {error && <div className="alert alert-error" role="alert">{error}</div>}
    {metrics && <><p>{metrics.notice}</p>{metrics.variants.map((variant) => <section key={variant.variant} className="eval-box">
      <h3>{variant.variant}</h3>
      <p>Unavailable or no frozen pool: {variant.missing_question_ids.length ? variant.missing_question_ids.join(", ") : "none"}</p>
      <details><summary>Coverage by question</summary>
        {Object.entries(variant.coverage).map(([id, coverage]) => <p key={id}>{id}: pool {variant.pool_ids[id]} · {coverage.available ? "available" : "unavailable"} · {coverage.filtered_chunks} filtered · {coverage.vectorized_chunks === null ? "no vectors needed" : `${coverage.vectorized_chunks} with vectors`} · depth {coverage.depth} {coverage.warnings.join(" ")}</p>)}
      </details>
      <Table title="Strict: yes" group={variant.strict} />
      <Table title="Lenient: yes or partial" group={variant.lenient} />
      <details><summary>Abstention inspection (no threshold)</summary>
        <p>No yes in judged pool does not prove that the corpus cannot answer. Unjudged counts are shown.</p>
        {Object.entries(variant.abstention).map(([name, items]) => <div key={name}><h4>{name === "no_yes" ? "No yes judged" : "At least one yes judged"}</h4>
          {items.length === 0 && <p>None.</p>}
          {items.map((item) => <p key={item.question_id}>{item.question_id}: top score {show(item.top_score)} · {item.unjudged} unjudged</p>)}
        </div>)}
      </details>
    </section>)}</>}
  </section>;
}
