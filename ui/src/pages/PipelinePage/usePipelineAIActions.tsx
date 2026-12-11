import { useCallback, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { IconChecklist, IconChevronDown, IconPlus, IconSparkles } from "@tabler/icons-react";
import type { Problem } from "../../api/queries/problems";
import { AIDraftDialog } from "../../components/AI/AIDraftDialog";
import { Button } from "../../components/ui/Button";
import { Menu } from "../../components/ui/Menu";
import { usePermission } from "../../hooks/usePermission";

/**
 * The pipeline page's AI entries: "Fix with AI" when the pipeline has errors, and
 * one menu to review the pipeline or add nodes with AI.
 */
export function usePipelineAIActions({
  projectId,
  pipelineId,
  problems,
}: {
  projectId: string | undefined;
  pipelineId: string | undefined;
  problems: Problem[];
}) {
  // "Fix with AI": offered when this pipeline (its file, its nodes) has errors.
  const canUseAI = usePermission("ai.use");
  const [aiFixOpen, setAiFixOpen] = useState(false);
  const pipelineErrors = useMemo(
    () =>
      problems.filter(
        (p) =>
          p.severity === "error" &&
          (p.pipeline === pipelineId || (p.file ?? "").replace(/\.ya?ml$/, "") === `pipelines/${pipelineId}`),
      ),
    [problems, pipelineId],
  );
  const fixWithAI =
    canUseAI && pipelineId && pipelineErrors.length > 0 ? (
      <Button size="sm" variant="secondary" leftIcon={<IconSparkles size={14} />} onClick={() => setAiFixOpen(true)}>
        Fix with AI
      </Button>
    ) : null;
  const aiFixDialog =
    aiFixOpen && projectId && pipelineId ? (
      <AIDraftDialog
        projectId={projectId}
        mode={{ kind: "fix", pipeline: pipelineId, problems: pipelineErrors.length }}
        onClose={() => setAiFixOpen(false)}
      />
    ) : null;
  // "Review pipeline" (a drawer; ?review=1 opens it, as a newly built pipeline
  // does) and "Add nodes with AI" (the draft dialog, from scratch or from an idea).
  const [searchParams, setSearchParams] = useSearchParams();
  const reviewOpen = searchParams.get("review") === "1";
  const setReviewOpen = useCallback(
    (open: boolean) => {
      const next = new URLSearchParams(searchParams);
      if (open) next.set("review", "1");
      else next.delete("review");
      setSearchParams(next, { replace: true });
    },
    [searchParams, setSearchParams],
  );
  const [extendRequest, setExtendRequest] = useState<string | null>(null);
  // One entry for the AI: two ghost buttons side by side ("Review pipeline",
  // "Add nodes with AI") were the widest part of an already crowded top bar.
  const aiActions =
    canUseAI && pipelineId ? (
      <Menu
        align="end"
        triggerClassName="tui-btn tui-btn--ghost tui-btn--sm pipeline-ai-trigger"
        triggerLabel="AI: review this pipeline or add nodes"
        triggerTitle="AI"
        trigger={
          <>
            <IconSparkles size={15} stroke={1.75} aria-hidden="true" />
            <span className="pipeline-action-label">AI</span>
            <IconChevronDown size={13} stroke={1.75} aria-hidden="true" />
          </>
        }
        items={[
          {
            key: "review",
            label: "Review pipeline",
            hint: "What to fix or improve, with a reason for each",
            icon: <IconChecklist size={15} stroke={1.75} />,
            onSelect: () => setReviewOpen(true),
          },
          {
            key: "extend",
            label: "Add nodes with AI",
            hint: "Describe what to add; you review the draft",
            icon: <IconPlus size={15} stroke={1.75} />,
            onSelect: () => setExtendRequest(""),
          },
        ]}
      />
    ) : null;

  return { fixWithAI, aiFixDialog, reviewOpen, setReviewOpen, extendRequest, setExtendRequest, aiActions };
}
