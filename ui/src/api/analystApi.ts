/**
 * AI ANALYST — questions in plain language answered from the approved semantic model,
 * as the API (`ducta_server.server.routes.analyst`, ADR 0002 and 0006) serves them.
 *
 * The model writes a plan, never SQL; the answer carries its calculation, sources, the
 * SQL that ran and its warnings, so a person can check it.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { executionClient } from "./client";
import { qk } from "./queryKeys";

export type AnswerStatus = "answered" | "clarify" | "unsupported" | "refused" | "forbidden" | "too_slow" | "error";
export type ColumnRole = "dimension" | "time" | "metric" | "previous" | "change" | "share";

export interface ResultColumn {
  name: string;
  role: ColumnRole;
  unit?: string | null;
}

export interface Chart {
  type: "bar" | "line" | "pie";
  x: string;
  series: string[];
  group?: string;
  horizontal?: boolean;
}

export interface Period {
  start: string;
  end: string;
  label: string;
}

export interface Answer {
  status: AnswerStatus;
  question?: string | null;
  language?: string;
  plan?: Record<string, unknown> | null;
  result?: { columns: ResultColumn[]; rows: unknown[][]; row_count: number; truncated: boolean };
  chart?: Chart | null;
  explanation?: string[];
  summary?: string | null;
  metrics?: { name: string; revision: number; formula: string; unit: string | null }[];
  period?: Period | null;
  previous_period?: Period | null;
  filters?: string[];
  dimensions?: string[];
  sources?: { dataset: string; fingerprint?: string | null; profiled_at?: string | null; rows?: number | null }[];
  query?: { sql: string; checks: string[] };
  warnings?: string[];
  duration_ms?: number;
  model?: string | null;
  provider?: string | null;
  personal_data?: boolean;
  clarify?: { question: string; options: string[] };
  reason?: string;
  error?: string;
  suggestions?: string[];
  audit_id?: string | null;
}

export interface Message {
  id: string;
  number: number;
  question: string;
  status: AnswerStatus;
  answer: Answer;
  audit_id: string | null;
  created_at: string;
}

export interface Conversation {
  id: string;
  title: string;
  username: string;
  created_at: string;
  updated_at: string;
  messages?: Message[];
}

export interface Vocabulary {
  metrics: { name: string; formula: string; unit: string | null; description: string; dated: boolean; synonyms: string[] }[];
  dimensions: { name: string; dataset: string; columns: string[] }[];
  ambiguous: Record<string, string[]>;
  relationships: number;
  datasets: string[];
}

const base = (projectId: string) => `/projects/${encodeURIComponent(projectId)}/analyst`;

export const useVocabulary = (projectId: string, env = "dev") =>
  useQuery<Vocabulary>({
    queryKey: qk.analyst.vocabulary(projectId, env),
    queryFn: async () => (await executionClient.get(`${base(projectId)}/vocabulary`, { params: { env } })).data,
    enabled: !!projectId,
  });

export const useConversations = (projectId: string) =>
  useQuery<Conversation[]>({
    queryKey: qk.analyst.conversations(projectId),
    queryFn: async () => (await executionClient.get(`${base(projectId)}/conversations`)).data,
    enabled: !!projectId,
  });

export const useConversation = (projectId: string, id: string | null) =>
  useQuery<Conversation>({
    queryKey: qk.analyst.conversation(projectId, id ?? ""),
    queryFn: async () => (await executionClient.get(`${base(projectId)}/conversations/${encodeURIComponent(id!)}`)).data,
    enabled: !!projectId && !!id,
  });

function useAnalystMutation<TVars, TData>(projectId: string, fn: (vars: TVars) => Promise<TData>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => qc.invalidateQueries({ queryKey: qk.analyst.all(projectId) }),
  });
}

export const useCreateConversation = (projectId: string) =>
  useAnalystMutation(projectId, async () =>
    (await executionClient.post<Conversation>(`${base(projectId)}/conversations`, {})).data,
  );

export const useDeleteConversation = (projectId: string) =>
  useAnalystMutation(projectId, async (id: string) => {
    await executionClient.delete(`${base(projectId)}/conversations/${encodeURIComponent(id)}`);
  });

export const useAsk = (projectId: string) =>
  useAnalystMutation(projectId, async (vars: { conversationId: string; question: string; env?: string }) =>
    (await executionClient.post<Message>(
      `${base(projectId)}/conversations/${encodeURIComponent(vars.conversationId)}/ask`,
      { question: vars.question, env: vars.env ?? "dev" },
    )).data,
  );
