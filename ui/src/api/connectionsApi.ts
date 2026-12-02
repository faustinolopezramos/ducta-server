/**
 * Connections, managed apart from projects (ADR 0003): personal or the organization's,
 * granted to people, bound to projects within a scope, read live or imported.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { executionClient } from "./client";

export interface Connection {
  id: string;
  slug: string;
  name: string;
  scope: "personal" | "organization";
  owner: string | null;
  kind: string;
  config: Record<string, unknown>;
  credential_mode: "shared" | "per_user";
  status: "registered" | "suspended" | "retired";
  last_test: { ok?: boolean; error?: string; server_version?: string };
  access: "browse" | "use" | "manage";
  bindings?: { project_id: string; source_id: string; alias: string; status: string }[];
  credentials?: { version: number; status: string }[];
}

export interface Grant {
  username: string;
  permission: "browse" | "use" | "manage";
  granted_by: string | null;
}

const KEY = ["connections"] as const;

export const useConnections = () =>
  useQuery<Connection[]>({ queryKey: KEY, queryFn: async () => (await executionClient.get("/connections")).data });

export const useConnection = (id: string | null) =>
  useQuery<Connection>({
    queryKey: [...KEY, id],
    queryFn: async () => (await executionClient.get(`/connections/${encodeURIComponent(id ?? "")}`)).data,
    enabled: !!id,
  });

export const useGrants = (id: string | null, enabled: boolean) =>
  useQuery<Grant[]>({
    queryKey: [...KEY, id, "grants"],
    queryFn: async () => (await executionClient.get(`/connections/${encodeURIComponent(id ?? "")}/grants`)).data,
    enabled: !!id && enabled,
  });

function useConnectionMutation<V>(fn: (vars: V) => Promise<unknown>) {
  const qc = useQueryClient();
  return useMutation({ mutationFn: fn, onSettled: () => qc.invalidateQueries({ queryKey: KEY }) });
}

export const useCreateConnection = () =>
  useConnectionMutation(async (body: {
    name: string; kind: string; config: Record<string, unknown>; credentials: Record<string, string>;
    scope: "personal" | "organization"; credential_mode: "shared" | "per_user";
  }) => (await executionClient.post<Connection>("/connections", body)).data);

export const useTestConnection = () =>
  useConnectionMutation(async (id: string) => (await executionClient.post(`/connections/${encodeURIComponent(id)}/test`)).data);

export const useLifeCycle = () =>
  useConnectionMutation(async (v: { id: string; action: "suspend" | "resume" | "retire" }) =>
    (await executionClient.post(`/connections/${encodeURIComponent(v.id)}/${v.action}`)).data);

export const useGrant = () =>
  useConnectionMutation(async (v: { id: string; username: string; permission: Grant["permission"] }) =>
    (await executionClient.put(`/connections/${encodeURIComponent(v.id)}/grants/${encodeURIComponent(v.username)}`,
      { permission: v.permission })).data);

export const useRevokeGrant = () =>
  useConnectionMutation(async (v: { id: string; username: string }) =>
    (await executionClient.delete(`/connections/${encodeURIComponent(v.id)}/grants/${encodeURIComponent(v.username)}`)).data);

export const useNewCredential = () =>
  useConnectionMutation(async (v: { id: string; credentials?: Record<string, string>; reference?: string; mine?: boolean }) =>
    (await executionClient.post(`/connections/${encodeURIComponent(v.id)}/credentials`,
      { credentials: v.credentials ?? {}, reference: v.reference ?? null, mine: !!v.mine })).data);

export const useBind = (projectId: string) => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (v: { connectionId: string; name: string; tables: string[]; schemas: string[] }) =>
      (await executionClient.post(`/projects/${encodeURIComponent(projectId)}/sources/bind`, {
        connection_id: v.connectionId, name: v.name,
        scope: { ...(v.tables.length ? { tables: v.tables } : {}), ...(v.schemas.length ? { schemas: v.schemas } : {}) },
      })).data,
    onSettled: () => { qc.invalidateQueries({ queryKey: KEY }); qc.invalidateQueries({ queryKey: ["sources"] }); },
  });
};

export const useMakeLive = (projectId: string) => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (v: { sourceId: string; tables: { schema: string | null; table: string }[] }) =>
      (await executionClient.post(`/projects/${encodeURIComponent(projectId)}/sources/${encodeURIComponent(v.sourceId)}/live`,
        { tables: v.tables })).data,
    onSettled: () => qc.invalidateQueries({ queryKey: ["sources"] }),
  });
};

/** The fields a person fills for each kind; secrets are sent once and never shown again. */
export const KIND_FIELDS: Record<string, { config: string[]; secrets: string[] }> = {
  postgresql: { config: ["host", "port", "database", "username"], secrets: ["password"] },
  mysql: { config: ["host", "port", "database", "username"], secrets: ["password"] },
  sqlserver: { config: ["host", "port", "database", "username"], secrets: ["password"] },
  sqlite: { config: ["path"], secrets: [] },
  databricks: { config: ["host", "http_path", "catalog"], secrets: ["password"] },
  folder: { config: ["location"], secrets: [] },
  s3: { config: ["location", "prefix", "region", "endpoint"], secrets: ["access_key", "secret_key"] },
  gcs: { config: ["location", "prefix"], secrets: ["access_token"] },
  adls: { config: ["account_name", "location", "prefix"], secrets: ["account_key", "sas_token"] },
};
