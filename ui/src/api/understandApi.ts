/**
 * UNDERSTAND — what a project's data contains (profiles), how its tables relate
 * (discovery), and what its numbers mean (the semantic model), as the API
 * (`ducta_server.server.routes.understand`) serves them.
 *
 * Every change of meaning is a revision: people write drafts, a model writes
 * suggestions, and only an approver makes a revision official.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { executionClient } from "./client";
import { extractError } from "./mutations/errors";
import { qk } from "./queryKeys";
import { useSourceStore } from "../store/workspace";

/** The environment the header shows: profiles and the dictionary are read there, not in a fixed one. */
export function useActiveEnv(): string {
  return useSourceStore((s) => s.activeEnv) || "base";
}

export type Kind = "column" | "entity" | "dimension" | "metric" | "kpi" | "rule" | "synonym" | "context";
export type Role = "identifier" | "date" | "category" | "metric" | "text" | "boolean";
export type RevisionStatus = "draft" | "suggested" | "approved" | "rejected";
export type RelationshipStatus = "suggested" | "confirmed" | "rejected";

export interface Anomaly {
  kind: string;
  detail: string;
  count?: number;
}

export interface ColumnProfile {
  name: string;
  dtype: string;
  kind: "numeric" | "temporal" | "boolean" | "categorical";
  null_count: number;
  null_rate: number;
  distinct_count: number | null;
  is_key_candidate: boolean;
  minimum: number | null;
  maximum: number | null;
  mean: number | null;
  top_values: Record<string, number>;
  histogram: { lower: number; upper: number; count: number }[];
  min_text: string | null;
  max_text: string | null;
  min_length: number | null;
  max_length: number | null;
  looks_like: string | null;
  anomalies: Anomaly[];
  pii?: boolean;
}

export interface Profile {
  dataset_name: string;
  row_count: number;
  column_count: number;
  duplicate_rows: number | null;
  sampled: boolean;
  sample_rows: number | null;
  columns: ColumnProfile[];
  gaps: string[];
  format: string;
  profiled_at: string;
}

export interface StoredProfile {
  id: string;
  dataset: string;
  env: string;
  created_by: string | null;
  created_at: string;
  profile: Profile;
  reused?: boolean;
}

export interface UnderstandDataset {
  name: string;
  description: string;
  format: string;
  readable: boolean;
  reason: string | null;
  profile: {
    id: string;
    created_at: string;
    rows: number;
    columns: number;
    anomalies: number;
    current: boolean;
  } | null;
}

export interface Relationship {
  id: string;
  from_dataset: string;
  from_column: string;
  to_dataset: string;
  to_column: string;
  cardinality: string;
  status: RelationshipStatus;
  origin: "discovery" | "database" | "ai" | "user";
  confidence: number | null;
  evidence: string[];
  model: string | null;
  decided_by: string | null;
  decided_at: string | null;
  created_at: string;
}

export interface Revision {
  number: number;
  body: Record<string, unknown>;
  origin: "user" | "ai" | "profile" | "discovery";
  provider: string | null;
  model: string | null;
  author_id: string | null;
  author: string | null;
  reason: string | null;
  status: RevisionStatus;
  decided_by: string | null;
  decided_at: string | null;
  decision_note: string | null;
  created_at: string;
}

export interface Definition {
  id: string;
  kind: Kind;
  name: string;
  state: "active" | "deprecated" | "stale";
  current_revision: number;
  approved_revision: number | null;
  current: Revision | null;
  approved: Revision | null;
  updated_at: string;
  revisions?: Revision[];
}

export interface DictionaryRow {
  dataset: string;
  dataset_description: string;
  column: string;
  type: string;
  role: Role | null;
  description: string;
  description_status: "approved" | "pending" | "none";
  classification: string | null;
  examples: string[];
  null_rate: number | null;
  distinct_count: number | null;
  rows: number;
  rules: string[];
  relationships: string[];
  definition_id: string | null;
}

export interface SemanticModel {
  objects: Definition[];
  ambiguous: Record<string, string[]>;
  ambiguous_with_drafts: Record<string, string[]>;
}

export interface ExportPlan {
  applied: boolean;
  changes: { dataset: string; what: string; before: unknown; after: unknown }[];
  notes: string[];
}

export interface SuggestResult {
  model: string;
  definitions: Definition[];
  relationships: Relationship[];
  dropped: string[];
}

const base = (projectId: string) => `/projects/${encodeURIComponent(projectId)}`;
const ds = (dataset: string) => encodeURIComponent(dataset);

/** The problems a 422 lists, or the error's message. */
export function problemsOf(error: unknown): string[] {
  const { detail, message } = extractError(error);
  const problems = (detail as { problems?: unknown } | undefined)?.problems;
  if (Array.isArray(problems)) return problems.map(String);
  return [message];
}

export const useUnderstandDatasets = (projectId: string, envOverride?: string) => {
  const active = useActiveEnv();
  const env = envOverride ?? active;
  return useQuery<UnderstandDataset[]>({
    queryKey: qk.understand.datasets(projectId, env),
    queryFn: async () => (await executionClient.get(`${base(projectId)}/understand/datasets`, { params: { env } })).data,
    enabled: !!projectId,
  });
};

export const useProfile = (projectId: string, dataset: string | null, envOverride?: string) => {
  const active = useActiveEnv();
  const env = envOverride ?? active;
  return useQuery<StoredProfile | null>({
    queryKey: qk.understand.profile(projectId, dataset ?? "", env),
    queryFn: async () => {
      try {
        return (await executionClient.get(`${base(projectId)}/understand/datasets/${ds(dataset!)}/profile`, {
          params: { env },
          // "Not profiled yet" is an answer the page shows, not an error to announce.
          expectedStatuses: [404],
        })).data;
      } catch (e) {
        if (extractError(e).status === 404) return null;
        throw e;
      }
    },
    enabled: !!projectId && !!dataset,
  });
};

export const useRelationships = (projectId: string) =>
  useQuery<Relationship[]>({
    queryKey: qk.understand.relationships(projectId),
    queryFn: async () => (await executionClient.get(`${base(projectId)}/understand/relationships`)).data,
    enabled: !!projectId,
  });

export const useDictionary = (projectId: string, envOverride?: string) => {
  const active = useActiveEnv();
  const env = envOverride ?? active;
  return useQuery<{ env: string; rows: DictionaryRow[] }>({
    queryKey: qk.understand.dictionary(projectId, env),
    queryFn: async () => (await executionClient.get(`${base(projectId)}/understand/dictionary`, { params: { env } })).data,
    enabled: !!projectId,
  });
};

export const useSemantic = (projectId: string) =>
  useQuery<SemanticModel>({
    queryKey: qk.understand.semantic(projectId),
    queryFn: async () => (await executionClient.get(`${base(projectId)}/semantic`)).data,
    enabled: !!projectId,
  });

export const useDefinition = (projectId: string, id: string | null) =>
  useQuery<Definition>({
    queryKey: qk.understand.definition(projectId, id ?? ""),
    queryFn: async () => (await executionClient.get(`${base(projectId)}/semantic/${encodeURIComponent(id!)}`)).data,
    enabled: !!projectId && !!id,
  });

export const useReview = (projectId: string) =>
  useQuery<{ definitions: Definition[]; relationships: Relationship[] }>({
    queryKey: qk.understand.review(projectId),
    queryFn: async () => (await executionClient.get(`${base(projectId)}/understand/review`)).data,
    enabled: !!projectId,
  });

/** Every mutation here changes what the four tabs show: refresh them all. */
function useUnderstandMutation<TVars, TData>(projectId: string, fn: (vars: TVars) => Promise<TData>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => qc.invalidateQueries({ queryKey: qk.understand.all(projectId) }),
  });
}

export const useProfileDataset = (projectId: string, envOverride?: string) => {
  const active = useActiveEnv();
  const env = envOverride ?? active;
  return useUnderstandMutation(projectId, async (vars: { dataset: string; force?: boolean }) =>
    (await executionClient.post<StoredProfile>(`${base(projectId)}/understand/datasets/${ds(vars.dataset)}/profile`, null, {
      params: { env, force: vars.force ? "true" : undefined },
    })).data,
  );
};

export const useDiscover = (projectId: string, envOverride?: string) => {
  const active = useActiveEnv();
  const env = envOverride ?? active;
  return useUnderstandMutation(projectId, async () =>
    (await executionClient.post(`${base(projectId)}/understand/discover`, null, { params: { env } })).data,
  );
};

export const useDecideRelationship = (projectId: string) =>
  useUnderstandMutation(projectId, async (vars: { id: string; decision: "confirm" | "reject"; note?: string }) =>
    (await executionClient.post<Relationship>(
      `${base(projectId)}/understand/relationships/${encodeURIComponent(vars.id)}/${vars.decision}`,
      { note: vars.note ?? null },
    )).data,
  );

export const useAddRelationship = (projectId: string) =>
  useUnderstandMutation(projectId, async (body: { from_dataset: string; from_column: string; to_dataset: string; to_column: string; reason?: string }) =>
    (await executionClient.post<Relationship>(`${base(projectId)}/understand/relationships`, body)).data,
  );

export const useCreateDefinition = (projectId: string) =>
  useUnderstandMutation(projectId, async (body: { kind: Kind; name: string; body: Record<string, unknown>; reason?: string }) =>
    (await executionClient.post<Definition>(`${base(projectId)}/semantic`, body)).data,
  );

export const useReviseDefinition = (projectId: string) =>
  useUnderstandMutation(projectId, async (vars: { id: string; body: Record<string, unknown>; reason?: string }) =>
    (await executionClient.put<Definition>(`${base(projectId)}/semantic/${encodeURIComponent(vars.id)}`, {
      body: vars.body,
      reason: vars.reason ?? null,
    })).data,
  );

export const useDecideRevision = (projectId: string) =>
  useUnderstandMutation(projectId, async (vars: { id: string; number: number; decision: "approve" | "reject"; note?: string }) =>
    (await executionClient.post<Definition>(
      `${base(projectId)}/semantic/${encodeURIComponent(vars.id)}/revisions/${vars.number}/${vars.decision}`,
      { note: vars.note ?? null },
    )).data,
  );

export const useDeprecate = (projectId: string) =>
  useUnderstandMutation(projectId, async (id: string) =>
    (await executionClient.post<Definition>(`${base(projectId)}/semantic/${encodeURIComponent(id)}/deprecate`)).data,
  );

export const useSuggest = (projectId: string, env = "dev") =>
  useUnderstandMutation(projectId, async () =>
    (await executionClient.post<SuggestResult>(`${base(projectId)}/understand/suggest`, {}, { params: { env } })).data,
  );

export const useExport = (projectId: string) =>
  useUnderstandMutation(projectId, async (dryRun: boolean) =>
    (await executionClient.post<ExportPlan>(`${base(projectId)}/semantic/export`, null, {
      params: { dry_run: dryRun ? "true" : "false" },
    })).data,
  );

/** The dictionary as a file (CSV or Markdown), with the session's credentials. */
export async function downloadDictionary(projectId: string, format: "csv" | "md", env = "dev"): Promise<void> {
  const response = await executionClient.get(`${base(projectId)}/understand/dictionary`, {
    params: { env, format },
    responseType: "text",
  });
  const blob = new Blob([response.data as string], { type: format === "csv" ? "text/csv" : "text/markdown" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `dictionary-${projectId}.${format}`;
  a.click();
  URL.revokeObjectURL(url);
}
