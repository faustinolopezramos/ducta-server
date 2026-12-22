import { useCallback, useState } from "react";
import { usePreflightPipeline } from "../../api/certificatesApi";
import type { Problem } from "../../api/queries/problems";
import { useStatusBarItem } from "../../components/Shell/statusBarStore";
import { useApplyFix } from "../../hooks/useApplyFix";
import { useProjectProblems } from "../../hooks/useProjectProblems";
import { countBySeverity, useProblemsStore } from "../../store/problemsStore";
import { useUIStore } from "../../store/uiStore";
import { routes } from "../../utils/routes";
import type { usePipelineGraph } from "./usePipelineGraph";
import type { usePipelineRun } from "./usePipelineRun";
import type { usePipelineView } from "./usePipelineView";

type View = ReturnType<typeof usePipelineView>;
type Run = ReturnType<typeof usePipelineRun>;

interface Options {
  projectId: string | undefined;
  pipelineId: string | undefined;
  /** The pipelines' commit: problems are validated again when it changes. */
  commitSha: string | undefined;
  activeEnv: Run["activeEnv"];
  showToast: Run["showToast"];
  setLogsOpen: Run["setLogsOpen"];
  itemById: ReturnType<typeof usePipelineGraph>["itemById"];
  openCode: View["openCode"];
  selectNodeById: View["selectNodeById"];
  setLens: View["setLens"];
  navigate: View["navigate"];
}

/**
 * The pipeline's problems: validated on open, after saves and as the YAML is typed; the
 * status bar's count; the deep preflight (⌘⇧V) into the same list; going to a problem
 * and applying its fix.
 */
export function usePipelineProblems({
  projectId, pipelineId, commitSha, activeEnv, showToast, setLogsOpen,
  itemById, openCode, selectNodeById, setLens, navigate,
}: Options) {
  const { problems, isChecking, validateDraft } = useProjectProblems(projectId, commitSha);
  const setProblems = useProblemsStore((s) => s.setProblems);
  const { bottomPanelTab, setBottomPanelTab } = useUIStore();
  const [yamlReveal, setYamlReveal] = useState<number | undefined>(undefined);
  const counts = countBySeverity(problems);

  const openProblems = useCallback(() => {
    setBottomPanelTab("problems");
    setLogsOpen(true);
  }, [setBottomPanelTab, setLogsOpen]);
  useStatusBarItem({
    id: "problems",
    label: counts.errors || counts.warnings ? `✕ ${counts.errors}  ⚠ ${counts.warnings}` : isChecking ? "checking…" : "✓ valid",
    title: "Problems (configuration and code)",
    tone: counts.errors ? "bad" : counts.warnings ? "warn" : "ok",
    onClick: openProblems,
  });

  // ── Validate (⌘⇧V): the deep preflight, into the same Problems list ──
  const { mutate: preflight } = usePreflightPipeline();
  const runPreflight = useCallback(() => {
    if (!projectId || !pipelineId) return;
    setProblems(projectId, "preflight", []);
    preflight(
      { projectId, pipelineName: pipelineId, env: activeEnv },
      {
        onSuccess: (r) => {
          setProblems(projectId, "preflight", r.problems ?? []);
          if (r.ok && !(r.warnings?.length)) showToast(`Preflight passed: ${pipelineId} is ready to run in ${activeEnv}`, "success");
          else openProblems();
        },
        onError: (e: any) => showToast(e?.message || "Preflight failed", "error"),
      },
    );
  }, [projectId, pipelineId, activeEnv, preflight, setProblems, showToast, openProblems]);

  /** Go to a problem: its node on the canvas, else its line in the file. */
  const openProblem = useCallback(
    (p: Problem) => {
      if (p.node && itemById.has(p.node)) {
        if (p.source === "code") openCode(p.node);
        else selectNodeById(p.node);
        return;
      }
      if (p.file && p.file.startsWith("pipelines/") && p.pipeline === pipelineId) {
        setLens("yaml");
        setYamlReveal(p.line ?? undefined);
        return;
      }
      if (p.file && projectId) navigate(routes.code(projectId, p.file, p.line ?? undefined));
    },
    [itemById, openCode, selectNodeById, pipelineId, setLens, projectId, navigate],
  );
  const applyFix = useApplyFix();
  const fixProblem = useCallback(
    (p: Problem) => {
      if (!projectId) return;
      applyFix(projectId, p)
        .then(() => showToast(p.fix?.label ?? "Fixed", "success"))
        .catch((e) => showToast(e?.message ?? "Could not apply the fix", "error"));
    },
    [projectId, showToast, applyFix],
  );

  return {
    problems, isChecking, validateDraft, setProblems,
    bottomPanelTab, setBottomPanelTab,
    yamlReveal, setYamlReveal,
    counts, openProblems, runPreflight, openProblem, fixProblem,
  };
}
