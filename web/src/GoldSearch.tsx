import { useState } from "react";
import { search } from "./api/client";
import type { SearchResult, TickerSummary } from "./api/types";
import { commonLabels, useI18n } from "./i18n";

interface GoldSearchProps {
  ticker: string;
  docType: string | null;
  asOf: string | null;
  tickers: TickerSummary[];
  selected: string[];
  excluded?: string[];
  onChange: (ids: string[]) => void;
}

export default function GoldSearch({
  ticker,
  docType,
  asOf,
  tickers,
  selected,
  excluded = [],
  onChange,
}: GoldSearchProps) {
  const { language } = useI18n();
  const common = commonLabels[language];
  const [company, setCompany] = useState(ticker);
  const [documentType, setDocumentType] = useState(docType ?? "");
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SearchResult[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function findPassages() {
    if (!company || !query.trim()) return;
    setLoading(true);
    setError(null);
    setResults(null);
    try {
      const response = await search({
        query: query.trim(),
        ticker: company,
        docType: documentType || undefined,
        asOf: asOf || undefined,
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

  function toggle(id: string) {
    onChange(selected.includes(id) ? selected.filter((item) => item !== id) : [...selected, id]);
  }

  return (
    <section className="eval-box">
      <h3>{language === "fr" ? "Ajouter les passages Gold par recherche" : "Add gold from search"}</h3>
      <p className="metadata">BM25 search uses the question’s date cutoff when provided.</p>
      <div className="eval-fields">
        <label>
          {language === "fr" ? "Entreprise" : "Company"}
          <select value={company} onChange={(event) => setCompany(event.target.value)}>
            <option value="">{language === "fr" ? "Sélectionner une entreprise" : "Select a company"}</option>
            {tickers.map((item) => (
              <option key={item.ticker} value={item.ticker}>
                {item.company_name ?? item.ticker} ({item.ticker})
              </option>
            ))}
          </select>
        </label>
        <label>
          {language === "fr" ? "Type de document" : "Document type"}
          <input value={documentType} onChange={(event) => setDocumentType(event.target.value)} placeholder={language === "fr" ? "Tous les types" : "All types"} />
        </label>
        <label>
          {common.searchTerms}
          <input value={query} onChange={(event) => setQuery(event.target.value)} />
        </label>
        <button type="button" className="search-button" disabled={loading || !company || !query.trim()} onClick={() => void findPassages()}>
          {loading ? common.searchingCorpus : common.findPassages}
        </button>
      </div>
      {error && <div className="alert alert-error" role="alert">{error}</div>}
      {results?.length === 0 && <p className="state">{common.noPassagesFound}</p>}
      {results?.map((result) => (
        <div className="passage-choice" key={result.doc_id}>
          <label>
            <input type="checkbox" checked={selected.includes(result.chunk_id)} disabled={excluded.includes(result.chunk_id)} onChange={() => toggle(result.chunk_id)} />
            {" "}Add passage {result.chunk_id}{excluded.includes(result.chunk_id) ? " (original gold)" : ""}
          </label>
          <p className="metadata">{result.doc_id} · {result.ticker} · {result.doc_type} · {result.language} · {result.page_number ? `Page ${result.page_number}` : result.section ?? "No page"}</p>
          <p>{result.snippet}</p>
          {result.source_link && <a href={result.source_link} target="_blank" rel="noreferrer">{language === "fr" ? "Ouvrir le document source complet" : "Open full source document"}</a>}
        </div>
      ))}
      {selected.length > 0 && (
        <div>
          <strong>{language === "fr" ? "Passages sélectionnés" : "Selected passages"}</strong>
          <ul>
            {selected.map((id) => (
              <li key={id}>{id} <button type="button" onClick={() => toggle(id)}>{language === "fr" ? "Retirer" : "Remove"}</button></li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
