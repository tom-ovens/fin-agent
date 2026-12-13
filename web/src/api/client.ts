import type {
  ChunkDetail,
  SearchMode,
  SearchResponse,
  TickerSummary,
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
