import { useEffect, useState } from "react";
import type { KeyboardEvent, PointerEvent } from "react";
import { assistantLabels, commonLabels, useI18n } from "./i18n";
import { askAssistant, getAssistantStatus, getAssistantTickers, getCompanyPriceHistory, getDailyBrief } from "./api/client";
import type { AssistantEvidence, AssistantResponse, AssistantTicker, CompanyPriceHistory } from "./api/types";

function todayInParis(): string {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Europe/Paris", year: "numeric", month: "2-digit", day: "2-digit",
  }).formatToParts(new Date());
  const value = (type: string) => parts.find((part) => part.type === type)?.value ?? "";
  return `${value("year")}-${value("month")}-${value("day")}`;
}

function formatChange(value: number): string {
  const rounded = Math.abs(value) < 0.005 ? 0 : value;
  return `${rounded > 0 ? "+" : ""}${rounded.toFixed(2)}%`;
}

function isLocalMarketEvidence(item: AssistantEvidence): boolean {
  return item.kind === "price" || item.kind === "factor";
}

function NewsExcerpt({ item }: { item: AssistantEvidence }) {
  const { language } = useI18n();
  const text = item.kind === "news" && item.text.startsWith(`${item.title}\n`)
    ? item.text.slice(item.title.length).trim() : item.text;
  const summary = text.length > 360 ? `${text.slice(0, 360)}…` : text;
  return <article className="brief-news">
    <h4>{item.title}</h4>
    <p>{summary === item.title ? (language === "fr" ? "Aucun résumé supplémentaire n'est disponible." : "No additional summary is available.") : summary}</p>
    {item.metadata_only && <p className="metadata">{language === "fr" ? "Métadonnées RSS uniquement" : "RSS metadata only"}{item.publisher ? ` · ${language === "fr" ? "Publisher" : "Publisher"}: ${item.publisher}` : ""}{item.source_name ? ` · ${item.source_name}` : ""}</p>}
    {item.published_at && <p className="metadata">{language === "fr" ? "Publié" : "Published"}: {new Date(item.published_at).toLocaleString(language === "fr" ? "fr-FR" : "en-GB", { timeZone: "Europe/Paris", dateStyle: "medium", timeStyle: "short" })}{item.date_estimated ? (language === "fr" ? " (estimée)" : " (estimated)") : item.kind === "news" && item.date_estimated === null ? (language === "fr" ? " (fiabilité de date indisponible)" : " (date confidence unavailable)") : ""}</p>}
    {item.source_link && <a className="source-link" href={item.source_link} target="_blank" rel="noreferrer">{language === "fr" ? "Lire la source" : "Read source"}</a>}
    {" "}<a href={`#evidence-${item.id}`}>[{item.id}]</a>
  </article>;
}

type BriefMover = NonNullable<AssistantResponse["brief"]>["movers"][number];
type BriefData = NonNullable<AssistantResponse["brief"]>;

function factorValue(value: number, unit: string): string {
  const digits = unit === "USD_per_EUR" ? 4 : 2;
  const formatted = value.toLocaleString("en-GB", { minimumFractionDigits: digits, maximumFractionDigits: digits });
  const label = unit === "USD_per_EUR" ? "USD/EUR" : unit === "USD_per_barrel" ? "USD/barrel" : unit === "index_points" ? "points" : unit;
  return `${formatted} ${label}`;
}

function moveClass(value: number | null | undefined): string {
  return value == null || value === 0 ? "" : value > 0 ? "move-up" : "move-down";
}

function PriceChart({ history, startDate, endDate, label, unit, change }: {
  history: { date: string; close: number }[]; startDate: string | null; endDate: string | null;
  label: string; unit: string; change: number | null | undefined;
}) {
  const [selectedIndex, setSelectedIndex] = useState<number | null>(null);
  const values = history.map((point) => point.close);
  const min = Math.min(...values);
  const max = Math.max(...values);
  const start = startDate ? Date.parse(`${startDate}T00:00:00Z`) : NaN;
  const end = endDate ? Date.parse(`${endDate}T00:00:00Z`) : NaN;
  const coordinates = history.map((point) => {
    const time = Date.parse(`${point.date}T00:00:00Z`);
    const x = end > start ? 10 + (time - start) / (end - start) * 780 : 400;
    const y = max > min ? 190 - (point.close - min) / (max - min) * 180 : 100;
    return { x, y };
  });
  const points = coordinates.map(({ x, y }) => `${x},${y}`).join(" ");
  const selected = selectedIndex === null ? undefined : history[selectedIndex];
  const selectedCoordinates = selectedIndex === null ? undefined : coordinates[selectedIndex];
  const accessiblePoint = selected ?? history.at(-1);

  function inspectChart(event: PointerEvent<SVGSVGElement>) {
    const bounds = event.currentTarget.getBoundingClientRect();
    if (!bounds.width || coordinates.length === 0) return;
    const x = (event.clientX - bounds.left) / bounds.width * 800;
    let nearest = 0;
    for (let i = 1; i < coordinates.length; i++) {
      if (Math.abs((coordinates[i]?.x ?? 0) - x) < Math.abs((coordinates[nearest]?.x ?? 0) - x)) nearest = i;
    }
    setSelectedIndex(nearest);
  }

  function navigateChart(event: KeyboardEvent<SVGSVGElement>) {
    const current = selectedIndex ?? history.length - 1;
    let next: number;
    if (event.key === "ArrowLeft" || event.key === "ArrowDown") next = Math.max(0, current - 1);
    else if (event.key === "ArrowRight" || event.key === "ArrowUp") next = Math.min(history.length - 1, current + 1);
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = history.length - 1;
    else return;
    event.preventDefault();
    setSelectedIndex(next);
  }

  return history.length ? <>
        <p className="market-plot-selection" aria-live="polite">
          {selected ? <><strong>{selected.date}</strong> · {factorValue(selected.close, unit)}</> : "Hover, touch or use arrow keys to inspect available daily closes."}
        </p>
        <div className="market-plot">
          <div className="market-plot-scale"><span>{max.toLocaleString("en-GB", { maximumFractionDigits: 2 })}</span><span>{min.toLocaleString("en-GB", { maximumFractionDigits: 2 })}</span></div>
          <svg viewBox="0 0 800 200" preserveAspectRatio="none" className={`market-plot-svg ${moveClass(change)}`}
            role="slider" tabIndex={0} aria-label={`${label} daily closes from ${history.at(0)?.date} to ${history.at(-1)?.date}`}
            aria-valuemin={0} aria-valuemax={history.length - 1} aria-valuenow={selectedIndex ?? history.length - 1}
            aria-valuetext={accessiblePoint ? `${accessiblePoint.date}: ${factorValue(accessiblePoint.close, unit)}` : undefined}
            onPointerMove={inspectChart} onPointerDown={inspectChart} onPointerLeave={() => setSelectedIndex(null)}
            onPointerCancel={() => setSelectedIndex(null)} onFocus={() => setSelectedIndex((current) => current ?? history.length - 1)}
            onBlur={() => setSelectedIndex(null)} onKeyDown={navigateChart}>
            {history.length === 1 ? <circle cx={coordinates[0]?.x} cy={coordinates[0]?.y} r="4" className="market-plot-point" /> : <polyline points={points} className="market-plot-line" />}
            {selectedCoordinates && <><line x1={selectedCoordinates.x} x2={selectedCoordinates.x} y1="0" y2="200" className="market-plot-guide" /><circle cx={selectedCoordinates.x} cy={selectedCoordinates.y} r="5" className="market-plot-point" /></>}
          </svg>
        </div>
        <div className="market-plot-dates"><span>{startDate}</span><span>{endDate}</span></div>
      </> : <p>No {label} price history is available for this period.</p>;
}

function MarketOverview({ brief, reportDate }: { brief: BriefData; reportDate: string | null }) {
  const { language } = useI18n();
  const index = brief.factors.find((factor) => factor.factor === "cac40");
  const otherFactors = brief.factors.filter((factor) => factor.factor !== "cac40");
  return <section className="market-overview" aria-labelledby="market-overview">
    <h3 id="market-overview">{language === "fr" ? "Vue du marché" : "Market overview"}</h3>
    <p className="metadata">{language === "fr" ? "Les couleurs indiquent le sens de variation quotidien, pas la performance ni le risque." : "Colors show the daily direction, not investment performance or risk."}</p>
    <div className="market-index">
      <div className="market-index-heading">
        <div>
          <h4>CAC 40</h4>
          {index?.close != null ? <strong className={`market-index-level ${moveClass(index.change)}`}>{factorValue(index.close, index.unit)}</strong> : <strong>{language === "fr" ? "Indisponible" : "Unavailable"}</strong>}
          {index?.as_of && <p className="metadata">{language === "fr" ? "Clôture du" : "Close as of"} {index.as_of}{index.as_of !== reportDate ? (language === "fr" ? " (antérieure à la date de synthèse)" : " (earlier than report date)") : ""}</p>}
        </div>
        <div className="market-index-move">
          <span>{language === "fr" ? "Variation quotidienne" : "Daily change"}: <strong className={moveClass(index?.change)}>{index?.change == null ? "N/A" : index.change_unit === "percent" ? formatChange(index.change) : `${index.change.toFixed(2)} bps`}</strong></span>
          <span>{language === "fr" ? "Score Z" : "Z-score"}: {index?.z_score != null ? index.z_score.toFixed(2) : "N/A"}</span>
        </div>
      </div>
      <p className="metadata">Daily closes over the rolling 12 months ending {reportDate ?? "on the report date"}. Z-score uses the preceding 60 observed returns.</p>
      <PriceChart history={brief.cac40_history} startDate={brief.cac40_history_start} endDate={reportDate} label="CAC 40 index" unit="index_points" change={index?.change} />
    </div>
    <div className="market-indicators">
      {otherFactors.map((factor) => <article className="market-indicator" key={factor.factor}>
        <h4>{factor.description}</h4>
        <strong className={moveClass(factor.change)}>{factor.close === null ? (language === "fr" ? "Indisponible" : "Unavailable") : factorValue(factor.close, factor.unit)}</strong>
        {factor.as_of && <p className="metadata">{language === "fr" ? "Clôture" : "Close"}: {factor.as_of}{factor.as_of !== reportDate ? (language === "fr" ? " (antérieure à la date de synthèse)" : " (earlier than report date)") : ""}</p>}
        <p>{language === "fr" ? "Variation quotidienne" : "Daily change"}: <strong className={moveClass(factor.change)}>{factor.change === null ? "N/A" : factor.change_unit === "percent" ? formatChange(factor.change) : `${factor.change.toFixed(2)} bps`}</strong></p>
      </article>)}
    </div>
  </section>;
}

function MovementChart({ title, movers, scale }: { title: string; movers: BriefMover[]; scale: number }) {
  const { language } = useI18n();
  return <section className="brief-chart-panel" aria-label={title}>
    <h4>{title} <span>{movers.length}</span></h4>
    {movers.length === 0 ? <p>{language === "fr" ? "Aucune action ne dispose de clôtures comparables." : "None among stocks with available comparable closes."}</p> :
      <div className="brief-chart">
        {movers.map((mover) => <div className="brief-chart-row" key={mover.ticker}>
          <div className="brief-company">{mover.company_name} <span>({mover.ticker})<br />{mover.close.toFixed(2)} EUR</span>
          </div>
          <div className="brief-bar-track" role="img" aria-label={`${mover.company_name}: ${formatChange(mover.change_percent)}`}>
            <div className={`brief-bar ${mover.change_percent < 0 ? "negative" : "positive"}`}
              style={{ width: `${scale ? 100 * Math.abs(mover.change_percent) / scale : 0}%` }} />
          </div>
          <div className="brief-chart-values">
            <strong className={mover.change_percent < 0 ? "move-down" : "move-up"}>{formatChange(mover.change_percent)}</strong>
            <span>
              {mover.z_score === null ? "z: N/A" : `z: ${mover.z_score.toFixed(2)}`}
            </span>
          </div>
        </div>)}
      </div>}
  </section>;
}

function StatementList({ statements, evidence }: {
  statements: AssistantResponse["statements"];
  evidence: AssistantEvidence[];
}) {
  const visibleIds = new Set(
    evidence.filter((item) => !isLocalMarketEvidence(item)).map((item) => item.id),
  );
  return <>{statements.map((statement, index) => <p key={index}>{statement.text} {statement.source_ids
    .filter((id) => visibleIds.has(id))
    .map((id) => <a key={id} href={`#evidence-${id}`}>[{id}] </a>)}</p>)}</>;
}

function AnswerText({ result }: { result: AssistantResponse }) {
  const { language } = useI18n();
  return <>
    {(result.status === "generated" || result.news_statements.length > 0) && <p className="metadata">{language === "fr" ? "Généré par IA ; vérifiez les sources citées. Les identifiants sont validés, mais les faits ne sont pas vérifiés indépendamment." : "AI-generated; check cited sources. Citation IDs are validated, but factual claims are not independently verified."}</p>}
    {result.status === "evidence_only" && <p>{language === "fr" ? "Ouvrez les preuves ci-dessous ou choisissez « Générer avec OpenAI » pour demander une réponse." : "Open the evidence below, or choose “Generate with OpenAI” to request an answer."}</p>}
    {result.status === "insufficient_evidence" && <p>{language === "fr" ? "Il n'y avait pas assez de preuves pour générer une réponse. Consultez les données et les notes de couverture ci-dessous." : "There was not enough evidence to generate an answer. Check the data and coverage notes below for details."}</p>}
    <StatementList statements={result.statements} evidence={result.evidence} />
  </>;
}

function CompanyChart({ data }: { data: CompanyPriceHistory }) {
  const { language } = useI18n();
  const latest = data.history.at(-1);
  return <section className="market-overview" aria-label={`${data.company_name} price history`}>
    <h3>{language === "fr" ? "Historique des cours" : "Company price history"}</h3>
    <div className="market-index">
      <div className="market-index-heading">
        <div>
          <h4>{data.company_name} ({data.ticker})</h4>
          {latest ? <><strong className={`market-index-level ${moveClass(data.change)}`}>{factorValue(latest.close, "EUR")}</strong>
            <p className="metadata">{language === "fr" ? "Clôture du" : "Close as of"} {latest.date}{latest.date !== data.end ? (language === "fr" ? " (antérieure à la date sélectionnée)" : " (earlier than selected date)") : ""}</p></> : <strong>{language === "fr" ? "Indisponible" : "Unavailable"}</strong>}
        </div>
        <div className="market-index-move">
          <span>{language === "fr" ? "Variation quotidienne" : "Daily change"}: <strong className={moveClass(data.change)}>{data.change == null ? "N/A" : formatChange(data.change)}</strong></span>
          <span>{language === "fr" ? "Score Z" : "Z-score"}: {data.z_score == null ? "N/A" : data.z_score.toFixed(2)}</span>
        </div>
      </div>
      <p className="metadata">Daily closes over the rolling 12 months ending {data.end}. Z-score uses the preceding 60 observed returns.</p>
      {data.warnings.map((warning) => <p className="alert" key={warning}>{warning}</p>)}
      <PriceChart history={data.history} startDate={data.start} endDate={data.end} label={data.company_name} unit="EUR" change={data.change} />
    </div>
  </section>;
}

function BriefDisplay({ result }: { result: AssistantResponse }) {
  const { language } = useI18n();
  const labels = assistantLabels[language];
  const brief = result.brief;
  if (!brief) return null;
  const evidence = new Map(result.evidence.map((item) => [item.id, item]));
  const scale = Math.max(...brief.movers.map((mover) => Math.abs(mover.change_percent)), 0);
  const losers = brief.movers.filter((mover) => mover.change_percent < 0).sort((a, b) => a.change_percent - b.change_percent);
  const winners = brief.movers.filter((mover) => mover.change_percent > 0).sort((a, b) => b.change_percent - a.change_percent);
  const unchanged = brief.movers.filter((mover) => mover.change_percent === 0);
  const unusual = brief.movers.filter((mover) => mover.z_score !== null && Math.abs(mover.z_score) > 2)
    .sort((a, b) => Math.abs(b.z_score ?? 0) - Math.abs(a.z_score ?? 0));
  const ranked = [...brief.movers].sort((a, b) => Math.abs(b.change_percent) - Math.abs(a.change_percent) || a.ticker.localeCompare(b.ticker));
  const focus = ranked.filter((mover) => mover.is_focus);
  const marketNews = brief.market_news_ids.flatMap((id) => {
    const item = evidence.get(id);
    return item ? [item] : [];
  });
  return <div className="brief-report">
    <section className="brief-summary" aria-labelledby="brief-summary">
      <p className="eyebrow">{labels.glance}</p>
      <h3 id="brief-summary">1. {labels.marketMovesCoverage}</h3>
      <AnswerText result={result} />
      <h3>2. {labels.newsDay}</h3>
      <p className="metadata">{language === "fr" ? "Résumés des actualités disponibles correspondant à la date de synthèse. La couverture des sources et le filtrage automatique peuvent être incomplets." : "Summaries of the available matching report-day news. Source coverage and automatic relevance filtering may be incomplete."}</p>
      {result.news_statements.length > 0 && <StatementList statements={result.news_statements} evidence={result.evidence} />}
      {result.news_statements.length === 0 && <p>{result.news_unsummarized_ids.length > 0 ? (language === "fr" ? "Les résumés d'actualités sont indisponibles ; consultez les sources et les notes de couverture." : "News summaries are unavailable; check the sources and coverage notes.") : (language === "fr" ? "Aucune actualité pertinente du jour n'a été trouvée dans l'archive locale ou les flux RSS disponibles. Les flux RSS peuvent ne pas conserver les anciens articles." : "No relevant report-day news was found in the local archive or available RSS entries. RSS feeds may not retain historical articles.")}</p>}
    </section>
    <MarketOverview brief={brief} reportDate={result.effective_date} />
    <section aria-labelledby="brief-moves">
      <h3 id="brief-moves">{labels.marketMoves}</h3>
      <p className="metadata">{language === "fr" ? "Variations entre clôtures comparables. Les scores Z comparent chaque rendement aux 60 rendements précédents observés ; |z| > 2 est inhabituel. N/A signifie que le score est indisponible." : "Close-to-close changes for companies with comparable prices. Z-scores compare each return with the preceding 60 observed returns; |z| > 2 is unusual. N/A means a score is unavailable."}</p>
      <div className="brief-chart-grid">
        <MovementChart title={labels.losers} movers={losers} scale={scale} />
        <MovementChart title={labels.winners} movers={winners} scale={scale} />
      </div>
      {unchanged.length > 0 && <p className="brief-unchanged">{language === "fr" ? "Inchangé" : "Unchanged"}: {unchanged.map((mover) => `${mover.company_name} (0.00%, ${mover.z_score === null ? "z: N/A" : `z: ${mover.z_score.toFixed(2)}`})`).join(", ")}.</p>}
      <h3>{labels.unusualMoves}: |z-score| &gt; 2</h3>
      {unusual.length ? <ul>{unusual.map((mover) => <li key={mover.ticker}>
        {mover.company_name}: {formatChange(mover.change_percent)}, z-score {mover.z_score?.toFixed(4)}
      </li>)}</ul> : <p>{language === "fr" ? "Aucun score Z disponible ne dépasse ce seuil." : "No available z-scores exceed this threshold."}</p>}
      <details className="brief-details">
      <summary>{language === "fr" ? "Couverture des entreprises pour les mouvements majeurs ou inhabituels" : "Company coverage for major and unusual moves"}</summary>
      <div className="brief-movers">
        {focus.map((mover) => {
          const related = mover.related_evidence_ids.flatMap((id) => {
            const item = evidence.get(id);
            return item ? [item] : [];
          });
          const direction = language === "fr"
            ? (mover.change_percent > 0.004999 ? "a augmenté" : mover.change_percent < -0.004999 ? "a baissé" : "est restée inchangée")
            : (mover.change_percent > 0.004999 ? "rose" : mover.change_percent < -0.004999 ? "fell" : "was unchanged");
          return <article className="brief-mover" key={mover.ticker}>
            <h4>{mover.company_name} <span>{formatChange(mover.change_percent)}</span></h4>
            <p className="metadata">{mover.z_score === null ? "Z-score unavailable." : `60-return z-score: ${mover.z_score.toFixed(4)}.`}</p>
            <p>{language === "fr"
              ? `${mover.company_name} ${direction}${direction === "est restée inchangée" ? "" : ` de ${Math.abs(mover.change_percent).toFixed(2)} %`} à la clôture.`
              : `${mover.company_name} ${direction}${direction === "was unchanged" ? "" : ` ${Math.abs(mover.change_percent).toFixed(2)}%`} at the close.`}</p>
            {related.length > 0 ? <>
              <p className="metadata">{language === "fr" ? "Couverture récente mentionnant cette entreprise ; aucun lien de cause à effet avec le mouvement n'est établi." : "Recent coverage mentioning this company; a connection to the move is not established."}</p>
              {related.map((item) => <NewsExcerpt item={item} key={item.id} />)}
            </> : <p className="metadata">{language === "fr" ? "Aucune actualité récente ni aucun document récent n'a été trouvé pour cette entreprise." : "No recent company news or filing was found in the available sources."}</p>}
          </article>;
        })}
      </div>
      </details>
    </section>
    <details className="brief-details">
      <summary>{language === "fr" ? "Actualités financières récentes" : "Recent financial news"}</summary>
      <p>{language === "fr" ? "Actualités du jour associées aux entreprises du CAC 40 ou aux sujets de marché. Le rapprochement automatique et la couverture des sources peuvent être incomplets ; les actualités ne sont pas classées par importance." : "Report-day news matched to CAC 40 companies or market-wide topics. Automatic matching and source coverage may be incomplete; news is not ranked by importance."}</p>
      {marketNews.length ? marketNews.map((item) => <NewsExcerpt item={item} key={item.id} />)
        : <p>{language === "fr" ? "Aucune actualité financière récente n'est disponible pour cette période." : "No recent financial news is available for this period."}</p>}
    </details>
  </div>;
}

export default function AssistantPage() {
  const { language } = useI18n();
  const labels = assistantLabels[language];
  const [kind, setKind] = useState<"question" | "brief">("question");
  const [companies, setCompanies] = useState<AssistantTicker[]>([]);
  const [ticker, setTicker] = useState("");
  const [question, setQuestion] = useState("");
  const [date, setDate] = useState(todayInParis);
  const [latestPriceDate, setLatestPriceDate] = useState<string | null>(null);
  const [result, setResult] = useState<AssistantResponse | null>(null);
  const [priceHistory, setPriceHistory] = useState<CompanyPriceHistory | null>(null);
  const [priceError, setPriceError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    Promise.all([getAssistantTickers(), getAssistantStatus()]).then(([items, status]) => {
      if (active) {
        setCompanies(items); setTicker(items[0]?.ticker ?? "");
        setLatestPriceDate(status.latest_price_date);
      }
    }).catch((problem: unknown) => {
      if (active) setError(problem instanceof Error ? problem.message : "Companies unavailable.");
    });
    return () => { active = false; };
  }, []);

  async function submit(generate: boolean) {
    if (!date || (kind === "question" && (!ticker || !question.trim()))) return;
    setLoading(true); setError(null); setResult(null); setPriceHistory(null); setPriceError(null);
    try {
      if (kind === "question") {
        const history = await getCompanyPriceHistory(ticker, date).then(
          (data) => ({ data, error: null }),
          (problem: unknown) => ({ data: null, error: problem instanceof Error ? problem.message : "Price history unavailable." }),
        );
        const answer = await askAssistant({ ticker, question: question.trim(), as_of: date, generate, language });
        setResult(answer); setPriceHistory(history.data); setPriceError(history.error);
      } else {
        setResult(await getDailyBrief(date, language));
      }
    } catch (problem: unknown) {
      setError(problem instanceof Error ? problem.message : "Request failed.");
    } finally { setLoading(false); }
  }

  return <main className="page">
    <header className="header"><p className="eyebrow">fin-agent</p><h1>{labels.title}</h1></header>
    <p>{labels.intro}</p>
    <section className="search-panel assistant-panel" aria-label="Assistant request">
      <label>{labels.requestType} <select value={kind} onChange={(event) => {
        const nextKind = event.target.value === "brief" ? "brief" : "question";
        setKind(nextKind);
        setDate(nextKind === "brief" && latestPriceDate ? latestPriceDate : todayInParis());
        setResult(null); setPriceHistory(null); setPriceError(null);
      }}><option value="question">{labels.question}</option><option value="brief">{labels.brief}</option></select></label>
      {kind === "question" && <>
        <label>{labels.company} <select value={ticker} onChange={(event) => setTicker(event.target.value)}>
          {companies.map((company) => <option key={company.ticker} value={company.ticker}>{company.company_name ?? company.ticker} ({company.ticker})</option>)}
        </select></label>
        <label>{labels.questionLabel} <input value={question} maxLength={1000} onChange={(event) => setQuestion(event.target.value)} placeholder={labels.questionPlaceholder} /></label>
      </>}
      <label>{kind === "question" ? labels.asOf : labels.tradingDate} <input type="date" min="1970-01-01" max="2099-12-31" value={date} onChange={(event) => setDate(event.target.value)} /></label>
      <p>{labels.dateHelp}</p>
      <p>{labels.latestPrice}: {latestPriceDate ?? (language === "fr" ? "indisponible" : "not available")}.</p>
      <div className="assistant-actions">
        {kind === "question" && <button className="secondary-button" type="button" disabled={loading || !date || !ticker || !question.trim()} onClick={() => void submit(false)}>{labels.openEvidence}</button>}
        <button className="search-button" type="button" disabled={loading || !date || (kind === "question" && (!ticker || !question.trim()))} onClick={() => void submit(true)}>
          {loading ? (kind === "brief" ? labels.generatingBrief : labels.generatingAnswer) : labels.generate}
        </button>
      </div>
    </section>
    {loading && (
      <div className="source-fetch-status" role="status" aria-live="polite">
        <span className="source-fetch-spinner" aria-hidden="true" />
        <span>{kind === "brief" ? labels.fetchingBrief : labels.fetchingQuestion}</span>
      </div>
    )}
    {error && <div className="alert alert-error" role="alert">{error}</div>}
    {result && <section className="results" aria-live="polite">
      <h2>{result.brief ? labels.dailyBrief : result.status === "generated" ? labels.generatedAnswer : result.status === "evidence_only" ? labels.localEvidence : labels.insufficientEvidence}</h2>
      {result.requested_date && <p><strong>{labels.requestedDate}:</strong> {result.requested_date} · <strong>{labels.reportDate}:</strong> {result.effective_date ?? (language === "fr" ? "indisponible" : "unavailable")}</p>}
      {result.news_coverage && result.news_coverage.status === "partial" && <p className="alert">{language === "fr" ? `La couverture des actualités est partielle pour le ${result.news_coverage.date}. Les actualités enregistrées et nouvellement récupérées sont affichées, mais des articles ultérieurs ou certaines sources peuvent être absents.` : `News coverage is partial for ${result.news_coverage.date}. Available stored and newly fetched news are shown, but later articles or unavailable feeds may be omitted.`}</p>}
      {result.news_coverage && result.news_coverage.status === "none" && <p className="alert">{language === "fr" ? `La couverture des actualités est indisponible pour le ${result.news_coverage.date}. ${result.evidence.some((item) => item.kind === "news") ? "Des actualités enregistrées sont affichées, mais aucun flux n'a été ingéré." : "Aucun flux n'a été ingéré et aucune actualité correspondante n'a été trouvée."}` : `News coverage is unavailable for ${result.news_coverage.date}. ${result.evidence.some((item) => item.kind === "news") ? "Previously stored matching news is shown, but no live news feed was successfully ingested." : "No news feed was successfully ingested and no matching stored news was found."}`}</p>}
      {result.brief && <BriefDisplay result={result} />}
      {!result.brief && <AnswerText result={result} />}
      {priceHistory && <CompanyChart data={priceHistory} />}
      {priceError && <p className="alert alert-error" role="alert">Price chart unavailable: {priceError}</p>}
      {result.usage && <p>Model: {result.model} · Total input tokens: {result.usage.input_tokens} · Total output tokens: {result.usage.output_tokens}</p>}
      <details className="brief-details">
      <summary>{labels.evidenceSources} ({result.evidence.filter((item) => !isLocalMarketEvidence(item)).length})</summary>
      {result.evidence.filter((item) => !isLocalMarketEvidence(item)).map((item) => <article id={`evidence-${item.id}`} className="result-card" key={item.id}>
        <h4>[{item.id}] {item.title}</h4>
        <p className="metadata">{item.ticker} · {item.kind} · {item.published_at ?? "Date unavailable"}</p>
        {item.metadata_only && <p className="metadata">{language === "fr" ? "Métadonnées RSS uniquement" : "RSS metadata only"}{item.publisher ? ` · ${item.publisher}` : ""}{item.source_name ? ` · ${item.source_name}` : ""}</p>}
        {item.source_link && <a className="source-link" href={item.source_link} target="_blank" rel="noreferrer">{labels.openSource}</a>}
        {item.date_estimated && <p className="metadata">{language === "fr" ? "La date de publication est estimée." : "Publication date is estimated."}</p>}
        {item.truncated && <p className="metadata">{language === "fr" ? "Extrait raccourci pour limiter les données envoyées ; consultez la source pour le contexte complet." : "Excerpt shortened to limit tokens; consult the source for full context."}</p>}
        <div className="full-text scroll-text">{item.text}</div>
      </article>)}
      </details>
      {(result.provider_exchange || result.news_provider_exchanges.length > 0) && <details className="brief-details">
        <summary>{language === "fr" ? "Requête et réponse OpenAI" : "OpenAI request and response"}</summary>
        <p className="metadata">{language === "fr" ? "Corps JSON exacts de cette génération. Les en-têtes HTTP, notamment la clé API, sont exclus. Ces corps peuvent contenir la question et les preuves." : "Exact JSON bodies from this generation. HTTP headers, including the API key, are not included. These bodies can contain the question and evidence."}</p>
        {[...(result.provider_exchange ? [result.provider_exchange] : []), ...result.news_provider_exchanges].map((exchange, index) => <details className="brief-details" key={index}>
          <summary>{index === 0 && result.provider_exchange ? (language === "fr" ? "Synthèse du marché / réponse" : "Market summary / answer") : (language === "fr" ? `Requête actualités ${index + (result.provider_exchange ? 0 : 1)}` : `News request ${index + (result.provider_exchange ? 0 : 1)}`)}</summary>
          <details className="brief-details"><summary>{language === "fr" ? "Corps de la requête" : "Request body"}</summary><pre className="provider-body">{exchange.request_body}</pre></details>
          <details className="brief-details"><summary>{language === "fr" ? "Corps de la réponse" : "Response body"}</summary><pre className="provider-body">{exchange.response_body}</pre></details>
        </details>)}
      </details>}
      {(result.warnings.length > 0 || result.news_unsummarized_ids.length > 0) && <details className="brief-details">
        <summary>{language === "fr" ? "Données et notes de couverture" : "Data and coverage notes"}</summary>
        <div className="alert">
          {result.warnings.length > 0 && <ul>{result.warnings.map((warning, index) => <li key={index}>{warning}</li>)}</ul>}
          {result.news_unsummarized_ids.length > 0 && <>
            <p>{language === "fr" ? "L'IA n'a pas pu résumer ces articles après une nouvelle tentative. Ouvrez les sources pour consulter les extraits disponibles :" : "The AI could not summarize these articles after a retry. Open the sources for their available excerpts:"}</p>
            <ul>{result.news_unsummarized_ids.map((id) => <li key={id}><a href={`#evidence-${id}`}>[{id}] {result.evidence.find((item) => item.id === id)?.title ?? (language === "fr" ? "Source" : "Source")}</a></li>)}</ul>
          </>}
        </div>
      </details>}
    </section>}
  </main>;
}
