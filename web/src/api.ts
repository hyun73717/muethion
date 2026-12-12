import type { CaseInfo, ConceptStep, Level, ScenePayload, ToolCall } from "./types";

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  if (!res.ok) {
    let detail = `${res.status}`;
    try {
      const body = await res.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      /* 본문 없음 */
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

const post = <T>(path: string, body?: unknown) =>
  req<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });

export const api = {
  cases: () => req<CaseInfo[]>("/api/cases"),
  newSession: (case_id: string | null, level: Level) =>
    post<{ id: string; scene: ScenePayload }>("/api/sessions", { case_id, level }),
  send: (sid: string, text: string, image?: { base64: string; mediaType: string }) =>
    post<{ text: string; tool_calls: ToolCall[]; scene: ScenePayload; stop_reason: string }>(
      `/api/sessions/${sid}/messages`,
      { text, image_base64: image?.base64, media_type: image?.mediaType },
    ),
  setInput: (sid: string, name: string, value: string) =>
    post<{ scene: ScenePayload; recomputed: { name: string; before?: string; after?: string }[] }>(
      `/api/sessions/${sid}/inputs`,
      { name, value },
    ),
  loadReference: (sid: string) => post<{ scene: ScenePayload; added: string[] }>(`/api/sessions/${sid}/reference`),
  conceptPath: (sid: string, conceptId: string) =>
    req<{ path: ConceptStep[] }>(`/api/sessions/${sid}/concepts/${conceptId}`),
  save: (sid: string) => post<{ path: string }>(`/api/sessions/${sid}/save`),
};
