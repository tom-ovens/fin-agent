export type SearchMode = "bm25" | "dense" | "hybrid";

export interface TickerSummary {
  ticker: string;
  company_name: string | null;
  document_count: number;
  passage_count: number;
  document_types: string[];
}

export interface AssistantEvidence {
  id: string;
  kind: "price" | "factor" | "news" | "filing";
  ticker: string;
  company_name: string | null;
  title: string;
  text: string;
  truncated: boolean;
  published_at: string | null;
  source_link: string | null;
  date_estimated: boolean | null;
  related_tickers: string[];
  source_name: string | null;
  publisher: string | null;
  metadata_only: boolean;
}

export interface AssistantTicker {
  ticker: string;
  company_name: string;
}

export interface CompanyPriceHistory {
  ticker: string;
  company_name: string;
  start: string;
  end: string;
  history: { date: string; close: number }[];
  change: number | null;
  z_score: number | null;
  warnings: string[];
}

export interface AssistantResponse {
  status: "evidence_only" | "generated" | "insufficient_evidence";
  statements: { text: string; source_ids: string[] }[];
  news_statements: { text: string; source_ids: string[] }[];
  news_unsummarized_ids: string[];
  evidence: AssistantEvidence[];
  warnings: string[];
  model: string | null;
  usage: { input_tokens: number; output_tokens: number } | null;
  provider_exchange: { request_body: string; response_body: string } | null;
  news_provider_exchanges: { request_body: string; response_body: string }[];
  requested_date: string | null;
  effective_date: string | null;
  news_coverage: {
    date: string;
    status: "full" | "partial" | "none";
    ingested_at: string | null;
    successful_sources: string[];
    failed_sources: string[];
    detail: string | null;
  } | null;
  brief: {
    movers: {
      ticker: string;
      company_name: string;
      change_percent: number;
      close: number;
      z_score: number | null;
      is_focus: boolean;
      price_evidence_id: string;
      related_evidence_ids: string[];
    }[];
    market_news_ids: string[];
    factors: {
      factor: string;
      symbol: string;
      description: string;
      unit: string;
      close: number | null;
      as_of: string | null;
      change: number | null;
      change_unit: "percent" | "basis_points";
      z_score: number | null;
      evidence_id: string | null;
    }[];
    cac40_history_start: string | null;
    cac40_history: { date: string; close: number }[];
  } | null;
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

export type GoldCandidateStatus = "accepted" | "rejected" | "unclear";

export interface GoldCandidate {
  chunk_id: string;
  passage: ChunkDetail;
  ranks: Partial<Record<EvalVariant, number>>;
  scores: Partial<Record<EvalVariant, number>>;
  warnings: string[];
  status: GoldCandidateStatus | null;
}

export interface GoldCandidatesResponse {
  candidates: GoldCandidate[];
  warnings: string[];
  corpus_chunk_count: number;
  corpus_filing_count: number;
  corpus_news_count: number;
  start_year: number | null;
  end_year: number | null;
  expected_period: string | null;
}

export interface GoldCandidateReviewInput {
  question_id: string;
  chunk_id: string;
  status: GoldCandidateStatus;
  notes: string;
  reviewer: string;
}

export interface GoldCandidateReview extends GoldCandidateReviewInput {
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

export type RelevanceLabel = "yes" | "partial" | "no" | "wrong_scope";
export interface PoolCoverage {
  depth: number;
  filtered_chunks: number;
  vectorized_chunks: number | null;
  available: boolean;
  warnings: string[];
}
export interface Pool {
  pool_id: string;
  question_id: string;
  variants: Record<string, PoolCoverage>;
  candidates: { content_hash: string; chunk_id: string }[];
  warnings: string[];
}
export interface PoolProgress {
  question: EvalQuestion;
  pool_id: string | null;
  judged: number;
  total: number;
}
export interface NextPassage {
  pool_id: string;
  judged: number;
  total: number;
  content_hash: string | null;
  passage: ChunkDetail | null;
  source: "pool" | "manual" | null;
}
export interface QuickReviewNext {
  total: number;
  judged: number;
  seconds_per_passage: number;
  question: EvalQuestion | null;
  content_hash: string | null;
  skip_token: string | null;
  passage: ChunkDetail | null;
  source: "pool" | "manual" | null;
}
export interface JudgmentInput {
  question_id: string;
  content_hash: string;
  chunk_id: string;
  label: RelevanceLabel | null;
  notes: string;
  source: "pool" | "manual";
  reviewer: string;
}
export interface Judgment extends JudgmentInput {
  timestamp: string;
}
export interface PooledScore {
  n: number;
  n5: number;
  n10: number;
  relevant_n5: number;
  relevant_n10: number;
  hit1: number | null;
  precision5: number | null;
  precision10: number | null;
  recall5: number | null;
  recall10: number | null;
  mrr: number | null;
  ndcg10: number | null;
  unjudged5: number | null;
  unjudged10: number | null;
}
export interface PooledScoreGroup {
  overall: PooledScore;
  by_type: Record<string, PooledScore>;
  by_language: Record<string, PooledScore>;
}
export interface PooledMetrics {
  notice: string;
  variants: {
    variant: EvalVariant;
    strict: PooledScoreGroup;
    lenient: PooledScoreGroup;
    coverage: Record<string, PoolCoverage>;
    pool_ids: Record<string, string>;
    abstention: Record<string, { question_id: string; top_score: number | null; unjudged: number }[]>;
    missing_question_ids: string[];
  }[];
}
