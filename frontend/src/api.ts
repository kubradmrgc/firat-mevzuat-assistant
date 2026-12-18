import { readEvents } from "./sse";

export interface Citation {
  number: number;
  document_id: number;
  title: string;
  label: string;
  heading: string;
  page: number;
  quote: string;
  url: string;
  publication_date: string;
  ocr: boolean;
  document_type?: string;
  /** Belge, yürürlüğü yetkili birimce teyit edilmemişler listesinde. */
  unconfirmed?: boolean;
}

export interface Answer {
  text: string;
  refused: boolean;
  conflict: boolean;
  citations: Citation[];
}

export type Stage = "queued" | "searching" | "writing";

export interface Progress {
  stage: Stage;
  ahead?: number;
}

const API_BASE = (import.meta.env.VITE_API_BASE as string | undefined) ?? "./api";
const CONNECTION_ERROR = "Asistana ulaşılamadı. İnternet bağlantınızı kontrol edip yeniden deneyin.";

export class AskError extends Error {}

/** Soruyu gönderir; aşamaları `onProgress` ile bildirir, denetlenmiş yanıtı döndürür. */
export async function ask(
  question: string,
  onProgress: (progress: Progress) => void,
  signal?: AbortSignal,
): Promise<Answer> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}/ask`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
      body: JSON.stringify({ question }),
      signal,
    });
  } catch (error) {
    if (signal?.aborted) throw error;
    throw new AskError(CONNECTION_ERROR);
  }
  if (!response.ok || !response.body) {
    const detail = await response.json().then((body) => body?.detail, () => null);
    throw new AskError(typeof detail === "string" ? detail : CONNECTION_ERROR);
  }
  for await (const { event, data } of readEvents(response.body)) {
    const payload = JSON.parse(data);
    if (event === "status") onProgress(payload as Progress);
    else if (event === "answer") return payload as Answer;
    else if (event === "error") throw new AskError(payload.message);
  }
  throw new AskError(CONNECTION_ERROR);
}
