export type SearchMode = "bm25" | "dense" | "hybrid";

export interface TickerSummary {
  ticker: string;
  company_name: string | null;
  document_count: number;
  passage_count: number;
  document_types: string[];
}

export interface Alias {
  filing_id: string;
  source_url: string;
}

export interface SearchResult {
  chunk_id: string;
  doc_id: string;
  ticker: string;
  doc_type: string;
  source_type: string;
  title: string | null;
  published_at: string | null;
  page_number: number | null;
  section: string | null;
  language: string;
  score: number;
  bm25_rank: number | null;
  dense_rank: number | null;
  snippet: string;
  has_full_text: boolean;
  source_url: string;
  source_link: string;
  also_in: Alias[];
}

export interface SearchResponse {
  query: string;
  ticker: string;
  mode: SearchMode;
  requested_mode: SearchMode;
  warnings: string[];
  vectorized_tickers: number;
  vectorized_passages: number;
  results: SearchResult[];
}

export interface ChunkDetail {
  chunk_id: string;
  doc_id: string;
  ticker: string;
  doc_type: string;
  source_type: string;
  title: string | null;
  published_at: string | null;
  page_number: number | null;
  section: string | null;
  language: string;
  text: string;
  source_url: string;
  source_link: string;
  also_in: Alias[];
}
