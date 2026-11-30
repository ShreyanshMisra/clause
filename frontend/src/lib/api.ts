// All requests go to /api/* on this origin (proxied to the backend; see
// next.config.ts). The session is an HttpOnly cookie the browser attaches
// automatically — no token is ever visible to JavaScript.
export const API_BASE = "/api";

export interface UploadResponse {
  file_id: string; filename: string; size: number;
  pii_redacted: Record<string, number>; message: string;
}
export interface StatusResponse {
  file_id: string; status: string; progress: number; message: string; filename?: string;
}
export interface BoundingRect {
  x1: number; y1: number; x2: number; y2: number; width: number; height: number; pageNumber: number;
}
export interface HighlightPosition {
  boundingRect: BoundingRect; rects: BoundingRect[]; pageWidth: number; pageHeight: number;
}
export interface Finding {
  id: string; page: number; quoted_text: string; category: string;
  severity: string; color: string; statute_citation: string | null; statute_id?: string;
  explanation: string; damages_estimate: number | null; position: HighlightPosition | null;
  legal_reasoning?: string; severity_rationale?: string; recommended_action?: string;
  confidence?: number; statute_quote?: string; damages_basis?: string;
}
export interface DocumentMetadata {
  parties: { landlord: string; tenant: string; property: string };
  monthlyRent: string; leaseTerm: string; securityDeposit: string;
}
export interface AnalysisResult {
  documentId: string;
  documentMetadata: DocumentMetadata;
  deidentificationSummary: { redactedEntities: Record<string, number>; totalRedacted?: number; method?: string };
  analysisSummary: { overallRisk: string; issuesFound: number; estimatedRecovery: string;
    topIssues: { title: string; severity: string; amount?: string }[] };
  highlights: Finding[];
}
export interface CaseSummary {
  id: string; filename: string; created_at: number; status: string;
  overall_risk: string | null; issues_found: number | null;
  estimated_recovery: string | null;
}

/** An API error carrying the HTTP status and the backend's `detail` message. */
export class ApiError extends Error {
  constructor(message: string, public status: number) { super(message); }
}

async function errorFrom(res: Response): Promise<ApiError> {
  const body = await res.json().catch(() => ({}));
  const detail = typeof body?.detail === "string" ? body.detail : null;
  const fallback = res.status >= 500 || res.status === 0
    ? "The server had a problem. Please try again in a moment."
    : `Request failed (HTTP ${res.status})`;
  return new ApiError(detail || fallback, res.status);
}

async function send(path: string, init?: RequestInit): Promise<Response> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, { credentials: "same-origin", ...init });
  } catch {
    throw new ApiError("Can't reach the server. It may be waking up; try again shortly.", 0);
  }
  if (!res.ok) throw await errorFrom(res);
  return res;
}

const json = <T>(path: string, init?: RequestInit) => send(path, init).then((r) => r.json() as Promise<T>);
const post = (body: unknown): RequestInit => ({
  method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
});

/** Trigger a browser download for a fetched PDF. */
export async function saveBlob(res: Response, filename: string): Promise<void> {
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export const api = {
  me: () => json<{ email: string | null }>("/me"),
  login: (email: string, password: string) => json<{ email: string }>("/login", post({ email, password })),
  register: (email: string, password: string) => json<{ email: string }>("/register", post({ email, password })),
  logout: () => send("/logout", { method: "POST" }),
  listCases: () => json<{ cases: CaseSummary[] }>("/cases").then((r) => r.cases),
  deleteCase: (file_id: string) => send(`/cases/${file_id}`, { method: "DELETE" }),
  upload: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return json<UploadResponse>("/upload", { method: "POST", body: fd });
  },
  analyze: (file_id: string) => json<{ status: string }>("/analyze", post({ file_id })),
  status: (file_id: string) => json<StatusResponse>(`/status/${file_id}`),
  document: (file_id: string) => json<AnalysisResult>(`/document/${file_id}`),
  /** Owner-scoped PDF as a blob URL for the viewer. Caller revokes it. */
  pdfObjectUrl: async (file_id: string): Promise<string> =>
    URL.createObjectURL(await (await send(`/pdf/${file_id}`)).blob()),
  report: (file_id: string) => send(`/report/${file_id}`),
  demandLetter: (file_id: string, sender: object, recipient: object) =>
    send("/demand-letter", post({ file_id, sender, recipient })),
  /** Ping the backend so a sleeping free-tier instance starts waking up. */
  health: () => send("/health").then((r) => r.json()),
};
