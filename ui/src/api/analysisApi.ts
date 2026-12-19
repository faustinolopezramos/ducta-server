/**
 * Horizon 2: data products published from certified runs, dashboards whose
 * tiles keep the last certified answer, reports and insights
 * (`ducta_server.server.routes.analysis`).
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { executionClient } from "./client";
import type { Chart, ResultColumn } from "./analystApi";

export interface CertifiedRun { run_id: string; status?: string; ended_at?: string; certified_by?: { username?: string } }
export interface Freshness { latest: CertifiedRun | null; certified: CertifiedRun | null; stale_hours: number | null; newer_uncertified: boolean }
export interface DataProduct {
  id: string; dataset: string; name: string; description?: string; owner?: string;
  metrics: string[]; dimensions: string[]; freshness_hours?: number | null; freshness?: Freshness;
}
export interface Tile {
  id: string; title: string; product_id: string; plan: Record<string, unknown>; data_product?: string;
  snapshot?: { run_id: string; taken_at: string; answer: { result?: { columns: ResultColumn[]; rows: unknown[][] }; chart?: Chart | null } } | null;
  warnings?: string[];
}
export interface Dashboard { id: string; name: string; tiles: Tile[] }
export interface Insight { kind: "trend" | "anomaly"; metric: string; sentence: string; evidence: { periods: string[]; values: number[]; sql?: string } }

const base = (p: string) => `/projects/${encodeURIComponent(p)}`;
const keys = {
  products: (p: string) => ["analysis", p, "products"] as const,
  dashboards: (p: string) => ["analysis", p, "dashboards"] as const,
  dashboard: (p: string, d: string) => ["analysis", p, "dashboard", d] as const,
  insights: (p: string, id: string) => ["analysis", p, "insights", id] as const,
};

export const useDataProducts = (projectId: string) =>
  useQuery({ queryKey: keys.products(projectId), enabled: !!projectId,
    queryFn: async () => (await executionClient.get<DataProduct[]>(`${base(projectId)}/data-products`)).data });

export const useDashboards = (projectId: string) =>
  useQuery({ queryKey: keys.dashboards(projectId), enabled: !!projectId,
    queryFn: async () => (await executionClient.get<Dashboard[]>(`${base(projectId)}/dashboards`)).data });

export const useDashboard = (projectId: string, dashboardId: string | null) =>
  useQuery({ queryKey: keys.dashboard(projectId, dashboardId ?? ""), enabled: !!projectId && !!dashboardId,
    queryFn: async () => (await executionClient.get<Dashboard>(`${base(projectId)}/dashboards/${dashboardId}`)).data });

export const useInsights = (projectId: string, productId: string | null) =>
  useQuery({ queryKey: keys.insights(projectId, productId ?? ""), enabled: !!projectId && !!productId,
    queryFn: async () => (await executionClient.get<{ insights: Insight[]; skipped: Record<string, string> }>(
      `${base(projectId)}/data-products/${productId}/insights`)).data });

function useInvalidate(projectId: string) {
  const qc = useQueryClient();
  return () => qc.invalidateQueries({ queryKey: ["analysis", projectId] });
}

export function usePublishProduct(projectId: string) {
  const done = useInvalidate(projectId);
  return useMutation({ onSuccess: done,
    mutationFn: async (body: { dataset: string; name: string; metrics: string[]; dimensions: string[]; freshness_hours?: number | null }) =>
      (await executionClient.post<DataProduct>(`${base(projectId)}/data-products`, body)).data });
}

export function useCreateDashboard(projectId: string) {
  const done = useInvalidate(projectId);
  return useMutation({ onSuccess: done,
    mutationFn: async (name: string) => (await executionClient.post<Dashboard>(`${base(projectId)}/dashboards`, { name })).data });
}

export function useAddTile(projectId: string, dashboardId: string) {
  const done = useInvalidate(projectId);
  return useMutation({ onSuccess: done,
    mutationFn: async (body: { title: string; product_id: string; plan: Record<string, unknown> }) =>
      (await executionClient.post<Dashboard>(`${base(projectId)}/dashboards/${dashboardId}/tiles`, body)).data });
}

export function useRefreshDashboard(projectId: string, dashboardId: string) {
  const done = useInvalidate(projectId);
  return useMutation({ onSuccess: done,
    mutationFn: async () => (await executionClient.post<{ refreshed: string[]; kept: string[] }>(
      `${base(projectId)}/dashboards/${dashboardId}/refresh`)).data });
}

export const reportUrl = (projectId: string, dashboardId: string) => `/api${base(projectId)}/dashboards/${dashboardId}/report`;
