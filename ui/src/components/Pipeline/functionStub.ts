import { useMutation, useQueryClient } from "@tanstack/react-query";
import client from "../../api/client";
import { qk } from "../../api/queryKeys";
import type { CodeIndex } from "../../api/queries/codeIndex";

/** `src.silver:clean_orders` → the file and the function it names; null when it is not that shape. */
export function parseRun(run: string): { file: string; fn: string } | null {
  const m = /^([A-Za-z_][\w.]*):([A-Za-z_]\w*)$/.exec(run.trim());
  if (!m) return null;
  return { file: `${m[1].replace(/\./g, "/")}.py`, fn: m[2] };
}

/** Whether *content* already defines *fn* at the top level. */
export function defines(content: string, fn: string): boolean {
  return new RegExp(`^(async\\s+)?def\\s+${fn}\\s*\\(`, "m").test(content);
}

/**
 * *content* with a function that returns its first input unchanged: something
 * that runs, on pandas or Spark, until a person (or the AI) writes the real step.
 */
export function withStub(content: string, fn: string, params: string[]): string {
  if (defines(content, fn)) return content;
  const args = [...params, "**kwargs"].join(", ");
  const first = params[0];
  const body = [
    `def ${fn}(${args}):`,
    `    """Returns its input unchanged until you write this step."""`,
    `    return ${first ?? "None"}`,
  ].join("\n");
  const head = content.replace(/\s+$/, "");
  return head ? `${head}\n\n\n${body}\n` : `${body}\n`;
}

/**
 * Write the function a node runs when it is not there yet: appended to its
 * module, or the module created. Nothing changes when the function exists.
 */
export function useCreateFunction(projectId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ run, params }: { run: string; params: string[] }) => {
      const target = parseRun(run);
      if (!target) throw new Error(`"${run}" is not module.path:function`);
      const index = await qc.fetchQuery<CodeIndex>({
        queryKey: qk.projects.codeIndex(projectId),
        queryFn: () => client.get(`/projects/${projectId}/code-index`).then((r) => r.data),
      });
      const path = index.root ? `${index.root}/${target.file}` : target.file;
      const current = await client
        .get<{ content: string; version?: string }>("/workspace/files/content", { params: { path } })
        .then((r) => r.data)
        .catch((err: { response?: { status?: number } }) => {
          if (err?.response?.status === 404) return null;
          throw err;
        });
      if (current && defines(current.content, target.fn)) return { path, created: false };
      await client.put("/workspace/files/content", {
        path,
        content: withStub(current?.content ?? "", target.fn, params),
        ...(current?.version !== undefined ? { expected_version: current.version } : {}),
      });
      return { path, created: true };
    },
    onSuccess: async () => {
      // Refetched even with nothing on screen reading it: the page opened next must not say it is missing.
      await qc.invalidateQueries({ queryKey: qk.projects.codeIndex(projectId), refetchType: "all" });
      qc.invalidateQueries({ queryKey: qk.files.all() });
      qc.invalidateQueries({ queryKey: ["workspace-file-content"] });
      qc.invalidateQueries({ queryKey: qk.nodes.all() });
      qc.invalidateQueries({ queryKey: qk.git.all() });
    },
  });
}
