/**
 * CONNECT — a project's data sources (files and databases), as the API
 * (`ducta_server.server.routes.sources`) serves them.
 *
 * A file is uploaded as raw bytes, previewed (options can change the preview),
 * then imported; a database is tested, saved (credentials encrypted server-side),
 * browsed and imported. Imports run after the request: a source's `status` follows
 * them, so `useSource` polls while it says "importing".
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { executionClient } from "./client";
import { qk } from "./queryKeys";

export type SourceStatus = "draft" | "connected" | "importing" | "ready" | "failed";
export type SourceKind = "file" | "postgresql" | "mysql" | "sqlserver" | "sqlite";
export type DatabaseKind = Exclude<SourceKind, "file">;

/** A column as CONNECT describes it: the engine's type and a word for people. */
export interface SourceColumn {
  name: string;
  type: string;
  kind: string;
  label: string;
}

export interface SourceDetails {
  datasets?: string[];
  rows?: number;
  skipped_rows?: number;
  columns?: SourceColumn[];
  tables?: {
    dataset: string;
    schema: string | null;
    table: string;
    rows: number;
    columns: SourceColumn[];
    keys?: DeclaredKeys;
  }[];
  /** Set when an import chose the project's engine (a new project whose data fits pandas). */
  engine_chosen?: "pandas" | "spark" | null;
  imported_at?: string;
  last_error?: string | null;
  server_version?: string | null;
}

/** A node that reads a dataset a source brought in. */
export interface SourceReader {
  dataset: string;
  pipeline: string | null;
  node: string;
}

export interface Source {
  /** The connection this source binds; absent for an upload. */
  connection_id?: string | null;
  scope?: { schemas?: string[]; tables?: string[] };
  id: string;
  name: string;
  slug: string;
  kind: SourceKind;
  description: string | null;
  owner: string | null;
  status: SourceStatus;
  config: Record<string, unknown>;
  has_credentials: boolean;
  details: SourceDetails;
  /** The nodes that read the datasets it brought in; empty when nothing uses it. */
  used_by?: SourceReader[];
  /** A temporary source: when it may be cleaned up. */
  expires_at?: string | null;
  created_at: string;
  updated_at: string;
}

export interface FileOptions {
  encoding?: string;
  delimiter?: string;
  header?: boolean;
  decimal?: "." | ",";
  sheet?: string;
}

export interface FilePreview {
  kind: "csv" | "excel";
  detected: Record<string, unknown>;
  options: FileOptions;
  sheets?: { name: string; visible: boolean }[];
  columns: SourceColumn[];
  rows: Record<string, unknown>[];
  total_rows: number;
  invalid_rows: number;
  errors: { line: number; message: string }[];
}

export interface Upload {
  upload_id: string;
  filename: string;
  kind: "csv" | "xlsx" | "xls";
  size: number;
  preview: FilePreview;
  /** A file source of the project imported from the same bytes. */
  duplicate_of?: { id: string; name: string } | null;
}

export interface DatabaseConnection {
  kind: DatabaseKind;
  host?: string;
  port?: number;
  database?: string;
  username?: string;
  password?: string;
  path?: string;
}

export interface TablePreview {
  schema: string | null;
  table: string;
  columns: SourceColumn[];
  rows: Record<string, unknown>[];
  total_rows: number;
}

const base = (projectId: string) => `/projects/${encodeURIComponent(projectId)}/sources`;

export const useSources = (projectId: string) =>
  useQuery<Source[]>({
    queryKey: qk.sources.list(projectId),
    queryFn: async () => (await executionClient.get(base(projectId))).data,
    enabled: !!projectId,
    refetchInterval: (query) =>
      (query.state.data ?? []).some((s) => s.status === "importing") ? 2000 : false,
  });

export const useSource = (projectId: string, id: string | null) =>
  useQuery<Source>({
    queryKey: qk.sources.detail(projectId, id ?? ""),
    queryFn: async () => (await executionClient.get(`${base(projectId)}/${id}`)).data,
    enabled: !!projectId && !!id,
    refetchInterval: (query) => (query.state.data?.status === "importing" ? 1500 : false),
  });

/** Upload a file as it is (raw bytes); the answer carries its first preview. */
export const useUploadFile = (projectId: string) =>
  useMutation({
    mutationFn: async (file: File) =>
      (
        await executionClient.post<Upload>(`${base(projectId)}/uploads`, file, {
          params: { filename: file.name },
          headers: { "Content-Type": "application/octet-stream" },
        })
      ).data,
  });

/** The upload previewed again with other options (sheet, header, separator…). */
export const useUploadPreview = (projectId: string, uploadId: string | null, options: FileOptions) =>
  useQuery<Upload>({
    queryKey: qk.sources.upload(projectId, uploadId ?? "", options),
    queryFn: async () =>
      (await executionClient.get(`${base(projectId)}/uploads/${uploadId}/preview`, { params: options })).data,
    enabled: !!projectId && !!uploadId,
    placeholderData: (previous) => previous,
  });

export const useDiscardUpload = (projectId: string) =>
  useMutation({
    mutationFn: async (uploadId: string) => {
      await executionClient.delete(`${base(projectId)}/uploads/${uploadId}`);
    },
  });

export const useImportUpload = (projectId: string) => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: {
      uploadId: string;
      name: string;
      description?: string;
      options: FileOptions;
      skipInvalidRows: boolean;
      /** Import into this file source instead of adding a new one. */
      replace?: string;
      /** Test data: offered for cleanup after these days. */
      temporaryDays?: number;
    }) =>
      (
        await executionClient.post<Source>(`${base(projectId)}/uploads/${body.uploadId}/import`, {
          name: body.name,
          description: body.description || null,
          options: body.options,
          skip_invalid_rows: body.skipInvalidRows,
          ...(body.replace ? { replace: body.replace } : {}),
          ...(body.temporaryDays ? { temporary_days: body.temporaryDays } : {}),
        })
      ).data,
    onSettled: () => qc.invalidateQueries({ queryKey: qk.sources.list(projectId) }),
  });
};

export const useTestDatabase = (projectId: string) =>
  useMutation({
    mutationFn: async (connection: DatabaseConnection) =>
      (
        await executionClient.post<{ ok: boolean; server_version: string | null }>(
          `${base(projectId)}/databases/test`,
          connection,
          { expectedStatuses: [400] },
        )
      ).data,
  });

export const useCreateDatabase = (projectId: string) => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: { name: string; description?: string; connection: DatabaseConnection }) =>
      (await executionClient.post<Source>(`${base(projectId)}/databases`, body, { expectedStatuses: [400, 409] }))
        .data,
    onSettled: () => qc.invalidateQueries({ queryKey: qk.sources.list(projectId) }),
  });
};

export const useSchemas = (projectId: string, id: string | null) =>
  useQuery<string[]>({
    queryKey: qk.sources.schemas(projectId, id ?? ""),
    queryFn: async () => (await executionClient.get(`${base(projectId)}/${id}/schemas`)).data,
    enabled: !!projectId && !!id,
  });

export const useTables = (projectId: string, id: string | null, schema: string | null) =>
  useQuery<{ name: string; kind: "table" | "view" }[]>({
    queryKey: qk.sources.tables(projectId, id ?? "", schema),
    queryFn: async () =>
      (await executionClient.get(`${base(projectId)}/${id}/tables`, { params: schema ? { schema } : {} })).data,
    enabled: !!projectId && !!id,
  });

export const useTablePreview = (projectId: string, id: string | null, schema: string | null, table: string | null) =>
  useQuery<TablePreview>({
    queryKey: qk.sources.tablePreview(projectId, id ?? "", schema, table ?? ""),
    queryFn: async () =>
      (
        await executionClient.get(`${base(projectId)}/${id}/tables/preview`, {
          params: { table, limit: 20, ...(schema ? { schema } : {}) },
        })
      ).data,
    enabled: !!projectId && !!id && !!table,
  });

export const useImportTables = (projectId: string) => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, tables }: { id: string; tables: { schema: string | null; table: string }[] }) =>
      (await executionClient.post<Source>(`${base(projectId)}/${id}/import`, { tables })).data,
    onSettled: () => qc.invalidateQueries({ queryKey: qk.sources.all() }),
  });
};

/** Remove a source; with `data: "delete"` its imported datasets go too (409 when a node reads them). */
export const useDeleteSource = (projectId: string) => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (target: string | { id: string; data?: "keep" | "delete" }) => {
      const { id, data = "keep" } = typeof target === "string" ? { id: target } : target;
      await executionClient.delete(`${base(projectId)}/${id}`, { params: { data } });
    },
    onSettled: () => {
      qc.invalidateQueries({ queryKey: qk.sources.list(projectId) });
      // Its datasets may have left the catalog.
      qc.invalidateQueries({ queryKey: qk.projects.detail(projectId) });
    },
  });
};

/** Who reads a source's data, as "pipeline › node" (unique). */
export function readersOf(source: Pick<Source, "used_by">): string[] {
  return [...new Set((source.used_by ?? []).map((r) => `${r.pipeline ?? "?"} › ${r.node}`))];
}

/** A temporary source's state: null when not temporary. */
export function expiry(source: Pick<Source, "expires_at">, now = Date.now()): { expired: boolean; days: number } | null {
  if (!source.expires_at) return null;
  const at = new Date(source.expires_at).getTime();
  if (Number.isNaN(at)) return null;
  const days = Math.ceil((at - now) / 86_400_000);
  return { expired: at <= now, days: Math.max(days, 0) };
}

// ── declared keys, explore before import, engine ───────────────────────────

export interface ForeignKey {
  columns: string[];
  references: { schema: string | null; table: string; columns: string[] };
}

export interface DeclaredKeys {
  primary_key: string[];
  foreign_keys: ForeignKey[];
}

export interface TableDescription extends DeclaredKeys {
  schema: string | null;
  table: string;
  columns: SourceColumn[];
  comment: string | null;
}

export interface ExploredColumn {
  name: string;
  kind: string;
  null_rate: number;
  distinct_count: number;
  is_key_candidate: boolean;
  pii?: boolean;
}

export interface ExploreResult {
  schema: string | null;
  table: string;
  on_sample: true;
  cached: boolean;
  sample: { rows: number; requested_rows: number; stopped_by: "rows" | "bytes" | null; taken_at: string };
  declared: DeclaredKeys & { comment?: string | null };
  profile: { row_count: number; duplicate_rows?: number; columns: ExploredColumn[] };
}

export interface EngineAdvice {
  recommended: "pandas" | "spark";
  current: "pandas" | "spark";
  chosen_explicitly: boolean;
  reasons: string[];
  data_bytes: number;
  threshold_bytes: number;
  has_pipelines: boolean;
  ready: { pandas: boolean; spark: boolean };
}

export const useTableDescribe = (projectId: string, id: string | null, schema: string | null, table: string | null) =>
  useQuery<TableDescription>({
    queryKey: qk.sources.tableDescribe(projectId, id ?? "", schema, table ?? ""),
    queryFn: async () =>
      (
        await executionClient.get(`${base(projectId)}/${id}/tables/describe`, {
          params: { table, ...(schema ? { schema } : {}) },
        })
      ).data,
    enabled: !!projectId && !!id && !!table,
  });

export const useExploreTable = (projectId: string) =>
  useMutation({
    mutationFn: async ({ id, schema, table, refresh = false }: { id: string; schema: string | null; table: string; refresh?: boolean }) =>
      (await executionClient.post<ExploreResult>(`${base(projectId)}/${id}/tables/explore`, { schema, table, refresh })).data,
  });

export const useEngineAdvice = (projectId: string) =>
  useQuery<EngineAdvice>({
    queryKey: qk.sources.engine(projectId),
    queryFn: async () => (await executionClient.get(`${base(projectId)}/engine`)).data,
    enabled: !!projectId,
  });

export const useSetEngine = (projectId: string) => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (engine: "pandas" | "spark") =>
      (await executionClient.put<EngineAdvice>(`${base(projectId)}/engine`, { engine })).data,
    onSuccess: (data) => qc.setQueryData(qk.sources.engine(projectId), data),
  });
};
