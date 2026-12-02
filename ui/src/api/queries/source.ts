import { useQuery } from "@tanstack/react-query";
import client from "../client";
import axios from "axios";
import { qk } from "../queryKeys";

// ─────────────────────────────────────────────
// SOURCE QUERIES — TanStack Query hooks for
// reading source and config data from the API.
// ─────────────────────────────────────────────

/**
 * GET /environments
 * Returns { environments: string[], count } — the environments the project declares
 * (`environments:` in ducta.yaml).
 * `project`, when given, resolves the environments of a different project
 * than the one the connected source belongs to (see WorkspaceManager.for_project).
 */
export const useEnvironments = (project?: string) =>
  useQuery({
    queryKey: qk.environments(project),
    queryFn: () => client.get("/environments", { params: { project } }).then((r) => r.data),
    staleTime: 5 * 60 * 1000, // 5 min — envs rarely change
  });

/**
 * GET /health/platform  (no auth required)
 * Returns OS, architecture, Python version and git availability.
 * Uses a plain axios call (not the authed client) so it works before login.
 */
export const usePlatformInfo = () => {
  const baseURL = client.defaults.baseURL?.replace(/\/api$/, "") ?? "";
  return useQuery({
    queryKey: qk.platform(),
    queryFn: () => axios.get(`${baseURL}/health/platform`).then((r) => r.data),
    staleTime: Infinity,   // platform info never changes during a session
    retry: 2,
  });
};

/**
 * GET /git/config
 * Returns { name, email, configured } from the workspace git config.
 */
export const useGitConfig = () =>
  useQuery({
    queryKey: qk.git.config(),
    queryFn: () => client.get("/git/config").then((r) => r.data),
    staleTime: 5 * 60 * 1000,
    retry: 1,
  });

