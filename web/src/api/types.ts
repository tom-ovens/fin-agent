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

export type EvalVariant =
  | "bm25"
  | "dense_small"
  | "hybrid_small"
  | "dense_large"
  | "hybrid_large";

export type VerdictName =
  | "gold OK"
  | "gold wrong"
  | "other passage also valid"
  | "question unclear"
  | "system failure";

export interface VerdictInput {
  question_id: string;
  verdict: VerdictName;
  notes: string;
  accepted_extra_gold_ids: string[];
  rejected_gold_ids: string[];
  reviewer: string;
}

export interface Verdict extends VerdictInput {
  timestamp: string;
}

export interface EvalQuestion {
  id: string;
  question: string;
  type: string;
  language: string;
  ticker: string;
  doc_type: string | null;
  as_of_date: string | null;
  answerable: boolean;
  original_gold_ids: string[];
  gold_chunk_ids: string[];
  reviewed: boolean;
  latest_verdict: Verdict | null;
}

export interface NewQuestion {
  question: string;
  type: string;
  language: string;
  ticker: string;
  doc_type: string | null;
  as_of_date: string | null;
  answerable: boolean;
  gold_chunk_ids: string[];
}

export interface EvalQuestionsResponse {
  questions: EvalQuestion[];
  total: number;
  reviewed: number;
  unavailable_for_filter: string[];
}

export interface EvalResult extends SearchResult {
  gold_hit: boolean;
  equivalent_reason: string | null;
}

export interface VariantResult {
  variant: EvalVariant;
  model_id: string | null;
  filtered_chunks: number;
  vectorized_chunks: number | null;
  available: boolean;
  warnings: string[];
  results: EvalResult[];
}

export interface EvalQuestionDetail {
  question: EvalQuestion;
  gold: ChunkDetail[];
  missing_gold_ids: string[];
  variants: VariantResult[];
}

export interface MetricValues {
  n: number;
  hit1: number | null;
  recall5: number | null;
  recall10: number | null;
  mrr: number | null;
}

export interface VariantMetrics {
  variant: EvalVariant;
  overall: MetricValues;
  by_type: Record<string, MetricValues>;
  by_language: Record<string, MetricValues>;
  unavailable_question_ids: string[];
  missing_gold_question_ids: string[];
  filtered_chunks: number;
  vectorized_chunks: number | null;
}

export interface EvalMetricsResponse {
  notice: string;
  variants: VariantMetrics[];
}
