import type { EvidenceSource } from "./types";
import type { ChatMessage, Thread, UploadedDocument, User } from "./types";

const API_BASE = (import.meta.env.VITE_API_URL ?? "").replace(/\/$/, "");

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (!(init.body instanceof FormData) && init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
    credentials: "include",
  });

  if (!response.ok) {
    let message = "Something went wrong. Please try again.";
    try {
      const payload = (await response.json()) as { detail?: string; message?: string };
      message = payload.detail || payload.message || message;
    } catch {
      // Keep the safe generic message when the server did not return JSON.
    }
    throw new ApiError(message, response.status);
  }

  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export const api = {
  health: () => request<{ status: string }>("/health"),
  me: () => request<{ user: User }>("/api/auth/me"),
  login: (email: string, password: string) =>
    request<{ user: User }>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  register: (fullName: string, email: string, password: string) =>
    request<{ user: User }>("/api/auth/register", {
      method: "POST",
      body: JSON.stringify({ full_name: fullName, email, password }),
    }),
  logout: () => request<{ ok: boolean }>("/api/auth/logout", { method: "POST" }),
  threads: async () => (await request<{ threads: Thread[] }>("/api/threads")).threads,
  createThread: async () =>
    (await request<{ thread: Thread }>("/api/threads", { method: "POST" })).thread,
  messages: async (threadId: string) =>
    (await request<{ messages: ChatMessage[] }>(`/api/threads/${encodeURIComponent(threadId)}/messages`)).messages,
  documents: async (threadId: string) =>
    (await request<{ documents: UploadedDocument[] }>(
      `/api/threads/${encodeURIComponent(threadId)}/documents`,
    )).documents,
  uploadDocuments: (threadId: string, files: File[]) => {
    const form = new FormData();
    files.forEach((file) => form.append("files", file));
    return request<{ documents: Record<string, { pages?: number; chunks?: number; duplicate?: boolean }> }>(
      `/api/threads/${encodeURIComponent(threadId)}/documents`,
      { method: "POST", body: form },
    );
  },
  deleteDocument: (threadId: string, documentId: string) =>
    request<{ ok: boolean }>(
      `/api/threads/${encodeURIComponent(threadId)}/documents/${encodeURIComponent(documentId)}`,
      { method: "DELETE" },
    ),
  deleteThread: (threadId: string) =>
    request<{ ok: boolean }>(`/api/threads/${encodeURIComponent(threadId)}`, { method: "DELETE" }),
};

export async function streamChat(
  threadId: string,
  message: string,
  onToken: (token: string) => void,
  onSources?: (sources: EvidenceSource[]) => void,
): Promise<void> {
  const response = await fetch(
    `${API_BASE}/api/threads/${encodeURIComponent(threadId)}/messages/stream`,
    {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
      body: JSON.stringify({ message }),
    },
  );

  if (!response.ok) {
    let detail = "Could not send your message.";
    try {
      const payload = (await response.json()) as { detail?: string };
      detail = payload.detail || detail;
    } catch {
      // Keep the default error.
    }
    throw new ApiError(detail, response.status);
  }
  if (!response.body) throw new Error("Streaming is not supported by this browser.");

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let completed = false;

  const processEvent = (raw: string) => {
    const lines = raw.split("\n");
    const eventName = lines.find((line) => line.startsWith("event:"))?.slice(6).trim();
    const dataLine = lines.find((line) => line.startsWith("data:"))?.slice(5).trim();
    if (!dataLine) return;
    const payload = JSON.parse(dataLine) as { content?: string; message?: string } | EvidenceSource[];
    if (eventName === "sources" && Array.isArray(payload)) onSources?.(payload);
    if (eventName === "token" && !Array.isArray(payload) && payload.content) onToken(payload.content);
    if (eventName === "error" && !Array.isArray(payload)) throw new Error(payload.message || "The assistant could not finish.");
    if (eventName === "done") completed = true;
  };

  try {
    while (true) {
      const { value, done } = await reader.read();
      buffer += decoder.decode(value ?? new Uint8Array(), { stream: !done });
      const events = buffer.split("\n\n");
      buffer = events.pop() ?? "";
      events.forEach(processEvent);
      if (done) break;
    }
    if (!completed) throw new Error("The response stream ended unexpectedly. Please retry.");
  } finally {
    reader.releaseLock();
  }
}

export function apiAssetUrl(path: string): string {
  return `${API_BASE}${path}`;
}
