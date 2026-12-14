import type {
  AssistantAskRequest,
  AssistantAskResponse,
  CompareRequest,
  CompareResponse,
  DashboardStatsResponse,
  DeleteDocumentResponse,
  DocumentChunksResponse,
  DocumentDetailResponse,
  DocumentPageResponse,
  DocumentResponse,
  HealthResponse,
  QAHistoryItem,
} from "@/types/api";

const API_BASE =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") || "http://127.0.0.1:8000/api/v1";

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    cache: "no-store",
  });

  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      if (typeof data?.detail === "string") {
        detail = data.detail;
      }
    } catch {
      // ignore non-JSON error bodies
    }
    throw new ApiError(detail, res.status);
  }

  return (await res.json()) as T;
}

export function getHealth(): Promise<HealthResponse> {
  return requestJson<HealthResponse>("/health");
}

export function getDashboardStats(): Promise<DashboardStatsResponse> {
  return requestJson<DashboardStatsResponse>("/dashboard/stats");
}

export function listDocuments(): Promise<DocumentResponse[]> {
  return requestJson<DocumentResponse[]>("/documents");
}

export function getDocumentDetail(docId: string): Promise<DocumentDetailResponse> {
  return requestJson<DocumentDetailResponse>(`/documents/${docId}`);
}

export function getDocumentPage(
  docId: string,
  pageNumber: number
): Promise<DocumentPageResponse> {
  return requestJson<DocumentPageResponse>(`/documents/${docId}/pages/${pageNumber}`);
}

export function getDocumentChunks(
  docId: string,
  limit = 50,
  offset = 0
): Promise<DocumentChunksResponse> {
  return requestJson<DocumentChunksResponse>(
    `/documents/${docId}/chunks?limit=${limit}&offset=${offset}`
  );
}

export async function uploadDocument(
  file: File,
  options?: { title?: string; drugName?: string }
): Promise<DocumentResponse> {
  const formData = new FormData();
  formData.append("file", file);
  if (options?.title?.trim()) {
    formData.append("title", options.title.trim());
  }
  if (options?.drugName?.trim()) {
    formData.append("drug_name", options.drugName.trim());
  }

  return requestJson<DocumentResponse>("/documents/upload", {
    method: "POST",
    body: formData,
  });
}

export function deleteDocument(docId: string): Promise<DeleteDocumentResponse> {
  return requestJson<DeleteDocumentResponse>(`/documents/${docId}`, {
    method: "DELETE",
  });
}

export function askAssistant(payload: AssistantAskRequest): Promise<AssistantAskResponse> {
  return requestJson<AssistantAskResponse>("/assistant/ask", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function getAssistantHistory(limit = 20): Promise<QAHistoryItem[]> {
  return requestJson<QAHistoryItem[]>(`/assistant/history?limit=${limit}`);
}

export function compareDocuments(payload: CompareRequest): Promise<CompareResponse> {
  return requestJson<CompareResponse>("/compare", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function getRecentComparisons(limit = 10): Promise<CompareResponse[]> {
  return requestJson<CompareResponse[]>(`/comparisons?limit=${limit}`);
}
