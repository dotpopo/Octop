import { getAuthToken, request } from "../../../../api/request";
import { getApiUrl } from "../../../../api/config";
import type { ShareCandidate } from "./selection";

export interface ShareUser {
  id: number;
  username: string;
  display_name: string;
  avatar_url?: string | null;
}

export interface CreateShareBody {
  thread_id: string;
  agent_id: string;
  anchor_message_id: string;
  anchor_seq?: number;
  selected_seqs: number[];
  title?: string;
  is_public: boolean;
  allowed_user_ids: number[];
  include_process?: boolean;
}

export interface ShareSummary {
  share_id: string;
  thread_id: string;
  anchor_message_id: string;
  anchor_seq: number;
  title: string;
  is_public: boolean;
  allowed_user_ids: number[];
  revoked_at: number | null;
  created_at: number;
  message_count: number;
  process_event_count: number;
  url?: string;
}

export interface CreatedShare {
  share_id: string;
  url: string;
  is_public: boolean;
}

export interface CandidatesResponse {
  anchor_seq: number;
  candidates: ShareCandidate[];
  max_selected: number;
  total_prefix: number;
  truncated: boolean;
}

export interface UsersResponse {
  users: ShareUser[];
}

export interface SharesResponse {
  shares: ShareSummary[];
}

export type ShareBlock = { type: string; [key: string]: unknown };

export interface ShareDocumentMessage {
  seq: number;
  message_id: string;
  role: string;
  timestamp: number;
  blocks: ShareBlock[];
}

export interface ShareProcessEvent {
  event_id: string;
  seq: number;
  ts: number;
  kind: string;
  turn_id: string;
  is_error: boolean;
  summary: string;
  payload: Record<string, unknown>;
}

export interface ShareDocument {
  schema: number;
  thread: {
    thread_id: string;
    title: string;
    agent_id: string;
    agent_name: string;
  };
  anchor: { seq: number; message_id: string };
  created_at: number;
  messages: ShareDocumentMessage[];
  process_events: ShareProcessEvent[];
  stats: {
    message_count: number;
    stored_row_count?: number;
    include_process?: boolean;
    omitted_messages?: number;
    tool_use_count: number;
    tool_result_count: number;
    thinking_count: number;
    process_event_count: number;
  };
}

export type PublicShareResult =
  | { status: "ok"; document: ShareDocument }
  | { status: "not_found" }
  | { status: "login_required" }
  | { status: "gone" }
  | { status: "error" };

export function getCandidates(
  threadId: string,
  anchorMessageId: string,
  anchorSeq: number,
) {
  const qs = new URLSearchParams({
    thread_id: threadId,
    anchor_message_id: anchorMessageId,
    anchor_seq: String(anchorSeq),
  });
  return request<CandidatesResponse>(`/shares/candidates?${qs.toString()}`);
}

export function searchUsers(q: string) {
  const qs = new URLSearchParams({ q });
  return request<UsersResponse>(`/shares/users?${qs.toString()}`);
}

export function createShare(body: CreateShareBody) {
  return request<CreatedShare>("/shares", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function listShares(threadId: string) {
  const qs = new URLSearchParams({ thread_id: threadId });
  return request<SharesResponse>(`/shares?${qs.toString()}`);
}

export function updateShare(
  shareId: string,
  body: { is_public?: boolean; allowed_user_ids?: number[] },
) {
  return request<ShareSummary>(`/shares/${encodeURIComponent(shareId)}`, {
    method: "PATCH",
    body: JSON.stringify(body),
  });
}

export function revokeShare(shareId: string) {
  return request<{ ok: boolean }>(
    `/shares/${encodeURIComponent(shareId)}/revoke`,
    { method: "POST" },
  );
}

export async function getPublicShare(
  token: string,
): Promise<PublicShareResult> {
  // The snapshot endpoint is JWT-exempt so anyone can open a public link,
  // but a private share still needs the viewer's identity to check the
  // allowed-user list. Attach the local session token explicitly.
  const authToken = getAuthToken();
  const headers: Record<string, string> = { Accept: "application/json" };
  if (authToken) {
    headers.Authorization = `Bearer ${authToken}`;
  }
  let response: Response;
  try {
    response = await fetch(
      getApiUrl(`/public/shares/${encodeURIComponent(token)}`),
      { headers },
    );
  } catch {
    return { status: "error" };
  }
  if (response.status === 200) {
    try {
      return { status: "ok", document: (await response.json()) as ShareDocument };
    } catch {
      return { status: "error" };
    }
  }
  if (response.status === 401) return { status: "login_required" };
  // A private share answers 404 to anonymous callers; that means "log in
  // with an authorized account", not "this link is broken".
  if (response.status === 404) {
    return { status: authToken ? "not_found" : "login_required" };
  }
  if (response.status === 410) return { status: "gone" };
  return { status: "error" };
}
