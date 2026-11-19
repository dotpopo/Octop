import { request } from "../request";

export interface ThreadMember {
  member_id: string;
  thread_id: string;
  agent_id: string;
  role: "member" | "leader";
  status: "active" | "removed";
  source: string;
  pinned_at: number | null;
  last_seen_seq: number;
  added_by: number | null;
  created_at: number;
  updated_at: number;
}

export interface ThreadRoster {
  thread_id: string;
  max: number;
  members: ThreadMember[];
}

export const threadMembersApi = {
  list: (threadId: string) =>
    request<ThreadRoster>(`/threads/${encodeURIComponent(threadId)}/members`),

  summon: (threadId: string, agentId: string) =>
    request<{ member: ThreadMember; already: boolean }>(
      `/threads/${encodeURIComponent(threadId)}/members`,
      {
        method: "POST",
        body: JSON.stringify({ agent_id: agentId }),
      },
    ),

  summonBatch: (
    threadId: string,
    agentIds: string[],
    plan?: {
      template_id: string;
      order: string[];
      handoffs: { from: string; to: string; artifact: string }[];
      leader?: string;
    },
  ) =>
    request<{
      added: ThreadMember[];
      skipped: ThreadMember[];
      failed: { id: string; code: string }[];
    }>(`/threads/${encodeURIComponent(threadId)}/members:batch`, {
      method: "POST",
      body: JSON.stringify({ agent_ids: agentIds, ...(plan ? { plan } : {}) }),
    }),

  remove: (threadId: string, agentId: string) =>
    request<void>(
      `/threads/${encodeURIComponent(threadId)}/members/${encodeURIComponent(agentId)}`,
      { method: "DELETE" },
    ),

  setPinned: (threadId: string, agentId: string, pinned: boolean) =>
    request<{ member: ThreadMember }>(
      `/threads/${encodeURIComponent(threadId)}/members/${encodeURIComponent(agentId)}`,
      {
        method: "PATCH",
        body: JSON.stringify({ pinned }),
      },
    ),
};
