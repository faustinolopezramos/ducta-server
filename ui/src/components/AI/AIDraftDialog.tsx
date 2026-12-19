import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import {
  useAIDraft,
  useAIJob,
  useDeleteAIDraft,
  useStartAIJob,
  watchAIJobInBackground,
  type AIJobRequest,
} from "../../api/aiApi";
import { apiErrorMessage } from "../../api/mutations/errors";
import { qk } from "../../api/queryKeys";
import { toastStore } from "../../hooks/useModalStack";
import { routes } from "../../utils/routes";
import { Modal } from "../ui/Modal";
import { BlueprintStep, QuestionsStep } from "./Architect";
import { pipelineOf } from "./diff";
import "./AIDraftDialog.css";
import "./AIDraftDialog.styles.css";
import type { AIDraftMode } from "./draft/types";
import { DescribeStep } from "./draft/DescribeStep";
import { ProgressStep } from "./draft/ProgressStep";
import { ReviewStep } from "./draft/ReviewStep";
import { DraftsStep } from "./draft/DraftsStep";

export type { AIDraftMode } from "./draft/types";
export { draftLabel } from "./draft/DraftsStep";

type Step = "describe" | "questions" | "progress" | "review" | "drafts";

const WIDTH: Record<Step, number> = { describe: 640, questions: 640, progress: 560, review: 960, drafts: 680 };
/** A blueprint, and the pipelines built from one, are shown wider: a map, or modules beside the diff. */
const WIDE = 1120;

/**
 * Drafting with AI, in one dialog: describe (or name what to fix) → watch the
 * attempts → review the diff → apply. A draft is only written on Apply, and
 * Apply never commits or runs anything. Past drafts are a link away.
 *
 * Building several pipelines is Ducta Architect, in the same dialog: the model
 * may ask first (questions), designs a blueprint Ducta checks (review it, ask
 * for changes, Build), then writes the code module by module (the usual review).
 */
export function AIDraftDialog({
  projectId,
  mode,
  onClose,
  onApplied,
  initialDraftId,
}: {
  projectId: string;
  mode: AIDraftMode;
  onClose: () => void;
  /** After Apply: the pipeline the draft created or changed, if any. */
  onApplied?: (pipeline: string | null) => void;
  /** Open on this draft's review (a fix Sentinel drafted, say) instead of describing. */
  initialDraftId?: string;
}) {
  const [step, setStep] = useState<Step>(initialDraftId ? "review" : "describe");
  const [jobId, setJobId] = useState<string | null>(null);
  const [draftId, setDraftId] = useState<string | null>(initialDraftId ?? null);
  const [startError, setStartError] = useState<string | null>(null);
  // Ducta Architect: the request (sent again with the answers) and the model's questions.
  const [request, setRequest] = useState("");
  const [questions, setQuestions] = useState<string[]>([]);
  const start = useStartAIJob(projectId);
  const discardBlueprint = useDeleteAIDraft(projectId);
  const qc = useQueryClient();
  const navigate = useNavigate();
  const { data: job } = useAIJob(projectId, step === "progress" ? jobId : null);
  const running = step === "progress" && (!job || job.status === "running");
  const { data: opened } = useAIDraft(projectId, step === "review" ? draftId : null);
  const wide = step === "review" && (opened?.kind === "blueprint" || opened?.kind === "architect");

  // The dialog closes but the job goes on: say when it ends.
  const runInBackground = () => {
    if (jobId) {
      watchAIJobInBackground(
        projectId,
        jobId,
        (message, tone) => toastStore.getState().show(message, tone, tone === "error" ? 8000 : 6000),
        () => qc.invalidateQueries({ queryKey: qk.ai.drafts(projectId) }),
      );
    }
    onClose();
  };

  const run = (body: AIJobRequest) => {
    setStartError(null);
    if (body.kind === "architect_plan") setRequest(body.request);
    start.mutate(body, {
      onSuccess: (job) => {
        setJobId(job.id);
        setDraftId(null);
        setStep("progress");
      },
      onError: (err) => setStartError(apiErrorMessage(err, "Couldn’t start the draft. Try again.")),
    });
  };

  const openDraft = (id: string) => {
    setDraftId(id);
    setStep("review");
  };

  const title =
    step === "drafts"
      ? "AI drafts"
      : step === "questions"
        ? `Ducta Architect needs ${questions.length === 1 ? "an answer" : `${questions.length} answers`}`
        : step === "review"
          ? opened?.kind === "blueprint"
            ? `Blueprint · ${opened.blueprint?.name ?? opened.request}`
            : opened?.kind === "architect"
              ? `Built · ${opened.request}`
              : opened?.kind === "extend"
                ? `New nodes for ${opened.pipeline}`
                : opened?.kind === "intent_spec"
                  ? `New result wanted · ${opened.target ?? opened.request}`
                  : "Draft"
          : step === "progress" && job?.kind === "architect_plan"
            ? "Designing with Ducta Architect"
            : step === "progress" && job?.kind === "architect_build"
              ? "Building with Ducta Architect"
              : mode.kind === "fix"
                ? `Fix ${mode.pipeline} with AI`
                : mode.kind === "extend"
                  ? `Add nodes to ${mode.pipeline}`
                : mode.kind === "quality"
                  ? `Propose checks for ${mode.pipeline}.${mode.node}`
                  : mode.kind === "docs"
                    ? "Document the project with AI"
                    : mode.kind === "intent"
                      ? `Compile ${mode.intent}`
                      : "Create with AI";

  return (
    // Closing while the model works (×, Esc, the backdrop) keeps the job going and says when it ends.
    <Modal title={title} onClose={running ? runInBackground : onClose} width={wide ? WIDE : WIDTH[step]}>
      {step === "describe" && (
        <DescribeStep
          projectId={projectId}
          mode={mode}
          pending={start.isPending}
          error={startError}
          onSubmit={run}
          onCancel={onClose}
          onShowDrafts={() => setStep("drafts")}
        />
      )}
      {step === "questions" && (
        <QuestionsStep
          questions={questions}
          pending={start.isPending}
          error={startError}
          onBack={() => setStep("describe")}
          onSubmit={(note) => run({ kind: "architect_plan", request, note })}
        />
      )}
      {step === "progress" && jobId && (
        <ProgressStep
          projectId={projectId}
          jobId={jobId}
          onBackground={runInBackground}
          onReview={openDraft}
          onQuestions={(asked) => {
            setQuestions(asked);
            setStep("questions");
          }}
          onRetry={() => setStep("describe")}
        />
      )}
      {step === "review" && draftId && opened?.kind === "blueprint" && (
        <BlueprintStep
          draft={opened}
          revising={start.isPending && start.variables?.kind === "revise"}
          building={start.isPending && start.variables?.kind === "architect_build"}
          error={startError}
          onRevise={(note) => run({ kind: "revise", draft_id: draftId, note })}
          onBuild={() => run({ kind: "architect_build", draft_id: draftId })}
          discarding={discardBlueprint.isPending}
          onDiscard={() => discardBlueprint.mutate(draftId, { onSuccess: () => setStep("drafts") })}
        />
      )}
      {step === "review" && draftId && opened?.kind !== "blueprint" && (
        <ReviewStep
          projectId={projectId}
          draftId={draftId}
          revising={start.isPending}
          reviseError={startError}
          onRevise={(note) => run({ kind: "revise", draft_id: draftId, note })}
          onDiscarded={() => setStep("drafts")}
          onApplied={(draft) => {
            toastStore.getState().show(
              `Wrote ${draft.files.length} file${draft.files.length === 1 ? "" : "s"}. Nothing was committed or run.`,
              "success",
            );
            onClose();
            if (draft.kind === "intent_spec" && draft.target) {
              // A drafted intent: open it where it is compiled, once its examples are checked.
              navigate(routes.intents(projectId, draft.target));
              return;
            }
            onApplied?.(draft.pipeline ?? pipelineOf(draft.files));
          }}
          onBack={() => setStep("drafts")}
          onOpenDraft={openDraft}
        />
      )}
      {step === "drafts" && (
        <DraftsStep projectId={projectId} onOpen={openDraft} onBack={() => setStep("describe")} />
      )}
    </Modal>
  );
}

// ── 1. Describe ──────────────────────────────────────────────────────────────

