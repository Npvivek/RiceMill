import createClient from "openapi-fetch";
import { createSupabaseBrowserClient } from "@/lib/supabase/client";
import type { components, paths } from "./schema";

export type Workspace = components["schemas"]["WorkspaceResponse"];
export type ImportSummary = components["schemas"]["ImportSummaryResponse"];
export type ImportPage = components["schemas"]["ImportPageResponse"];
export type ImportDetail = components["schemas"]["ImportDetailResponse"];
export type AnalysisRun = components["schemas"]["AnalysisRunResponse"];
export type AnalysisRunPage = components["schemas"]["AnalysisRunPageResponse"];
export type FindingEvidence = components["schemas"]["FindingEvidenceResponse"];
export type Conversation = components["schemas"]["ConversationResponse"];
export type ConversationList = components["schemas"]["ConversationListResponse"];
export type ExcludedSummaryItem = components["schemas"]["ExcludedSummaryItemResponse"];
export type LedgerSort = "date_desc" | "date_asc" | "amount_desc" | "amount_asc";
export type LedgerFilters = {
  q?: string;
  direction?: "income" | "expense";
  sheet?: string;
  sort?: LedgerSort;
};
type ImportError = components["schemas"]["ImportErrorResponse"];

export class ApiError extends Error {
  code?: string;
  status?: number;

  constructor(message: string, code?: string, status?: number) {
    super(message);
    this.name = "ApiError";
    this.code = code;
    this.status = status;
  }
}

function api() {
  const baseUrl = process.env.NEXT_PUBLIC_V2_API_URL;
  if (!baseUrl) throw new Error("The v2 API URL is not configured.");
  return createClient<paths>({ baseUrl });
}

export async function bearerToken(): Promise<string> {
  const { data, error } = await createSupabaseBrowserClient().auth.getSession();
  if (error || !data.session) throw error ?? new Error("Sign in to use the mill workspace.");
  return data.session.access_token;
}

export async function listV2Workspaces(): Promise<Workspace[]> {
  const { data, error } = await api().GET("/v2/workspaces", {
    headers: { Authorization: `Bearer ${await bearerToken()}` },
  });
  if (error || !data) throw new Error("Workspace request failed.");
  return data;
}

export async function getV2Workspace(workspaceId: string): Promise<Workspace> {
  const { data, error } = await api().GET("/v2/workspaces/{workspace_id}", {
    params: { path: { workspace_id: workspaceId } },
    headers: { Authorization: `Bearer ${await bearerToken()}` },
  });
  if (error || !data) throw new Error("Workspace request failed.");
  return data;
}

function toApiError(error: unknown, fallback: string, status?: number): ApiError {
  if (error && typeof error === "object") {
    if ("message" in error && typeof error.message === "string") {
      const code = "code" in error && typeof error.code === "string" ? error.code : undefined;
      return new ApiError(error.message, code, status);
    }
    if ("detail" in error) {
      const detail = error.detail;
      if (typeof detail === "string") return new ApiError(detail, undefined, status);
      if (detail && typeof detail === "object" && "message" in detail && typeof detail.message === "string") {
        const code = "code" in detail && typeof detail.code === "string" ? detail.code : undefined;
        return new ApiError(detail.message, code, status);
      }
    }
  }
  return new ApiError(fallback, undefined, status);
}

export async function listV2Imports(page = 1, pageSize = 20): Promise<ImportPage> {
  const { data, error, response } = await api().GET("/v2/imports", {
    params: { query: { page, page_size: pageSize } },
    headers: { Authorization: `Bearer ${await bearerToken()}` },
  });
  if (error || !data) throw toApiError(error, "Imports are unavailable.", response.status);
  return data;
}

export async function getV2Import(
  importId: string,
  page = 1,
  pageSize = 50,
  focusTransactionId?: string,
  filters?: LedgerFilters,
): Promise<ImportDetail> {
  const { data, error, response } = await api().GET("/v2/imports/{import_id}", {
    params: {
      path: { import_id: importId },
      query: {
        page,
        page_size: pageSize,
        focus_transaction_id: focusTransactionId,
        q: filters?.q || undefined,
        direction: filters?.direction || undefined,
        sheet: filters?.sheet || undefined,
        sort: filters?.sort || undefined,
      },
    },
    headers: { Authorization: `Bearer ${await bearerToken()}` },
  });
  if (error || !data) throw toApiError(error, "Import details are unavailable.", response.status);
  return data;
}

export async function createV2AnalysisRun(versionId: string): Promise<AnalysisRun> {
  const { data, error, response } = await api().POST("/v2/datasets/{version_id}/analysis-runs", {
    params: { path: { version_id: versionId } },
    headers: { Authorization: `Bearer ${await bearerToken()}` },
  });
  if (error || !data) throw toApiError(error, "Could not start analysis.", response.status);
  return data;
}

export async function getV2AnalysisRun(runId: string): Promise<AnalysisRun> {
  const { data, error, response } = await api().GET("/v2/analysis-runs/{run_id}", {
    params: { path: { run_id: runId } },
    headers: { Authorization: `Bearer ${await bearerToken()}` },
  });
  if (error || !data) throw toApiError(error, "Could not load analysis.", response.status);
  return data;
}

export async function listV2AnalysisRuns(versionId: string): Promise<AnalysisRunPage> {
  const { data, error, response } = await api().GET("/v2/analysis-runs", {
    params: { query: { dataset_version_id: versionId, page: 1, page_size: 20 } },
    headers: { Authorization: `Bearer ${await bearerToken()}` },
  });
  if (error || !data) throw toApiError(error, "Could not load insights.", response.status);
  return data;
}

export async function cancelV2AnalysisRun(runId: string): Promise<AnalysisRun> {
  const { data, error, response } = await api().POST("/v2/analysis-runs/{run_id}/cancel", {
    params: { path: { run_id: runId } },
    headers: { Authorization: `Bearer ${await bearerToken()}` },
  });
  if (error || !data) throw toApiError(error, "Could not cancel analysis.", response.status);
  return data;
}

export async function listV2Conversations(versionId: string): Promise<ConversationList> {
  const { data, error, response } = await api().GET("/v2/conversations", {
    params: { query: { dataset_version_id: versionId } },
    headers: { Authorization: `Bearer ${await bearerToken()}` },
  });
  if (error || !data) throw toApiError(error, "Could not load assistant history.", response.status);
  return data;
}

export async function createV2Conversation(versionId: string, mode: "chat" | "anomalies"): Promise<Conversation> {
  const { data, error, response } = await api().POST("/v2/conversations", {
    body: { dataset_version_id: versionId, mode },
    headers: { Authorization: `Bearer ${await bearerToken()}` },
  });
  if (error || !data) throw toApiError(error, "Could not start the assistant.", response.status);
  return data;
}

export async function getV2Conversation(threadId: string): Promise<Conversation> {
  const { data, error, response } = await api().GET("/v2/conversations/{thread_id}", {
    params: { path: { thread_id: threadId } },
    headers: { Authorization: `Bearer ${await bearerToken()}` },
  });
  if (error || !data) throw toApiError(error, "Could not load this conversation.", response.status);
  return data;
}

export async function sendV2Message(threadId: string, content: string): Promise<Conversation> {
  const { data, error, response } = await api().POST("/v2/conversations/{thread_id}/messages", {
    params: { path: { thread_id: threadId } }, body: { content },
    headers: { Authorization: `Bearer ${await bearerToken()}` },
  });
  if (error || !data) throw toApiError(error, "Could not send the message.", response.status);
  return data;
}

export async function uploadV2Import(
  file: File,
  onProgress: (percent: number) => void,
  onParsing: () => void,
): Promise<{ result: ImportSummary; duplicate: boolean }> {
  const token = await bearerToken();
  const baseUrl = process.env.NEXT_PUBLIC_V2_API_URL;
  if (!baseUrl) throw new Error("The v2 API URL is not configured.");
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${baseUrl.replace(/\/$/, "")}/v2/imports`);
    xhr.setRequestHeader("Authorization", `Bearer ${token}`);
    xhr.timeout = 180_000;
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress(Math.round(event.loaded / event.total * 100));
    };
    xhr.upload.onload = onParsing;
    xhr.onerror = () => reject(new Error("The upload could not reach the server. Please retry."));
    xhr.ontimeout = () => reject(new Error("The server took too long. Check imports before retrying."));
    xhr.onload = () => {
      let body: unknown;
      try {
        body = JSON.parse(xhr.responseText);
      } catch {
        reject(new Error("The server returned an unreadable response."));
        return;
      }
      if (xhr.status !== 200 && xhr.status !== 201) {
        reject(toApiError(body as ImportError, `Import failed (HTTP ${xhr.status}).`, xhr.status));
        return;
      }
      if (!body || typeof body !== "object" || !("id" in body) || typeof body.id !== "string") {
        reject(new Error("The server returned an invalid import record."));
        return;
      }
      resolve({ result: body as ImportSummary, duplicate: xhr.status === 200 });
    };
    const form = new FormData();
    form.append("file", file);
    xhr.send(form);
  });
}
