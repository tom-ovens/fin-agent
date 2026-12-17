import type {
  ChunkDetail,
  EvalMetricsResponse,
  EvalQuestion,
  EvalQuestionDetail,
  EvalQuestionsResponse,
  EvalVariant,
  NewQuestion,
  SearchMode,
  SearchResponse,
  TickerSummary,
  Verdict,
  VerdictInput,
  Pool,
  PoolProgress,
  NextPassage,
  JudgmentInput,
  Judgment,
  PooledMetrics,
  QuickReviewNext,
  AssistantResponse,
  AssistantTicker,
  CompanyPriceHistory,
  GoldCandidateReview,
  GoldCandidateReviewInput,
  GoldCandidatesResponse,
} from "./types";

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000";

async function readJson<T>(response: Response): Promise<T> {
  if (!response.ok) {
    const body = await response.text();
    throw new Error(body || `Request failed with status ${response.status}`);
  }
  return (await response.json()) as T;
}

export async function getTickers(): Promise<TickerSummary[]> {
  const response = await fetch(`${API_BASE_URL}/tickers`);
  return readJson<TickerSummary[]>(response);
}

export async function askAssistant(options: {
  ticker: string; question: string; as_of: string; generate: boolean; language?: "en" | "fr";
}): Promise<AssistantResponse> {
  return readJson<AssistantResponse>(await fetch(`${API_BASE_URL}/assistant/answer`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(options),
  }));
}

export async function getAssistantTickers(): Promise<AssistantTicker[]> {
  return readJson<AssistantTicker[]>(await fetch(`${API_BASE_URL}/assistant/tickers`));
}

export async function getAssistantStatus(): Promise<{ latest_price_date: string | null }> {
  return readJson<{ latest_price_date: string | null }>(
    await fetch(`${API_BASE_URL}/assistant/status`),
  );
}

export async function getCompanyPriceHistory(ticker: string, asOf: string): Promise<CompanyPriceHistory> {
  const params = new URLSearchParams({ ticker, as_of: asOf });
  return readJson<CompanyPriceHistory>(await fetch(`${API_BASE_URL}/assistant/price-history?${params}`));
}

export async function getDailyBrief(date: string, language: "en" | "fr" = "en"): Promise<AssistantResponse> {
  return readJson<AssistantResponse>(await fetch(`${API_BASE_URL}/assistant/brief`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ date, generate: true, language }),
  }));
}

export interface SearchOptions {
  query: string;
  ticker: string;
  docType?: string;
  asOf?: string;
  mode: SearchMode;
  k?: number;
}

export async function search(options: SearchOptions): Promise<SearchResponse> {
  const params = new URLSearchParams({
    q: options.query,
    ticker: options.ticker,
    mode: options.mode,
    k: String(options.k ?? 5),
  });
  if (options.docType) {
    params.set("doc_type", options.docType);
  }
  if (options.asOf) {
    params.set("as_of", options.asOf);
  }

  const response = await fetch(`${API_BASE_URL}/search?${params.toString()}`);
  return readJson<SearchResponse>(response);
}

export async function getChunk(chunkId: string): Promise<ChunkDetail> {
  const response = await fetch(
    `${API_BASE_URL}/chunks/${encodeURIComponent(chunkId)}`,
  );
  return readJson<ChunkDetail>(response);
}

export interface EvalFilters {
  reviewed?: boolean;
  emptyGold?: boolean;
  type?: string;
  language?: string;
  failing?: boolean;
  variant?: EvalVariant;
}

export async function getEvalQuestions(filters: EvalFilters): Promise<EvalQuestionsResponse> {
  const params = new URLSearchParams();
  if (filters.reviewed !== undefined) params.set("reviewed", String(filters.reviewed));
  if (filters.emptyGold !== undefined) params.set("empty_gold", String(filters.emptyGold));
  if (filters.type) params.set("type", filters.type);
  if (filters.language) params.set("language", filters.language);
  if (filters.failing) params.set("failing", "true");
  if (filters.variant) params.set("variant", filters.variant);
  const controller = new AbortController();
  const timeout = filters.failing
    ? undefined
    : window.setTimeout(() => controller.abort(), 15000);
  try {
    const response = await fetch(`${API_BASE_URL}/eval/questions?${params}`, {
      signal: controller.signal,
    });
    if (response.status === 404) {
      throw new Error(
        "The running backend does not have the evaluation API. Restart it with `uv run finagent serve` from the project root.",
      );
    }
    return await readJson<EvalQuestionsResponse>(response);
  } catch (error: unknown) {
    if (controller.signal.aborted) {
      throw new Error("Loading questions timed out. Check that the backend is running, then retry.");
    }
    if (error instanceof TypeError) {
      throw new Error("Cannot reach the backend. Start it with `uv run finagent serve` and open http://localhost:5173.");
    }
    throw error;
  } finally {
    if (timeout !== undefined) window.clearTimeout(timeout);
  }
}

export async function getEvalQuestion(
  id: string,
  variants: EvalVariant[],
): Promise<EvalQuestionDetail> {
  const params = new URLSearchParams({ variants: variants.join(",") });
  return readJson<EvalQuestionDetail>(
    await fetch(`${API_BASE_URL}/eval/questions/${encodeURIComponent(id)}?${params}`),
  );
}

export async function saveVerdict(verdict: VerdictInput): Promise<Verdict> {
  return readJson<Verdict>(
    await fetch(`${API_BASE_URL}/eval/verdicts`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(verdict),
    }),
  );
}

export async function generateGoldCandidates(questionId: string): Promise<GoldCandidatesResponse> {
  return readJson<GoldCandidatesResponse>(
    await fetch(`${API_BASE_URL}/eval/gold-candidates/${encodeURIComponent(questionId)}`, {
      method: "POST",
    }),
  );
}

export async function saveGoldCandidateReview(
  review: GoldCandidateReviewInput,
): Promise<GoldCandidateReview> {
  return readJson<GoldCandidateReview>(
    await fetch(`${API_BASE_URL}/eval/gold-candidates/reviews`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(review),
    }),
  );
}

export async function createEvalQuestion(question: NewQuestion): Promise<EvalQuestion> {
  return readJson<EvalQuestion>(
    await fetch(`${API_BASE_URL}/eval/questions`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(question),
    }),
  );
}

export async function getEvalMetrics(variants: EvalVariant[]): Promise<EvalMetricsResponse> {
  const params = new URLSearchParams({ variants: variants.join(",") });
  return readJson<EvalMetricsResponse>(
    await fetch(`${API_BASE_URL}/eval/legacy-metrics?${params}`),
  );
}

export async function getPoolProgress(): Promise<PoolProgress[]> {
  return readJson<PoolProgress[]>(await fetch(`${API_BASE_URL}/eval/progress`));
}

export async function createQuickReview(): Promise<void> {
  const response = await fetch(`${API_BASE_URL}/eval/quick-review`, { method: "POST" });
  await readJson<unknown>(response);
}

export async function getQuickReview(skipped: string[]): Promise<QuickReviewNext | null> {
  const params = new URLSearchParams();
  skipped.forEach((value) => params.append("skip", value));
  return readJson<QuickReviewNext | null>(
    await fetch(`${API_BASE_URL}/eval/quick-review/next?${params}`),
  );
}

export async function buildPool(id: string, variants: EvalVariant[], depth: number): Promise<Pool> {
  return readJson<Pool>(
    await fetch(`${API_BASE_URL}/eval/pools/${encodeURIComponent(id)}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ variants, depth }),
    }),
  );
}

export async function addManualPassage(id: string, chunkId: string): Promise<Pool> {
  return readJson<Pool>(
    await fetch(`${API_BASE_URL}/eval/pools/${encodeURIComponent(id)}/manual`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ chunk_id: chunkId }),
    }),
  );
}

export async function getNextPassage(id: string, skipped: string[]): Promise<NextPassage> {
  const params = new URLSearchParams({ question_id: id });
  skipped.forEach((hash) => params.append("skip", hash));
  return readJson<NextPassage>(await fetch(`${API_BASE_URL}/eval/judging/next?${params}`));
}

export async function saveJudgment(judgment: JudgmentInput): Promise<Judgment> {
  return readJson<Judgment>(
    await fetch(`${API_BASE_URL}/eval/judgments`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(judgment),
    }),
  );
}

export async function getPooledMetrics(variants: EvalVariant[]): Promise<PooledMetrics> {
  const params = new URLSearchParams({ variants: variants.join(",") });
  return readJson<PooledMetrics>(await fetch(`${API_BASE_URL}/eval/metrics?${params}`));
}
