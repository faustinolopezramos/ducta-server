import { useMutation, useQueryClient } from "@tanstack/react-query";
import client from "../client";
import { defaultOnError } from "./errors";
import { qk } from "../queryKeys";

// ── Mutation payload types ────────────────────────────────────────────────────

interface SourceSelectPayload {
  path_or_url: string;
}

interface SetGitConfigPayload {
  name: string;
  email: string;
}

// ── Source Mutations ──────────────────────────────────────────────────────────

/**
 * POST /workspace/select
 * Validates and selects a source directory or URL.
 */
export const useSelectSource = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (data: SourceSelectPayload) =>
      client.post("/workspace/select", data).then((r) => r.data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: qk.source() });
    },
    onError: defaultOnError,
  });
};

/**
 * PUT /git/config
 * Writes user.name and user.email to the workspace-local git config.
 */
export const useSetGitConfig = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ name, email }: SetGitConfigPayload) =>
      client.put("/git/config", { name, email }).then((r) => r.data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: qk.git.all() });
    },
    onError: defaultOnError,
  });
};

// ── Workspace File Mutations ──────────────────────────────────────────────────

/**
 * PUT /workspace/files/content
 * Creates or overwrites a text file in the workspace.
 */
export const useWriteWorkspaceFile = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ path, content, expectedVersion }: { path: string; content: string; expectedVersion?: string }) =>
      client.put("/workspace/files/content", {
        path,
        content,
        ...(expectedVersion !== undefined ? { expected_version: expectedVersion } : {}),
      }),
    onSuccess: (_data, { path }) => {
      const dir = path.includes("/") ? path.split("/").slice(0, -1).join("/") : "";
      queryClient.invalidateQueries({ queryKey: qk.files.all() });
      queryClient.invalidateQueries({ queryKey: qk.files.content(path) });
      queryClient.invalidateQueries({ queryKey: qk.files.dir(dir) });
      queryClient.invalidateQueries({ queryKey: qk.git.all() });
    },
    // A conflict (409) is the editor's to show — with both versions — not a toast.
    onError: (error, variables, context) => {
      if ((error as { response?: { status?: number } })?.response?.status === 409) return;
      defaultOnError(error, variables, context);
    },
  });
};

