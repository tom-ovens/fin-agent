import { useEffect, useMemo, useState } from "react";
import { getChunk, getTickers, search } from "./api/client";
import EvaluationPage from "./EvaluationPage";
import AssistantPage from "./AssistantPage";
import type {
  ChunkDetail,
  SearchMode,
  SearchResponse,
  SearchResult,
  TickerSummary,
} from "./api/types";

interface FullTextState {
  chunkId: string;
  detail: ChunkDetail | null;
  loading: boolean;
  error: string | null;
}

export default function App() {
  const [page, setPage] = useState<"assistant" | "search" | "evaluation">("assistant");

  return (
    <>
      <nav className="main-nav" aria-label="Main navigation">
        <button type="button" aria-current={page === "assistant" ? "page" : undefined} onClick={() => setPage("assistant")}>Assistant</button>
        <button type="button" aria-current={page === "search" ? "page" : undefined} onClick={() => setPage("search")}>
          Search
        </button>
        <button type="button" aria-current={page === "evaluation" ? "page" : undefined} onClick={() => setPage("evaluation")}>
          Evaluation
        </button>
      </nav>
      {page === "assistant" && <AssistantPage />}
      {page === "search" && <SearchPage />}
      {page === "evaluation" && <EvaluationPage />}
    </>
  );
}

function SearchPage() {
  const [tickers, setTickers] = useState<TickerSummary[]>([]);
  const [selectedTicker, setSelectedTicker] = useState("");
  const [query, setQuery] = useState("");
  const [documentType, setDocumentType] = useState("");
  const [mode, setMode] = useState<SearchMode>("bm25");
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [response, setResponse] = useState<SearchResponse | null>(null);
  const [fullText, setFullText] = useState<FullTextState | null>(null);

  useEffect(() => {
    let active = true;
    getTickers()
      .then((items) => {
        if (!active) return;
        setTickers(items);
        setSelectedTicker(items[0]?.ticker ?? "");
      })
      .catch((error: unknown) => {
        if (!active) return;
        setLoadError(
          `Unable to load companies. Make sure the backend is running and open the frontend at http://localhost:5173. ${
            error instanceof Error ? error.message : ""
          }`,
        );
      });
    return () => {
      active = false;
    };
  }, []);

  const documentTypes = useMemo(() => {
    const ticker = tickers.find((item) => item.ticker === selectedTicker);
    return ticker?.document_types ?? [];
  }, [selectedTicker, tickers]);

  async function runSearch() {
    if (!selectedTicker || !query.trim()) return;
    setLoading(true);
    setLoadError(null);
    setResponse(null);
    setFullText(null);
    try {
      const result = await search({
        query: query.trim(),
        ticker: selectedTicker,
        docType: documentType || undefined,
        mode,
        k: 5,
      });
      setResponse(result);
    } catch (error: unknown) {
      setLoadError(
        error instanceof Error ? error.message : "Search request failed.",
      );
    } finally {
      setLoading(false);
    }
  }

  async function showFullText(result: SearchResult) {
    setFullText({
      chunkId: result.chunk_id,
      detail: null,
      loading: true,
      error: null,
    });
    try {
      const detail = await getChunk(result.chunk_id);
      setFullText({
        chunkId: result.chunk_id,
        detail,
        loading: false,
        error: null,
      });
    } catch (error: unknown) {
      setFullText({
        chunkId: result.chunk_id,
        detail: null,
        loading: false,
        error:
          error instanceof Error ? error.message : "Unable to load full text.",
      });
    }
  }

  return (
    <main className="page">
      <header className="header">
        <p className="eyebrow">fin-agent</p>
        <h1>Document search</h1>
      </header>

      <section className="search-panel" aria-label="Search">
        <label>
          Company
          <select
            value={selectedTicker}
            onChange={(event) => {
              setSelectedTicker(event.target.value);
              setDocumentType("");
            }}
          >
            {tickers.map((ticker) => (
              <option key={ticker.ticker} value={ticker.ticker}>
                {ticker.company_name ?? ticker.ticker} ({ticker.ticker})
              </option>
            ))}
          </select>
        </label>

        <label>
          Question
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") void runSearch();
            }}
            placeholder="Example: 2025 revenue"
          />
        </label>

        <label>
          Document type
          <select
            value={documentType}
            onChange={(event) => setDocumentType(event.target.value)}
          >
            <option value="">All types</option>
            {documentTypes.map((type) => (
              <option key={type} value={type}>
                {type}
              </option>
            ))}
          </select>
        </label>

        <label>
          Search mode
          <select
            value={mode}
            onChange={(event) => setMode(event.target.value as SearchMode)}
          >
            <option value="bm25">BM25</option>
            <option value="dense">Dense</option>
            <option value="hybrid">Hybrid</option>
          </select>
        </label>

        <p className="mode-note">
          Dense and hybrid only cover a pilot subset of the corpus.
        </p>

        <button
          className="search-button"
          type="button"
          onClick={() => void runSearch()}
          disabled={loading || !selectedTicker || !query.trim()}
        >
          {loading ? "Searching..." : "Search"}
        </button>
      </section>

      {loadError && (
        <div className="alert alert-error" role="alert">
          {loadError}
        </div>
      )}

      {response?.warnings.map((warning) => (
        <div className="alert" role="status" key={warning}>
          {warning}
        </div>
      ))}

      {loading && <p className="state">Searching the corpus...</p>}

      {response && !loading && response.results.length === 0 && (
        <p className="state">No passages matched this query.</p>
      )}

      {response && (
        <section className="results" aria-live="polite">
          <h2>{response.results.length} result(s)</h2>
          {response.results.map((result) => (
            <ResultCard
              key={result.chunk_id}
              result={result}
              fullText={fullText?.chunkId === result.chunk_id ? fullText : null}
              onShowFullText={() => void showFullText(result)}
            />
          ))}
        </section>
      )}
    </main>
  );
}

interface ResultCardProps {
  result: SearchResult;
  fullText: FullTextState | null;
  onShowFullText: () => void;
}

function ResultCard({
  result,
  fullText,
  onShowFullText,
}: ResultCardProps) {
  const displayDate = result.published_at
    ? new Date(result.published_at).toLocaleDateString()
    : "Date unavailable";

  return (
    <article className="result-card">
      <div className="result-heading">
        <div>
          <h3>{result.title ?? result.doc_id}</h3>
          <p className="metadata">
            {result.ticker} · {result.doc_type} · {displayDate} ·{" "}
            {result.page_number ? `Page ${result.page_number}` : "No page"} ·{" "}
            {result.language}
          </p>
        </div>
        {result.also_in.length > 0 && (
          <span className="badge">also in {result.also_in.length} filing(s)</span>
        )}
      </div>

      <p className="snippet">{result.snippet}</p>

      <dl className="scores">
        <div>
          <dt>Score</dt>
          <dd>{result.score.toFixed(4)}</dd>
        </div>
        <div>
          <dt>BM25 rank</dt>
          <dd>{result.bm25_rank ?? "n/a"}</dd>
        </div>
        <div>
          <dt>Dense rank</dt>
          <dd>{result.dense_rank ?? "n/a"}</dd>
        </div>
      </dl>

      <div className="actions">
        <button type="button" onClick={onShowFullText}>
          {fullText?.loading ? "Loading..." : "Show full text"}
        </button>
        {result.source_link && (
          <a href={result.source_link} target="_blank" rel="noreferrer">
            Open source document
          </a>
        )}
      </div>

      {fullText?.error && (
        <div className="alert alert-error" role="alert">
          {fullText.error}
        </div>
      )}
      {fullText?.detail && (
        <div className="full-text">
          <h4>Full passage</h4>
          <p>{fullText.detail.text}</p>
        </div>
      )}
    </article>
  );
}
